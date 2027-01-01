"""米家电源控制 · 查询、绑定和控制一个明确的供电口。"""
import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass, replace
from functools import lru_cache
from importlib import metadata
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from power_spec import POWER_DEVICE, PowerError, discover, load_spec, require

VERSION = "5.0.0"
CONFIG = Path.home() / ".config/rdk-mijia-power/target.json"


class Once(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest) is not None:
            parser.error(f"specify {option_string} only once")
        setattr(namespace, self.dest, values)


def cli(*args):
    # The CLI can print both device details and account diagnostics. Never relay them.
    try:
        result = subprocess.run(
            [sys.executable, "-I", "-X", "utf8", "-m", "mijiaAPI", *args],
            stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8",
            env={**os.environ, "MIJIA_LOG_LEVEL": "ERROR"}, timeout=15,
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
        if POWER_DEVICE.fullmatch(spec) and re.fullmatch(r"[\w.-]+", did, re.ASCII):
            require(name.isprintable() and re.fullmatch(r"[\w.-]+", model, re.ASCII),
                    "unexpected_device_list")
            plugs.append(Plug(name, did, model, spec, online in ("True", "1")))
    return plugs


@lru_cache(maxsize=32)
def ports_for(urn):
    raw = load_spec(urn)
    mapped = json.loads(cli("--get_device_info", urn))
    return discover(urn, raw, mapped)


def device_ports(plug):
    channels = ports_for(plug.spec)
    if "single" in channels and "powerstrip" in plug.model.lower():
        return {"整排": replace(channels["single"], label="整排", shared=True)}
    return channels


def port_for(plug, channel):
    channels = device_ports(plug)
    label = {"A": "USB-A", "SINGLE": "single"}.get(channel.upper(), channel.upper())
    require(label in channels, "unknown_channel_run_list")
    return channels[label]


def target(plug, port):
    sig = json.dumps([plug.spec, port.key, port.address])
    return {"plug": plug.ref, "channel": port.label,
            "mapping": hashlib.sha256(sig.encode()).hexdigest()[:16]}


def save_default(plug, port):
    require(not port.shared, "cannot_bind_group")
    CONFIG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=CONFIG.parent, delete=False, encoding="utf8") as f:
        json.dump(target(plug, port), f)
    os.replace(f.name, CONFIG)


def select(plugs, ref, channel):
    saved = None
    if ref is None:
        require(CONFIG.is_file(), "no_default_run_setup")
        saved = json.loads(CONFIG.read_text(encoding="utf8"))
        ref = saved["plug"]
    require(ref and (channel or saved), "need_plug_and_channel")
    found = [d for d in plugs if d.ref == ref]
    require(len(found) == 1, "unknown_or_duplicate_device_run_list")
    plug = found[0]
    require(plug.online, "device_offline")
    if saved:
        default = port_for(plug, saved["channel"])
        require(saved == target(plug, default), "binding_changed_run_setup")
        if channel is None:
            return plug, default
    return plug, port_for(plug, channel)


@contextmanager
def exclusive():
    """The OS releases this single-host write lock even after a crash."""
    CONFIG.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with CONFIG.with_suffix(".lock").open("a+b") as lock:
        try:
            if os.name == "nt":
                import msvcrt
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise PowerError("another_operation_in_progress") from None
        yield


def read(plug, prop):
    reply = cli("get", "--did", plug.did, "--prop_name", prop)
    prefix = f"{plug.name} ({plug.did}) 的 {prop} 值为 "
    require(reply.startswith(prefix), "unexpected_device_reply")
    return reply[len(prefix):]


def is_on(plug, port):
    value = read(plug, port.key)
    require(value in ("True", "False"), "unknown_switch_value")
    return value == "True"


