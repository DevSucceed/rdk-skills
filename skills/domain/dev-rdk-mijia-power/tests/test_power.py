"""Offline tests for MIoT discovery, target isolation, power reporting and recovery."""
import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import rdk_power as app
from power_spec import AP01, Meter, Port, PowerError, discover

URN = "urn:miot-spec-v2:device:outlet:0000A002:demo-plug:1"
PLUG = app.Plug("RDK 测试台", "demo-did", "demo.plug", URN, True)
C2 = Port("C2", "port-two-switch", (4, 5), (), Meter("port-two-info", "ta1208", 1, "model-type"))
LISTING = f"""设备列表:
  - {PLUG.name}
    did: {PLUG.did}
    model: {PLUG.model}
    spec_type: {URN}
    home: example
    room: lab
    online: True"""


def prop(pid=1, key="on", label="", fmt="bool", access=("read", "write"), unit=None):
    return {"type": f"urn:miot-spec-v2:property:{key}:00000006:demo:1", "iid": pid,
            "format": fmt, "access": access, "comment": label, "unit": unit}


def service(sid, label="", props=None, name="switch"):
    return {"type": f"urn:miot-spec-v2:service:{name}:0000780C:demo:1", "iid": sid,
            "comment": label, "properties": [prop()] if props is None else props}


def fixture(services, urn=URN):
    pairs = [(s["iid"], p) for s in services for p in s["properties"]]
    names = [p["type"].split(":")[3] for _, p in pairs]
    items = [{"name": key if names.count(key) == 1 else f"{key}-{sid}",
              "method": {"siid": sid, "piid": p["iid"]}, "type": p["format"],
              "rw": "rw" if "write" in p["access"] else "r"}
             for (sid, p), key in zip(pairs, names)]
    return urn, {"type": urn, "services": services}, {"spec_type": urn, "properties": items}


def station():
    props = [prop(18, "model-type", fmt="uint8", access=["read"])]
    for number, pid, label in (("one", 2, "C1"), ("two", 5, "C2"), ("three", 8, "C3"),
                               ("four", 10, "A")):
        props.append(prop(pid, f"port-{number}-switch", label + "口开关"))
        info = pid + (2 if pid in (2, 5) else 1)
        props.append(prop(info, f"port-{number}-info", fmt="uint32", access=["read"]))
    props.append(prop(6, "port-two-s-switch", "C2口安心充开关"))
    return fixture([service(4, "Charger", props, "charger")], AP01)


class Discovery(unittest.TestCase):
    def test_station_does_not_confuse_protocol_or_charging_mode_with_power(self):
        ports = discover(*station())
        self.assertEqual(set(ports), {"C1", "C2", "C3", "USB-A"})
        self.assertEqual(ports["C2"], C2)
        self.assertEqual([p.address for p in ports.values()], [(4, 2), (4, 5), (4, 8), (4, 10)])

    def test_new_strip_no_model_table_no_order_assumption(self):
        ports = discover(*fixture([service(2, "总控"), service(3, "s4"), service(6, "s1"),
                                   service(7, "USB开关"), service(10, "指示灯", name="indicator-light")]))
        self.assertEqual({k: v.key for k, v in ports.items()}, {"S4": "on-3", "S1": "on-6",
                                                                 "USB组": "on-7"})
        self.assertTrue(ports["USB组"].shared)

    def test_ac_labels_and_numbered_channels(self):
        ports = discover(*fixture([service(2, "总开关"), service(9, "AC4"), service(5, "开关2")]))
        self.assertEqual(ports["AC4"].key, "on-9")
        self.assertEqual(ports["S2"].key, "on-5")

    def test_single_outlet_ignores_light_threshold_and_energy_counter(self):
        ports = discover(*fixture([
            service(2), service(3, name="indicator-light"),
            service(4, props=[prop(1, "power", "阈值", "uint16", unit="watt")], name="max-power-limit"),
            service(5, props=[prop(1, "power-consumption", fmt="float", access=["read"], unit="kWh"),
                              prop(2, "electric-power", "单位0.01w", "uint32", ["read"], "watt")],
                    name="power-consumption")]))
        self.assertEqual(list(ports), ["single"])
        self.assertEqual(ports["single"].meter, Meter("electric-power", "device", 0.01))

    def test_ambiguous_unknown_or_master_is_never_a_fallback(self):
        for services in ([service(2), service(5)], [service(2, "总控")],
                         [service(2), service(3, name="power-strip")],
                         [service(2, props=[prop(access=["read"])])],
                         [service(2, props=[prop(fmt="uint8")])]):
            self.assertEqual(discover(*fixture(services)), {})
        with self.assertRaises(PowerError):
            discover(*fixture([service(3, "s1"), service(4, "s1")]))

    def test_mismatched_schema(self):
        for key, value in (("rw", "r"), ("type", "uint"), ("name", "lamp"), ("method", {})):
            urn, raw, mapped = fixture([service(2)])
            mapped["properties"][0][key] = value
            with self.assertRaises(PowerError):
                discover(urn, raw, mapped)

    def test_fault_is_checked_even_when_exposed_by_master(self):
        ports = discover(*fixture([service(2, "总控", [prop(), prop(3, "fault", fmt="uint8",
                                                                    access=["read"])]),
                                   service(5, "AC2")]))
        self.assertEqual(ports["AC2"].faults, ("fault",))

    def test_parent_power_strip_fault(self):
        parent = service(2, "总控", [prop(3, "fault", fmt="uint8", access=["read"])], "power-strip")
        ports = discover(*fixture([parent, service(3, "S1")]))
        self.assertEqual(ports["S1"].faults, ("fault",))

    def test_real_cli_boundary_filters_other_devices(self):
        listing = LISTING + LISTING[5:].replace("device:outlet", "device:light")
        with patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 0, listing)) as run:
            self.assertEqual(app.outlets(), [PLUG])
            self.assertEqual(run.call_args.args[0][-3:], ["-m", "mijiaAPI", "-l"])
        with patch.object(app, "cli", return_value=listing + "\nextra"):
            with self.assertRaises(PowerError):
                app.outlets()


