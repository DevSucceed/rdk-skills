"""Resolve MIoT outlet / charging services to the property names of mijiaAPI 5."""
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import urlencode
from urllib.request import urlopen

POWER_DEVICE = re.compile(r"urn:miot-spec-v2:device:(?:outlet|electric-power|power-strip|charger):"
                          r"[\w.-]+:[\w.-]+:\d+(?::\w+)?", re.ASCII)
AP01 = "urn:miot-spec-v2:device:electric-power:0000A0BA:njcuk-ap01:3"


class PowerError(Exception):
    """Only these short errors may be relayed to callers."""


def require(ok, message):
    if not ok:
        raise PowerError(message)


@dataclass(frozen=True)
class Meter:
    key: str
    scope: str
    scale: float = 1.0
    model_key: str = ""


@dataclass(frozen=True)
class Port:
    label: str
    key: str
    address: tuple[int, int]
    faults: tuple[str, ...]
    meter: Meter | None
    shared: bool = False


@lru_cache(maxsize=32)
def load_spec(urn):
    require(POWER_DEVICE.fullmatch(urn), "unsupported_device")
    url = "https://miot-spec.org/miot-spec-v2/instance?" + urlencode({"type": urn})
    try:
        with urlopen(url, timeout=8) as response:
            return json.loads(response.read(1024 * 1024))
    except (OSError, ValueError):
        raise PowerError("spec_unavailable") from None


def kind(item):
    return item["type"].split(":")[3]


def texts(*items):
    return [str(item.get(k) or "").strip() for item in items for k in ("comment", "description")]


def label_for(service, prop, single):
    """Use printed service labels, never service order or a guessed siid."""
    names = texts(service, prop)
    if any(re.search(r"总控|总开关|主开关|master|main switch|all outlets", n, re.I) for n in names):
        return None
    if kind(service) == "charger":
        if not re.fullmatch(r"port-(?:one|two|three|four|five|six|\d+)-switch", kind(prop)):
            return None
        names = texts(prop)
    elif kind(prop) != "on":
        return None

    labels = set()
    for text in names:
        value = re.sub(r"[\s_-]+", "", text.upper())
        match = re.fullmatch(r"(?:USB)?(AC|S|C|A)([1-9]\d?)(?:口)?(?:开关|SWITCH)?", value)
        if match:
            labels.add(match[1] + match[2])
        elif value in ("A口开关", "USBA", "USBASWITCH", "USBA口开关"):
            labels.add("USB-A")
        elif value in ("USB", "USB开关", "USB电源开关", "USBSWITCH", "USBSWITCHSTATUS"):
            labels.add("USB组")
        else:
            match = re.fullmatch(r"(?:插孔|插座|开关|分控|OUTLET|SOCKET|SWITCH)([1-9]\d?)(?:开关)?", value)
            if match:
                labels.add("S" + match[1])
    if labels:
        return next(iter(labels)) if len(labels) == 1 else None
    if single and service["type"].startswith("urn:miot-spec-v2:service:switch:0000780C:"):
        if prop["type"].startswith("urn:miot-spec-v2:property:on:00000006:"):
            return "single"
    return None


def watts_scale(prop):
    if kind(prop) not in ("electric-power", "active-power", "total-power", "power"):
        return None
    if "read" not in prop.get("access", []) or "write" in prop["access"]:
        return None
    unit = str(prop.get("unit", "")).lower()
    if unit not in ("watt", "w", "mw", "milliwatt"):
        return None
    description = " ".join(texts(prop)).lower()
    if re.search("阈值|限制|设定|limit|threshold", description):
        return None
    scale = re.search(r"(?<![\d.])(\d+(?:[.,]\d+)?)\s*w\b", description)
    if scale:
        factor = float(scale[1].replace(",", "."))
        return factor if factor in (0.001, 0.01, 0.1, 1) else None
    return 0.001 if unit in ("mw", "milliwatt") else 1.0


def discover(urn, raw, mapped):
    """Check the public service schema against the installed CLI's property mapping."""
    require(POWER_DEVICE.fullmatch(urn) and raw["type"] == mapped["spec_type"] == urn,
            "spec_mismatch")
    services = raw["services"]
    require(len({s["iid"] for s in services}) == len(services), "ambiguous_service")
    items = mapped["properties"]

    def resolve(service, prop):
        address = {"siid": service["iid"], "piid": prop["iid"]}
        hits = [i for i in items if i["method"] == address]
        require(len(hits) == 1, "ambiguous_property")
        item = hits[0]
        key = item["name"]
        base = kind(prop)
        suffix = f"{base}-{service['iid']}"
        require(key in (base, suffix, f"{suffix}-{prop['iid']}")
                and sum(i["name"] == key for i in items) == 1
                and "read" in prop.get("access", []) and "r" in item["rw"], "invalid_property")
        return item

    outlets = kind(raw) in ("outlet", "power-strip")
    switches = [s for s in services if kind(s) == ("switch" if outlets else "charger")]
    single = (kind(raw) == "outlet" and len(switches) == 1
              and not any(kind(s) == "power-strip" for s in services)
              and sum(kind(p) == "on" for s in switches for p in s.get("properties", [])) == 1)
    fault_sources = [s for s in services if kind(s) in
                     ("power-strip", "outlet", "electric-power", "switch", "charger", "power")]
    faults = tuple(resolve(s, p)["name"] for s in fault_sources
                   for p in s.get("properties", []) if kind(p) == "fault")

    def meters(sources, scope):
        candidates = []
        for service in sources:
            for p in service.get("properties", []):
                factor = watts_scale(p)
                if factor is not None:
                    candidates.append(Meter(resolve(service, p)["name"], scope, factor))
        return candidates[0] if len(candidates) == 1 else None

    total = meters([s for s in services if kind(s) in ("power-consumption", "power", "charger")],
                   "device")
    ports = {}
    for service in switches:
        properties = service.get("properties", [])
        require(len({p["iid"] for p in properties}) == len(properties), "ambiguous_property")
        for p in properties:
            label = label_for(service, p, single)
            if not label or p["format"] != "bool" or not {"read", "write"} <= set(p.get("access", [])):
                continue
            item = resolve(service, p)
            require(item["type"] == "bool" and item["rw"] == "rw", "need_read_write_boolean")
            require(label not in ports, "ambiguous_channel")
            meter = meters([service], "channel") if outlets else None
            if urn == AP01 and label in ("C1", "C2", "C3", "USB-A"):
                number = {"C1": "one", "C2": "two", "C3": "three", "USB-A": "four"}[label]
                require(kind(p) == f"port-{number}-switch", "channel_spec_mismatch")

                def named(name):
                    matches = [v for v in properties if kind(v) == name]
                    require(len(matches) == 1, "missing_meter_property")
                    return resolve(service, matches[0])["name"]

                meter = Meter(named(f"port-{number}-info"), "ta1208", model_key=named("model-type"))
            ports[label] = Port(label, item["name"], (service["iid"], p["iid"]),
                                faults, meter or total, label == "USB组")
    return dict(sorted(ports.items()))