def power_reading(plug, port):
    meter = port.meter
    if not meter:
        return {"scope": "unavailable", "watts": None}
    try:
        if meter.scope == "ta1208":
            if read(plug, meter.model_key) != "1":
                return {"scope": "unsupported_model", "watts": None}
            # AP01 + TA1208, little-endian port info. See references/compatibility.md.
            used, _, amps, volts = int(read(plug, meter.key)).to_bytes(4, "little")
            return {"scope": "channel", "estimated": True, "occupied": bool(used),
                    "volts": volts / 10, "amps": amps / 10, "watts": volts * amps / 100}
        watts = float(read(plug, meter.key)) * meter.scale
        require(math.isfinite(watts) and watts >= 0, "invalid_watts")
        return {"scope": meter.scope, "watts": round(watts, 4)}
    except (ValueError, OverflowError, PowerError):
        return {"scope": "read_failed", "watts": None}


def check_faults(plug, port):
    for prop in port.faults:
        require(read(plug, prop) == "0", "device_fault_or_unknown")


def set_once(plug, port, enabled):
    """Never toggle or resend a write, including when the CLI exits 0 on rejection."""
    value = "true" if enabled else "false"
    ack = False
    try:
        reply = cli("set", "--did", plug.did, "--prop_name", port.key, "--value", value)
        ack = reply == f"{plug.name} ({plug.did}) 的 {port.key} 值已设置为 {value}"
    except PowerError:
        pass
    for _ in range(3):
        time.sleep(1)
        try:
            if is_on(plug, port) == enabled:
                return ack
        except PowerError:
            break
    return False


def operate(plug, port, action, apply=False, seconds=5, group=False):
    if action == "power":
        return {"state": "on" if is_on(plug, port) else "off", "power": power_reading(plug, port)}
    current = is_on(plug, port)
    if action == "status":
        return {"state": "on" if current else "off"}
    require(action in ("on", "off", "cycle"), "invalid_action")
    result = {"state": "would_" + action}
    if action == "cycle":
        require(current, "cycle_requires_on_use_on")
        result["seconds"] = seconds
    elif current == (action == "on"):
        return {"state": "already_" + action}
    check_faults(plug, port)
    if not apply:
        return result
    require(not port.shared or group, "shared_switch_requires_allow_group")
    if action != "cycle":
        require(set_once(plug, port, action == "on"), "write_unconfirmed_check_status")
        return {"state": "verified_" + action}

    # Initially on. Always attempt one restoration after an uncertain off, even on Ctrl-C.
    # Do not energize a faulted outlet. Never repeat the whole cycle automatically.
    off_confirmed = False
    try:
        off_confirmed = set_once(plug, port, False)
        if off_confirmed:
            time.sleep(seconds)
    finally:
        try:
            check_faults(plug, port)
            restored = set_once(plug, port, True)
        except PowerError:
            restored = False
        require(restored, "restore_unconfirmed_check_device_now")
    require(off_confirmed, "off_unconfirmed_restored_on_do_not_repeat")
    return {"state": "cycle_verified", "seconds": seconds, "final": "on"}


def describe(ports):
    return [{"channel": p.label, "property": p.key, "shared": p.shared,
             "meter": p.meter.scope if p.meter else "unavailable"} for p in ports.values()]


METER_LABELS = {"ta1208": "TA1208 单口估算", "channel": "单口功率",
                "device": "仅整机功率", "unavailable": "无功率读数"}
ACTIONS = {"status": "查开关", "power": "查功耗", "on": "通电", "off": "断电", "cycle": "断电重启"}


def catalog(plugs):
    try:
        saved = json.loads(CONFIG.read_text(encoding="utf8"))
    except (OSError, ValueError):
        saved = None
    rows = []
    for plug in plugs:
        row = {"plug": plug.ref, "name": plug.name, "model": plug.model, "online": plug.online}
        try:
            ports = device_ports(plug)
            row["channels"] = describe(ports)
            unique = sum(other.ref == plug.ref for other in plugs) == 1
            if not unique:
                row["error"] = "ambiguous_device"
            for item in row["channels"]:
                port = ports[item["channel"]]
                item["default"] = unique and not port.shared and saved == target(plug, port)
                # Keep portable examples pinned to the actual device, even after rebinding.
                selector = f"--plug {plug.ref} --channel {port.label}"
                commands = {}
                if unique and plug.online:
                    for action in ACTIONS:
                        if action == "power" and not port.meter:
                            continue
                        suffix = " --seconds 5" if action == "cycle" else ""
                        if port.shared and action in ("on", "off", "cycle"):
                            suffix += " --allow-group"
                        commands[action] = f"{action} {selector}{suffix}"
                item["commands"] = commands
        except (PowerError, KeyError, TypeError, ValueError, IndexError):
            row.update(channels=[], error="spec_unavailable_or_ambiguous")
        rows.append(row)
    return {"devices": rows}


