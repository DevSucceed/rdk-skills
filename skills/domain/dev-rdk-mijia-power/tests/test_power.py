"""Offline contract tests. No account, CLI installation, network or real outlet needed."""
import contextlib
import io
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import rdk_power as power

URN = "urn:miot-spec-v2:device:outlet:0000A002:demo-socket:1"
PLUG = power.Plug("RDK 测试台", "demo-did", "demo.plug", URN, True)
LISTING = f"""设备列表:
  - {PLUG.name}
    did: {PLUG.did}
    model: {PLUG.model}
    spec_type: {URN}
    home: demo
    room: lab
    online: True"""


class PowerTest(unittest.TestCase):
    def setUp(self):
        self.switch = {
            "iid": 2, "type": "urn:miot-spec-v2:service:switch:0000780C:demo:1",
            "properties": [
                {"iid": 1, "type": "urn:miot-spec-v2:property:on:00000006:demo:1",
                 "format": "bool", "access": ["read", "write"]},
                {"iid": 2, "type": "urn:miot-spec-v2:property:fault:00000009:demo:1"},
            ],
        }
        self.raw = {"type": URN, "services": [
            {"iid": 3, "type": "urn:miot-spec-v2:service:indicator-light:demo:1"},
            self.switch,
        ]}
        self.mapped = {"spec_type": URN, "properties": [
            {"name": "on-3", "type": "bool", "rw": "rw", "method": {"siid": 3, "piid": 1}},
            {"name": "on-2", "type": "bool", "rw": "rw", "method": {"siid": 2, "piid": 1}},
            {"name": "fault", "rw": "r", "method": {"siid": 2, "piid": 2}},
        ]}
        self.listing = LISTING
        self.readings = ["False"]
        self.fault = "0"
        self.writes = []
        self.ack = f"{PLUG.name} ({PLUG.did}) 的 on-2 值已设置为 true"
        self.version = self.mock(power.metadata, "version", return_value="5.0.0")
        self.auth = self.mock(Path, "is_file", return_value=True)
        self.mock(power, "load_spec", return_value=self.raw)
        self.mock(power.time, "sleep")
        self.subprocess = self.mock(power.subprocess, "run", side_effect=self.invoke)

    def mock(self, obj, attr, **kwargs):
        patcher = patch.object(obj, attr, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    def invoke(self, cmd, **kwargs):
        self.assertEqual(cmd[:6], [sys.executable, "-I", "-X", "utf8", "-m", "mijiaAPI"])
        args = cmd[6:]
        self.assertEqual(kwargs["timeout"], 30)
        if args == ["-l"]:
            out = self.listing
        elif args == ["--get_device_info", self.raw["type"]]:
            out = json.dumps(self.mapped)
        elif args[0] == "get":
            self.assertEqual(args[1:4], ["--did", PLUG.did, "--prop_name"])
            self.assertIn(args[4], ("fault", "on-2", "on-6"))
            value = self.fault if args[4] == "fault" else self.readings.pop(0)
            out = f"{PLUG.name} ({PLUG.did}) 的 {args[4]} 值为 {value}"
        elif args[0] == "set":
            self.writes.append(args)
            if self.ack is None:
                raise subprocess.TimeoutExpired(cmd, 30)
            out = self.ack
        else:
            self.fail("Unexpected command")
        return subprocess.CompletedProcess(cmd, 0, out + "\n", "private diagnostic")

    def call(self, *args, code=0):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            result = power.main(args)
        self.assertEqual(result, code, stderr.getvalue())
        text = stdout.getvalue() + stderr.getvalue()
        for field in (PLUG.did, "private diagnostic", "room:", "home:"):
            self.assertNotIn(field, text)
        return json.loads(text)

    def ensure(self, code=0):
        return self.call("ensure-on", "--plug", PLUG.ref, "--channel", "single", "--apply", code=code)

    def test_list_filters_other_devices_and_hides_identifiers(self):
        self.listing += LISTING[5:].replace("device:outlet", "device:light")
        self.assertEqual(self.call("list")["outlets"], [
            {"name": PLUG.name, "model": PLUG.model, "online": True, "plug": PLUG.ref, "channels": []}
        ])

    def test_spec_without_account(self):
        self.auth.return_value = False
        self.assertEqual(self.call("spec", URN)["properties"], {"on": "on-2", "fault": "fault"})
        self.assertEqual(self.call("list", code=1)["error"], "login_required")

    def test_wrong_cli_version(self):
        self.version.return_value = "4.0.0"
        self.ensure(code=1)
        self.subprocess.assert_not_called()

    def test_status_and_dry_run_never_write(self):
        self.readings = ["False", "False"]
        target = ["--plug", PLUG.ref, "--channel", "single"]
        self.assertEqual(self.call("status", *target)["state"], "off")
        result = self.call("ensure-on", *target, code=3)
        self.assertEqual(result["state"], "would_turn_on")
        self.assertFalse(self.writes)

    def test_only_full_apply_flag_can_write(self):
        for flag in ("--a", "--appl", "--apply=false"):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                power.main(["ensure-on", "--plug", PLUG.ref, "--channel", "single", flag])
        self.subprocess.assert_not_called()

    def test_reject_ambiguous_command_lines(self):
        for options in ([], ["--channel", "s1", "--channel", "single"],
                        ["--channel", "single", "--plug", "other"]):
            with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                power.main(["ensure-on", "--plug", PLUG.ref, "--apply", *options])
        self.subprocess.assert_not_called()

    def test_master_switch_not_a_single_outlet(self):
        self.switch["comment"] = "总控开关"
        self.ensure(code=1)
        del self.switch["comment"]
        self.raw["services"].append({"type": "urn:demo:service:power-strip:demo:1"})
        self.ensure(code=1)
        self.assertFalse(self.writes)

    def test_readback_then_repeat(self):
        self.readings = ["False", "False", "True", "True"]
        self.assertEqual(self.ensure()["state"], "verified_on")
        self.assertEqual(self.ensure()["state"], "already_on")
        self.assertEqual(self.writes, [
            ["set", "--did", PLUG.did, "--prop_name", "on-2", "--value", "true"]
        ])

    def test_missing_renamed_ambiguous_or_offline(self):
        for listing in ("设备列表:", LISTING.replace(PLUG.name, "other"), LISTING + LISTING[5:],
                        LISTING.replace("True", "False"), LISTING.replace("True", "unknown"),
                        LISTING.replace("device:outlet", "device:light"), LISTING + "\nextra"):
            self.listing = listing
            self.ensure(code=1)
        self.assertFalse(self.writes)

    def test_multiple_channels_rejected(self):
        self.raw["services"].append({**self.switch, "iid": 5})
        self.assertEqual(self.ensure(code=1)["error"], "need_single_switch")
        self.assertFalse(self.writes)

    def strip(self, vendor="cuco", label="s1"):
        urn = next(key for key in power.STRIPS if f":{vendor}-" in key)
        self.raw["type"] = self.mapped["spec_type"] = urn
        self.listing = LISTING.replace(URN, urn)
        self.raw["services"].append({
            "iid": 6, "comment": label, "type": f"urn:{vendor}-spec:service:switch:demo:1",
            "properties": [{"iid": 1, "type": f"urn:{vendor}-spec:property:on:00000001:demo:1",
                            "format": "bool", "access": ["read", "write"]}],
        })
        self.mapped["properties"].append(
            {"name": "on-6", "type": "bool", "rw": "rw", "method": {"siid": 6, "piid": 1}}
        )
        self.ack = self.ack.replace("on-2", "on-6")

    def test_choose_label_not_service_order(self):
        self.strip()
        self.readings = ["False", "True"]
        result = self.call("ensure-on", "--plug", PLUG.ref, "--channel", "s1", "--apply")
        self.assertEqual(result["state"], "verified_on")
        self.assertEqual(self.writes, [
            ["set", "--did", PLUG.did, "--prop_name", "on-6", "--value", "true"]
        ])

    def test_strip_needs_exact_channel_and_consistent_spec(self):
        self.strip()
        self.ensure(code=1)
        for label in ("1", "on-2", "USB", "s2", "AC1"):
            self.call("ensure-on", "--plug", PLUG.ref, "--channel", label, "--apply", code=1)
        self.raw["services"][-1]["comment"] = "s4"
        self.call("ensure-on", "--plug", PLUG.ref, "--channel", "s1", "--apply", code=1)
        self.assertFalse(self.writes)

    def test_ac_strip_checks_fault_on_parent_without_writing_it(self):
        self.strip("oit", "AC1")
        self.fault = "1"
        result = self.call("ensure-on", "--plug", PLUG.ref, "--channel", "AC1", "--apply", code=1)
        self.assertEqual(result["error"], "outlet_fault_or_unknown")
        self.assertFalse(self.writes)

    def test_invalid_property_mapping(self):
        relay = self.mapped["properties"][1]
        for key, value in (("rw", "r"), ("type", "uint"), ("name", "on-3"), ("method", {})):
            with patch.dict(relay, {key: value}):
                self.ensure(code=1)
        self.assertFalse(self.writes)

    def test_fault_or_indeterminate_read(self):
        self.fault = "1"
        self.assertEqual(self.ensure(code=1)["error"], "outlet_fault_or_unknown")
        self.fault = "0"
        self.readings = ["None"]
        self.assertEqual(self.ensure(code=1)["error"], "unknown_switch_value")
        self.assertFalse(self.writes)

    def test_missing_fault_property(self):
        self.switch["properties"].pop()
        self.fault = "unexpected"
        self.readings = ["True"]
        self.assertEqual(self.ensure()["state"], "already_on")
        self.assertFalse(self.writes)

    def test_no_second_write_on_rejection_timeout_or_missing_confirmation(self):
        for ack in ("设置失败 private diagnostic", None, self.ack):
            self.ack = ack
            self.writes.clear()
            self.readings = ["False"] * 4
            self.assertEqual(self.ensure(code=1)["error"], "write_unconfirmed_check_status_do_not_retry")
            self.assertEqual(len(self.writes), 1)


if __name__ == "__main__":
    unittest.main(verbosity=2)
