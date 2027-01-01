"""Pinned, single-channel bridge to dev-rdk-mijia-power."""
import json
import os
from pathlib import Path
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager


class Power:
    def __init__(self, channel):
        self.script = Path(__file__).resolve().parents[2] / "dev-rdk-mijia-power/scripts/rdk_power.py"
        self.python = os.environ.get("RDK_POWER_PYTHON", sys.executable)
        self.binding = Path.home() / ".config/rdk-mijia-power/target.json"
        self.channel = channel
        if not self.script.is_file() or not self.binding.is_file():
            raise ValueError("需要同级 dev-rdk-mijia-power 和已绑定的独立供电口。")
        self.pin = json.loads(self.binding.read_text(encoding="utf8"))
        if not self.pin.get('plug') or self.pin.get('channel') != channel:
            raise ValueError("米家默认口与指定通道不一致。")
        self.check()

    def request(self, *args):
        if self.pin != json.loads(self.binding.read_text(encoding="utf8")):
            raise RuntimeError("米家绑定已变化。")
        p = subprocess.run([self.python, "-I", "-B", "-X", "utf8", str(self.script), "--json", *args],
                           stdin=subprocess.DEVNULL, capture_output=True, check=False)
        if p.returncode != 0:
            raise RuntimeError("米家操作未确认。请立即核对供电状态，不要重复断电。")
        r = json.loads(p.stdout)
        if r.get('shared') is not False or r.get('plug') != self.pin['plug'] or r.get('channel') != self.channel:
            raise RuntimeError("无法确认单路供电绑定。")
        return r

    def check(self):
        if self.request("status").get("state") != "on":
            raise RuntimeError("目标端口未开启，未执行断电。")

    def cycle(self):
        r = self.request("cycle", "--seconds", "5", "--plug", self.pin["plug"],
                         "--channel", self.channel, "--apply")
        if r.get("state") != "cycle_verified" or r.get("final") != "on":
            raise RuntimeError("供电恢复未确认。请立即核对。")

    @contextmanager
    def restarting(self):
        # Start listening before power restoration. Never repeat a failed cycle.
        with ThreadPoolExecutor(max_workers=1) as pool:
            task = pool.submit(self.cycle)
            try:
                yield task
            finally:
                task.result()