def show_list(devices, *, interactive=False):
    print("\n端口速查  ·  设备在线状态与端口能力")
    if not devices:
        print("没有识别到支持的米家电源设备。")
        return []
    choices = []
    default = None
    ordered = sorted(devices, key=lambda d: (not any(p["default"] for p in d["channels"]),
                                             d["name"].casefold(), d["plug"]))
    for d in ordered:
        name = json.dumps(d["name"], ensure_ascii=False)
        print(f"\n{name}  ·  {d['model']}  ·  {'在线' if d['online'] else '离线'}  [{d['plug']}]")
        if d.get("error") == "ambiguous_device":
            print("  设备标识重复，暂停操作。")
        elif not d["channels"]:
            print("  无明确可控端口，请核对设备规格。")
        for item in d["channels"]:
            if item["commands"]:
                choices.append((d, item))
                marker = f"{len(choices):>2}."
            else:
                marker = "  -"
            if item["default"]:
                default = (d, item)
            scope = "整组联动" if item["shared"] else "独立开关"
            badge = "  ★ RDK 默认" if item["default"] else ""
            print(f"  {marker} {item['channel']:<6}  {scope}  ·  {METER_LABELS[item['meter']]}"
                  f"  ·  {item['property']}{badge}")
    print("\n操作速查  ·  " + "    ".join(f"{label} {key}" for key, label in ACTIONS.items()))
    if default and default[1]["commands"]:
        d, item = default
        print(f"RDK 默认口 {d['model']} / {item['channel']}，可直接说“给 RDK 通电”或“查 RDK 开关”。")
        sample = "power" if "power" in item["commands"] else "status"
        print(f"默认口查询    python -I -B scripts/rdk_power.py {sample}")
        print("重启预演      python -I -B scripts/rdk_power.py cycle --seconds 5")
    elif default:
        print("RDK 默认设备离线，请先恢复连接。")
    else:
        print("未匹配到有效默认口，请运行 setup 绑定。")
    if choices and not interactive:
        print("按口操作      python -I -B scripts/rdk_power.py menu   选 7，按当次清单选择端口。")
        print("通断与重启先预演，命令行加 --apply 才会执行。")
    return choices


def display(result):
    if "ports" in result:
        for row in result["ports"]:
            display(row)
        return
    if "devices" in result and "state" not in result:
        show_list(result["devices"])
        return
    if "state" not in result:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    labels = {"on": "已开启", "off": "已关闭", "bound": "已绑定为 RDK 默认供电口",
              "already_on": "已经开启，未写入", "already_off": "已经关闭，未写入",
              "would_on": "预演 · 将开启", "would_off": "预演 · 将关闭",
              "would_cycle": "预演 · 将关断后恢复", "verified_on": "已回读确认开启",
              "verified_off": "已回读确认关闭", "cycle_verified": "已回读确认关闭并恢复开启"}
    label = labels[result["state"]]
    if "seconds" in result:
        label += f"（关断确认后等待 {result['seconds']} 秒）"
    name = json.dumps(result["name"], ensure_ascii=False)
    print(f"{name} [{result['plug']}] / {result['channel']}  {label}")
    if result["state"] == "bound":
        show_list(result["devices"])
        return
    if result.get("shared"):
        print("该开关影响整组供电口。")
    if "power" in result:
        power = result["power"]
        if power["watts"] is None:
            reason = {"unavailable": "设备未提供明确的功率数据", "unsupported_model": "未适配该计量方式",
                      "read_failed": "功率读取失败"}[power["scope"]]
            print(reason + "，不能视为 0 W。")
        elif power.get("estimated"):
            print(f"端口估算 {power['volts']} V × {power['amps']} A ≈ {power['watts']} W")
        else:
            scope = "整机总功率" if power["scope"] == "device" else "端口功率"
            print(f"{scope} {power['watts']} W")


