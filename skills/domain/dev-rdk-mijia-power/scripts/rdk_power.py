"""Ensure one dedicated RDK outlet is on. Uses the separately installed mijiaAPI CLI."""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from importlib import metadata
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import urlopen

OUTLET = re.compile(r"urn:miot-spec-v2:device:outlet:0000A002:[\w.-]+:\d+(?::\w+)?", re.ASCII)
SPEC_URL = "https://miot-spec.org/miot-spec-v2/instance"
VERSION = "5.0.0"
# Only the individually labelled AC relays. Never infer the label from service order.
STRIPS = {
    "urn:miot-spec-v2:device:outlet:0000A002:cuco-cp5d:1":
        {"s1": 6, "s2": 5, "s3": 4, "s4": 3},
    "urn:miot-spec-v2:device:outlet:0000A002:oit-cb7:1:0000D030":
        {"AC1": 6, "AC2": 7, "AC3": 8, "AC4": 9, "AC5": 10},
}


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"specify {option_string} only once")
        setattr(namespace, self.dest, values)


class PowerError(Exception):
    """Only these messages may be shown to the caller."""


def require(ok, reason):
    if not ok:
        raise PowerError(reason)


def cli(*args):
    # The CLI can print both device details and account diagnostics. Never relay them.
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", "-m", "mijiaAPI", *args],
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
            env={**os.environ, "MIJIA_LOG_LEVEL": "ERROR"}, timeout=30,
        )
    except (OSError, UnicodeError, subprocess.TimeoutExpired):
        raise PowerError("cli_unavailable_or_timeout") from None
    require(result.returncode == 0, "check_login_network_or_device")
    return result.stdout.rstrip("\r\n")


@dataclass(frozen=True)
class Plug:
    name: str
    did: str
    model: str
    spec: str
    online: bool

    @property
    def ref(self):
        # Bind automation to this identity and label. Renaming requires re-selection.
        key = "\0".join((self.did, self.model, self.name))
        return hashlib.sha256(key.encode()).hexdigest()[:16]


def outlets():
    lines = cli("-l").splitlines()
    require(lines[:1] == ["设备列表:"] and (len(lines) - 1) % 7 == 0, "unexpected_device_list")
    plugs = []
    for i in range(1, len(lines), 7):
        row = lines[i:i + 7]
        prefixes = ("  - ", "    did: ", "    model: ", "    spec_type: ",
                    "    home: ", "    room: ", "    online: ")
        require(all(s.startswith(p) for s, p in zip(row, prefixes)), "unexpected_device_list")
        name, did, model, spec, _, _, online = [s[len(p):] for s, p in zip(row, prefixes)]
        if OUTLET.fullmatch(spec) and re.fullmatch(r"[\w.-]+", did, re.ASCII):
            plugs.append(Plug(name, did, model, spec, online in ("True", "1")))
    return plugs


def load_spec(urn):
    url = SPEC_URL + "?" + urlencode({"type": urn})
    try:
        with urlopen(url, timeout=10) as response:
            return json.loads(response.read(1024 * 1024))
    except (OSError, ValueError):
        raise PowerError("spec_unavailable") from None


def switch_properties(urn, channel):
    """MIoT services distinguish the relay from indicator lights with the same 'on' name."""
    require(OUTLET.fullmatch(urn), "unsupported_outlet")
    raw = load_spec(urn)
    mapped = json.loads(cli("--get_device_info", urn))
    require(raw["type"] == mapped["spec_type"] == urn, "spec_mismatch")
    switches = [s for s in raw["services"] if s["type"].split(":")[3] == "switch"]
    if urn in STRIPS:
        require(channel in STRIPS[urn], "select_ac_channel_from_list")
        siid = STRIPS[urn][channel]
        selected = [s for s in switches if s["iid"] == siid]
        master = [s for s in switches if s["iid"] == 2]
        vendor = urn.split(":")[5].split("-")[0]
        require(len(selected) == len(master) == 1 and selected[0].get("comment") == channel
                and selected[0]["type"].startswith(f"urn:{vendor}-spec:service:switch:"),
                "channel_spec_mismatch")
        switch = selected[0]
        fault_source = master[0]
        on_type = f"urn:{vendor}-spec:property:on:00000001:"
    else:
        require(channel == "single" and len(switches) == 1, "need_single_switch")
        switch = fault_source = switches[0]
        require(switch["type"].startswith("urn:miot-spec-v2:service:switch:0000780C:"),
                "unsupported_switch")
        labels = " ".join(str(x.get(k, "")) for x in [switch, *switch["properties"]]
                          for k in ("comment", "description"))
        require(not re.search(r"总控|总开关|主开关|master|usb", labels, re.I), "unsupported_switch")
        require(not any(s["type"].split(":")[3] == "power-strip" for s in raw["services"]),
                "unsupported_strip")
        on_type = "urn:miot-spec-v2:property:on:00000006:"

    result = {}
    for kind, service in (("on", switch), ("fault", fault_source)):
        props = [p for p in service["properties"] if p["type"].split(":")[3] == kind]
        if kind == "fault" and not props:
            continue
        require(len(props) == 1, "missing_or_ambiguous_property")
        prop = props[0]
        method = {"siid": service["iid"], "piid": prop["iid"]}
        matches = [p for p in mapped["properties"] if p["method"] == method]
        require(len(matches) == 1, "ambiguous_property")
        item = matches[0]
        name = item["name"]
        require(re.fullmatch(kind + r"(?:-\d+){0,2}", name) and "r" in item["rw"]
                and sum(p["name"] == name for p in mapped["properties"]) == 1, "invalid_property")
        if kind == "on":
            require(prop["type"].startswith(on_type)
                    and prop["format"] == item["type"] == "bool"
                    and {"read", "write"} <= set(prop["access"]) and item["rw"] == "rw",
                    "need_read_write_boolean")
            if urn in STRIPS:
                require(name == f"on-{service['iid']}", "channel_spec_mismatch")
        result[kind] = name
    return result