class Commands(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.patch(app, "CONFIG", Path(tmp.name) / "target.json")
        self.patch(app, "ports_for", return_value={"C2": C2})
        self.pause = self.patch(app.time, "sleep")
        self.state = True
        self.writes = []
        self.responses = {}
        self.patch(app, "cli", side_effect=self.invoke)

    def patch(self, *args, **kwargs):
        p = patch.object(*args, **kwargs)
        self.addCleanup(p.stop)
        return p.start()

    def invoke(self, action, *args):
        self.assertEqual(args[:3], ("--did", PLUG.did, "--prop_name"))
        key = args[3]
        prefix = f"{PLUG.name} ({PLUG.did}) 的 {key} "
        if action == "get":
            value = self.responses.get(key, self.state)
            return prefix + f"值为 {value}"
        self.assertEqual(action, "set")
        self.assertEqual(key, C2.key)
        self.assertEqual(args[4], "--value")
        self.writes.append(args[5])
        self.state = args[5] == "true"
        return prefix + "值已设置为 " + args[5]

    def test_binding_pins_device_and_channel_across_reordering(self):
        app.save_default(PLUG, C2)
        self.assertNotIn(PLUG.did, app.CONFIG.read_text())
        other = app.Plug(PLUG.name, "other", PLUG.model, URN, True)
        self.assertEqual(app.select([other, PLUG], None, None), (PLUG, C2))
        for choices in ([], [other], [PLUG, PLUG], [app.Plug(**{**vars(PLUG), "online": False})]):
            with self.assertRaises(PowerError):
                app.select(choices, None, None)
        app.ports_for.return_value = {"C2": Port("C2", C2.key, (4, 9), (), None)}
        with self.assertRaises(PowerError):
            app.select([PLUG], None, None)

    def test_no_new_user_default_and_no_partial_or_unknown_target(self):
        for args in ((None, None), (None, "C2"), ("", "C2"), (PLUG.ref, ""), (PLUG.ref, "C1")):
            with self.assertRaises(PowerError):
                app.select([PLUG], *args)
        self.assertFalse(self.writes)

    def offline_account(self, plugs):
        self.patch(app.metadata, "version", return_value=app.VERSION)
        self.patch(app, "outlets", return_value=plugs)
        self.patch(Path, "home", return_value=app.CONFIG.parent)
        login = app.CONFIG.parent / ".config/mijia-api/auth.json"
        login.parent.mkdir(parents=True)
        login.touch()

    def test_setup_and_list_show_actual_default_and_controls(self):
        self.offline_account([PLUG])
        self.patch(sys.stdin, "isatty", return_value=True)
        with patch("builtins.input", side_effect=["1", "C2"]), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(app.main(["setup"]), 0)
        summary = out.getvalue().split("已绑定为 RDK 默认供电口")[-1]
        self.assertIn("★ RDK 默认", summary)
        self.assertIn("port-two-switch", summary)
        self.assertIn("cycle --seconds 5", summary)
        saved = app.CONFIG.read_bytes()
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(app.main(["--json", "list"]), 0)
        entry = json.loads(out.getvalue())["devices"][0]["channels"][0]
        self.assertTrue(entry["default"])
        self.assertEqual(app.CONFIG.read_bytes(), saved)
        self.assertFalse(self.writes)

    def test_bind_produces_targeted_copyable_previews_and_skips_offline(self):
        other = app.Plug("RDK 测试台", "demo-other", "demo.strip", "other", True)
        offline = app.Plug("未连接", "demo-offline", "demo.strip", "other", False)
        self.offline_account([other, PLUG, offline])
        group = Port("USB组", "on-7", (7, 1), (), None, True)
        app.ports_for.side_effect = lambda urn: {"C2": C2} if urn == URN else {group.label: group}
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(app.main(["--json", "bind", "--plug", PLUG.ref, "--channel", "C2"]), 0)
        rows = json.loads(out.getvalue())["devices"]
        usb, c2, unavailable = [d["channels"][0] for d in rows]
        self.assertEqual([usb["default"], c2["default"], unavailable["default"]], [False, True, False])
        self.assertFalse(unavailable["commands"])
        self.assertNotIn("power", usb["commands"])
        self.assertEqual(set(c2["commands"]), set(app.ACTIONS))
        for d in rows:
            port = d["channels"][0]
            for key, example in port["commands"].items():
                args = app.parse(example.split())
                self.assertEqual((args.plug, args.channel, args.action), (d["plug"], port["channel"], key))
                self.assertFalse(args.apply)
                if key in ("on", "off", "cycle"):
                    self.assertEqual(args.allow_group, port["shared"])
        self.assertNotIn(PLUG.did, out.getvalue())
        self.assertFalse(self.writes)

    def test_menu_lookup_pins_selected_nondefault_port(self):
        self.offline_account([PLUG])
        sibling = Port("C3", "port-three-switch", (4, 8), (), None)
        app.ports_for.return_value = {"C2": C2, "C3": sibling}
        app.save_default(PLUG, C2)
        before = app.CONFIG.read_bytes()
        self.patch(sys.stdin, "isatty", return_value=True)
        with patch("builtins.input", side_effect=["7", "2", "1"]), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(app.main(["menu"]), 0)
        self.assertIn("--channel C3", out.getvalue())
        self.assertEqual(app.cli.call_args.args[-1], sibling.key)
        self.assertEqual(app.CONFIG.read_bytes(), before)
        self.assertFalse(self.writes)

    def test_menu_cannot_apply_group_with_single_port_confirmation(self):
        self.offline_account([PLUG])
        group = Port("USB组", "on-7", (7, 1), (), None, True)
        app.ports_for.return_value = {"C2": C2, group.label: group}
        app.save_default(PLUG, C2)
        self.patch(sys.stdin, "isatty", return_value=True)
        with patch("builtins.input", side_effect=["7", "2", "4", "APPLY"]), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(app.main(["menu"]), 0)
        self.assertIn("已取消", out.getvalue())
        self.assertFalse(self.writes)

    def test_stale_mapping_is_not_highlighted(self):
        app.save_default(PLUG, C2)
        app.ports_for.return_value = {"C2": Port("C2", C2.key, (4, 11), (), None)}
        row = app.catalog([PLUG])["devices"][0]
        self.assertFalse(row["channels"][0]["default"])

    def test_binding_and_cycle_preview_via_entrypoint(self):
        self.offline_account([PLUG])
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(app.main(["bind", "--plug", PLUG.ref, "--channel", "c2"]), 0)
            self.assertEqual(app.main(["cycle"]), 3)
            self.assertEqual(app.main(["status", "--all"]), 0)
        self.assertNotIn(PLUG.did, output.getvalue())
        self.assertIn(PLUG.ref, output.getvalue())
        self.assertFalse(self.writes)
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(app.main(["--json", "cycle", "--seconds", "3", "--apply"]), 0)
        self.assertEqual(json.loads(output.getvalue())["final"], "on")
        self.assertEqual(self.writes, ["false", "true"])
        self.pause.assert_any_call(3)

    def test_menu_cancellation_never_writes(self):
        self.offline_account([PLUG])
        app.save_default(PLUG, C2)
        with patch.object(sys.stdin, "isatty", return_value=True), \
                patch("builtins.input", side_effect=["5", ""]), contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(app.main(["menu"]), 0)
        self.assertIn(PLUG.ref, out.getvalue())
        self.assertIn("C2", out.getvalue())
        self.assertFalse(self.writes)

    def test_single_switch_strip_requires_group_permission(self):
        strip = app.Plug("排插", "example", "demo.powerstrip.v1", URN, True)
        app.ports_for.return_value = {"single": Port("single", "on", (2, 1), (), None)}
        ports = app.device_ports(strip)
        self.assertTrue(ports["整排"].shared)
        with self.assertRaises(PowerError):
            app.save_default(strip, ports["整排"])

    def test_bad_or_repeated_arguments_fail_before_device_access(self):
        for line in ["on --plug a --channel C2 --plug b", "off --channel C1 --channel C2",
                     "cycle --seconds 0", "cycle --seconds 61", "cycle --seconds 2 --seconds 3",
                     "status --apply", "off --all --apply", "cycle --appl", "power --all --channel C2",
                     "on --plug a", "on --apply=false", "bind --channel C2"]:
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                app.parse(line.split())

    def test_on_off_are_idempotent_and_preview_does_not_write(self):
        for action in ("on", "off", "cycle", "status"):
            app.operate(PLUG, C2, action)
        self.assertFalse(self.writes)
        for action in ("on", "off", "off", "on", "on"):
            app.operate(PLUG, C2, action, True)
        self.assertEqual(self.writes, ["false", "true"])

    def test_cycle_requires_initial_power(self):
        self.state = False
        with self.assertRaises(PowerError):
            app.operate(PLUG, C2, "cycle", True)
        self.assertFalse(self.writes)

    def test_cycle_writes_only_target_and_waits_for_confirmation(self):
        result = app.operate(PLUG, C2, "cycle", True)
        self.assertEqual(result["state"], "cycle_verified")
        self.assertEqual(self.writes, ["false", "true"])
        self.assertEqual([a.args[0] for a in self.pause.call_args_list], [1, 5, 1])

    def test_interrupted_delay_attempts_restoration_once(self):
        self.pause.side_effect = [None, KeyboardInterrupt, None]
        with self.assertRaises(KeyboardInterrupt):
            app.operate(PLUG, C2, "cycle", True)
        self.assertEqual(self.writes, ["false", "true"])

    def test_unconfirmed_off_never_repeats(self):
        self.patch(app, "set_once", side_effect=[False, True])
        with self.assertRaisesRegex(PowerError, "off_unconfirmed"):
            app.operate(PLUG, C2, "cycle", True)
        self.assertEqual([a.args[2] for a in app.set_once.call_args_list], [False, True])

    def test_failed_restore_is_prominent(self):
        self.patch(app, "set_once", side_effect=[True, False])
        with self.assertRaisesRegex(PowerError, "restore_unconfirmed"):
            app.operate(PLUG, C2, "cycle", True)
        self.assertEqual(app.set_once.call_count, 2)

    def test_stale_read_rejection_or_timeout_not_reported_as_success(self):
        for ack in ("rejected", PowerError("timeout"), f"{PLUG.name} ({PLUG.did}) 的 {C2.key} 值已设置为 false"):
            self.state = True
            with patch.object(app, "cli", side_effect=[ack, *([self.invoke("get", "--did", PLUG.did,
                                                                           "--prop_name", C2.key)] * 3)]) as cli:
                self.assertFalse(app.set_once(PLUG, C2, False))
                self.assertEqual([a.args[0] for a in cli.call_args_list].count("set"), 1)

    def test_fault_unknown_value_and_group_protection(self):
        self.responses = {"fault": 1}
        bad = Port("AC1", "on-6", (6, 1), ("fault",), None)
        group = Port("USB组", "on-7", (7, 1), (), None, True)
        for port in (bad, group):
            with self.assertRaises(PowerError):
                app.operate(PLUG, port, "off", True)
        with self.assertRaises(PowerError):
            app.save_default(PLUG, group)
        self.responses[C2.key] = "?"
        with self.assertRaises(PowerError):
            app.operate(PLUG, C2, "on", True)
        self.assertFalse(self.writes)

    def test_telemetry_estimate_scope_and_missing_are_distinct(self):
        self.responses = {"model-type": 1, "port-two-info": 0x33050001, "load": 205}
        result = app.power_reading(PLUG, C2)
        self.assertEqual((result["volts"], result["amps"], result["watts"]), (5.1, 0.5, 2.55))
        self.responses["model-type"] = 2
        self.assertIsNone(app.power_reading(PLUG, C2)["watts"])
        total = Meter("load", "device", 0.01)
        for m, expected in ((None, None), (total, 2.05)):
            p = Port("S1", "on", (2, 1), (), m)
            self.assertEqual(app.power_reading(PLUG, p)["watts"], expected)
        self.assertFalse(self.writes)


if __name__ == "__main__":
    unittest.main(verbosity=2)