def run(args):
    try:
        installed = metadata.version("mijiaAPI")
    except metadata.PackageNotFoundError:
        installed = None
    require(installed == VERSION, "install_mijiaAPI_5.0.0")
    if args.action == "spec":
        return {"channels": describe(ports_for(args.urn))}
    auth = Path.home() / ".config/mijia-api/auth.json"
    if args.action == "setup" and not auth.is_file() and sys.stdin.isatty():
        subprocess.run([sys.executable, "-I", "-X", "utf8", "-m", "mijiaAPI", "login"])
    require(auth.is_file(), "login_required")
    plugs = outlets()
    if args.action == "list":
        return catalog(plugs)
    if args.action == "setup":
        require(sys.stdin.isatty(), "interactive_setup_or_use_bind")
        for i, d in enumerate(catalog(plugs)["devices"], 1):
            labels = " / ".join(p["channel"] for p in d["channels"] if not p["shared"])
            print(f"{i}. {d['name']}  [{d['plug']}]  "
                  + ((labels or "无独立端口") if d["online"] else "离线"))
        index = input("选择 RDK 设备序号（回车退出） ").strip()
        require(index.isdecimal() and 1 <= int(index) <= len(plugs), "selection_cancelled")
        args.plug = plugs[int(index)-1].ref
        args.channel = input("输入该设备的独立端口标签，例如 C2、S1 或 AC1 ").strip()
    plug, port = select(plugs, args.plug, args.channel)
    result = {"plug": plug.ref, "name": plug.name, "model": plug.model,
              "channel": port.label, "shared": port.shared}
    if args.all:
        return {"ports": [{**result, "channel": p.label, "shared": p.shared,
                           **operate(plug, p, args.action)}
                          for p in device_ports(plug).values()]}
    if args.action in ("bind", "setup"):
        if args.action == "setup" and port.label == "single":
            require(input("只有确认这是独立单路插座才可绑定，输入 single 确认 ").strip() == "single",
                    "selection_cancelled")
        is_on(plug, port)
        save_default(plug, port)
        return {**result, "state": "bound", **catalog(plugs)}
    return {**result, **operate(plug, port, args.action, args.apply, args.seconds, args.allow_group)}


def parse(argv):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--json", action="store_true", help="输出 JSON，放在子命令前")
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("setup", help="在本人终端选择默认端口")
    sub.add_parser("menu", help="在本人终端打开交互菜单")
    sub.add_parser("list", help="端口、默认绑定、控制方式与计量范围")
    sub.add_parser("spec", help="仅查询公开规格").add_argument("urn")
    for name, help_text in (("bind", "绑定默认口"), ("status", "查询开关"), ("power", "查询功率"),
                            ("on", "通电"), ("off", "断电"), ("cycle", "断电再通电")):
        cmd = sub.add_parser(name, aliases=["ensure-on"] if name == "on" else [],
                             help=help_text, allow_abbrev=False)
        cmd.add_argument("--plug", action=Once, required=name == "bind", help="list 返回的完整标识")
        cmd.add_argument("--channel", action=Once, required=name == "bind", help="例如 C2、S1、AC1")
        if name in ("status", "power"):
            cmd.add_argument("--all", action="store_true", help="只读查询已绑定设备的全部端口")
        if name in ("on", "off", "cycle"):
            cmd.add_argument("--apply", action="store_true", help="执行，省略时只预演")
            cmd.add_argument("--allow-group", action="store_true", help="明确允许操作整组")
        if name == "cycle":
            cmd.add_argument("--seconds", action=Once, type=int, help="确认关断后等待 1 至 60 秒")
    parser.set_defaults(apply=False, allow_group=False, seconds=None, all=False)
    args = parser.parse_args(argv)
    if args.action == "ensure-on":
        args.action = "on"
    if args.seconds is None:
        args.seconds = 5
    if not 1 <= args.seconds <= 60:
        parser.error("--seconds must be between 1 and 60")
    if getattr(args, "plug", None) is not None and not args.channel:
        parser.error("--plug requires --channel")
    if args.all and (args.channel is not None or args.plug is not None):
        parser.error("--all uses the bound device only")
    return args