def read(plug, prop):
    reply = cli("get", "--did", plug.did, "--prop_name", prop)
    prefix = f"{plug.name} ({plug.did}) 的 {prop} 值为 "
    require(reply.startswith(prefix), "unexpected_device_reply")
    return reply[len(prefix):]


def power(plug, action, apply, channel):
    require(plug.online, "outlet_offline")
    props = switch_properties(plug.spec, channel)
    prop = props["on"]
    if "fault" in props:
        require(read(plug, props["fault"]) == "0", "outlet_fault_or_unknown")

    def is_on():
        value = read(plug, prop)
        require(value in ("True", "False"), "unknown_switch_value")
        return value == "True"

    if is_on():
        return "already_on"
    if action == "status":
        return "off"
    if not apply:
        return "would_turn_on"

    # v5's set command can exit 0 on rejection. Check its reply AND poll the device.
    try:
        reply = cli("set", "--did", plug.did, "--prop_name", prop, "--value", "true")
        require(reply == f"{plug.name} ({plug.did}) 的 {prop} 值已设置为 true", "unexpected_set_reply")
        for _ in range(3):
            time.sleep(1)
            if is_on():
                return "verified_on"
    except PowerError:
        pass
    raise PowerError("write_unconfirmed_check_status_do_not_retry")


def run(args):
    try:
        installed = metadata.version("mijiaAPI")
    except metadata.PackageNotFoundError:
        installed = None
    require(installed == VERSION, "install_mijiaAPI_5.0.0")
    if args.action == "spec":
        return {"properties": switch_properties(args.urn, args.channel or "single")}
    require((Path.home() / ".config/mijia-api/auth.json").is_file(), "login_required")
    plugs = outlets()
    if args.action == "list":
        return {"outlets": [{"plug": p.ref, "name": p.name, "model": p.model, "online": p.online,
                             "channels": list(STRIPS.get(p.spec, {}))}
                            for p in plugs]}
    matches = [p for p in plugs if p.ref == args.plug]
    require(len(matches) == 1, "select_one_plug_from_list")
    state = power(matches[0], args.action, args.apply, args.channel)
    return {"plug": args.plug, "channel": args.channel, "state": state}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    sub = parser.add_subparsers(dest="action", required=True)
    spec = sub.add_parser("spec", help="check a public outlet specification without login",
                          allow_abbrev=False)
    spec.add_argument("urn")
    spec.add_argument("--channel", action=Once)
    sub.add_parser("list", help="show local outlet labels and handles")
    for action in ("status", "ensure-on"):
        cmd = sub.add_parser(action, allow_abbrev=False)
        cmd.add_argument("--plug", action=Once, required=True, help="exact handle from list")
        cmd.add_argument("--channel", action=Once, required=True,
                         help="exact AC label from list, or 'single' for a verified single outlet")
        cmd.set_defaults(apply=False)
        if action == "ensure-on":
            cmd.add_argument("--apply", action="store_true", help="allow one power-on request")
    args = parser.parse_args(argv)
    try:
        result = run(args)
    except PowerError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1
    except (KeyError, TypeError, IndexError, AttributeError, ValueError):
        print('{"error":"unexpected_spec_or_data"}', file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False))
    return 3 if result.get("state") == "would_turn_on" else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
