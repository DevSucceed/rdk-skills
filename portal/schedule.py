# 每个工具一份独立配置。默认不运行，首次触发由系统调度。
import os
import pathlib
import plistlib
import re
import stat
import subprocess
import sys

platform, tool, worker = SETTINGS
os.umask(0o077)
if sys.platform != platform or platform not in ("darwin", "linux") or tool not in (
        "agents", "claude", "gemini", "cursor", "dsh"):
    sys.exit("请核对平台和目标工具")
home = pathlib.Path(os.environ["HOME"])
label = "io.github.devsucceed.rdk-refresh-" + tool
script = home / ".config" / label / "refresh.py"
python = sys.executable
mac = platform == "darwin"
if not home.is_absolute() or home == home.parent or home.resolve() != home:
    sys.exit("请检查 HOME")
if not re.fullmatch(r"/[\w./@+ -]+", python) or not re.fullmatch(r"/[\w./@+ -]+", str(home)):
    sys.exit("请检查路径")
files = {script: ("# " + label + "\n" + worker).encode()}
if mac:
    unit = home / "Library/LaunchAgents" / (label + ".plist")
    files[unit] = plistlib.dumps(dict(Label=label, ProgramArguments=[python, "-I", str(script)],
                                       StartCalendarInterval=dict(Hour=9, Minute=15), Umask=0o077))
    enable = ["launchctl", "bootstrap", "gui/" + str(os.getuid()), str(unit)]
else:
    root = home / ".config/systemd/user"
    files[root / (label + ".service")] = (
        f"# {label}\n[Service]\nType=oneshot\nUMask=0077\n"
        f'ExecStart="{python}" -I "{script}"\n').encode()
    files[root / (label + ".timer")] = (
        f"# {label}\n[Timer]\nOnCalendar=*-*-* 09:15:00\nPersistent=true\n"
        "[Install]\nWantedBy=timers.target\n").encode()
    enable = ["systemctl", "--user", "enable", "--now", label + ".timer"]


def guard(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o7022:
        sys.exit("拒绝不安全的配置路径")


guard(home)
written = {}
try:
    for path, data in files.items():
        parent = home
        for part in path.parent.relative_to(home).parts:
            parent = parent / part
            parent.mkdir(mode=0o700, exist_ok=True)
            guard(parent)
        with path.open("xb") as stream:
            written[path] = os.fstat(stream.fileno())
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    if not mac:
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=True)
    subprocess.run(enable, check=True)
except BaseException:
    for path, info in written.items():
        if os.path.samestat(path.lstat(), info):
            path.unlink()
    sys.exit("配置失败或已有同名任务，请先检查用户服务状态")
print("已配置每日 09:15 本地时间检查，实际运行取决于用户服务。")