def menu():
    require(sys.stdin.isatty(), "menu_requires_terminal")
    if not CONFIG.is_file():
        return main(["setup"])
    print("RDK 米家电源   1 功耗   2 全部端口功耗   3 通电   4 断电   5 断电重启")
    print("               6 重新绑定   7 端口清单与选口操作")
    choice = input("选一项，回车退出 ").strip()
    if choice in ("1", "2", "6"):
        return main({"1": ["power"], "2": ["power", "--all"], "6": ["setup"]}[choice])
    if choice == "7":
        choices = show_list(run(parse(["list"]))["devices"], interactive=True)
        if not choices:
            return 0
        index = input("选端口看具体命令，回车退出 ").strip()
        if not index:
            return 0
        require(index.isdecimal() and 1 <= int(index) <= len(choices), "selection_cancelled")
        device, item = choices[int(index)-1]
        print(f"\n{device['name']} [{device['plug']}] / {item['channel']}")
        commands = {}
        for i, (action, title) in enumerate(ACTIONS.items(), 1):
            if action in item["commands"]:
                command = item["commands"][action]
                commands[str(i)] = (action, command)
                print(f"{i}. {title}   python -I -B scripts/rdk_power.py {command}")
        print("上面的写命令只预演。命令行实际执行需加 --apply。")
        selection = input("选择操作，回车退出 ").strip()
        if not selection:
            return 0
        require(selection in commands, "selection_cancelled")
        action, command = commands[selection]
        if action in ("status", "power"):
            return main(command.split())
        args = parse(command.split())
    elif choice in ("3", "4", "5"):
        args = parse([{"3": "on", "4": "off", "5": "cycle"}[choice]])
    else:
        return 0
    with exclusive():
        preview = run(args)
        display(preview)
        if not preview["state"].startswith("would_"):
            return 0
        if args.action != "on":
            print("硬断电可能中断写盘。请先确认负载可安全断电。")
        confirmation = "APPLY GROUP" if preview["shared"] else "APPLY"
        if input(f"确认设备及影响范围后输入 {confirmation} 执行，其他输入取消 ").strip() != confirmation:
            print("已取消")
            return 0
        args.plug, args.channel = preview["plug"], preview["channel"]
        args.apply = True
        display(run(args))
    return 0


def main(argv=None):
    args = parse(argv)
    try:
        if args.action == "menu":
            return menu()
        if args.apply or args.action in ("bind", "setup"):
            with exclusive():
                result = run(args)
        else:
            result = run(args)
    except PowerError as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        if not args.json:
            help_text = {
                "install_mijiaAPI_5.0.0": "请在当前虚拟环境运行 python -m pip install mijiaAPI==5.0.0",
                "login_required": "请在本人终端运行 python -m mijiaAPI login",
                "no_default_run_setup": "尚未绑定设备，请先运行 setup。",
                "restore_unconfirmed_check_device_now": "恢复供电未确认，请立即在米家或设备现场核对。不要重复重启。",
                "off_unconfirmed_restored_on_do_not_repeat": "已恢复为开，但无法确认断电过程。请勿重复重启。",
                "write_unconfirmed_check_status": "写入结果未确认，请先用 status 复查。",
            }.get(str(exc))
            if help_text:
                print(help_text, file=sys.stderr)
        return 1
    except (KeyError, TypeError, IndexError, AttributeError, ValueError, OSError, EOFError):
        print('{"error":"check_local_config_or_device_data"}', file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('{"error":"interrupted_check_status"}', file=sys.stderr)
        return 130
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        display(result)
    return 3 if result.get("state", "").startswith("would_") else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
