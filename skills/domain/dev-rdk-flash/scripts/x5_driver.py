"""X5-specific inventory, command planning and local execution."""
import json
from pathlib import Path
import subprocess

import automatic
from board_profiles import x5_profile
import console
import host
import platform_io


def plan(board, target):
    profile = x5_profile(board)
    mode = profile.mode(target)
    return {'board': board, 'target': target, 'medium': mode.medium,
            'baud': profile.baud, 'command': mode.command, 'expect': mode.expect}


def inventory(board):
    profile = x5_profile(board)
    power = Path(__file__).resolve().parents[2] / 'dev-rdk-mijia-power/scripts/rdk_power.py'
    channel = None
    config = Path.home() / '.config/rdk-mijia-power/target.json'
    try:
        value = json.loads(config.read_text(encoding='utf8'))['channel']
        if isinstance(value, str) and value.isprintable() and len(value) <= 16:
            channel = value
    except (OSError, ValueError, KeyError, TypeError):
        pass
    disks = None
    if platform_io.system() == 'windows':
        try:
            disks = list(host.usb_disks().values())
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
            pass
    return {'state': 'inventory', 'board': board, 'baud': profile.baud,
            'ports': host.ports(), 'power_skill': power.is_file(), 'bound_channel': channel, 'usb_disks': disks,
            'modes': [plan(board, m.target) for m in profile.modes]}


def execute(a, progress):
    x5_profile(a.board)
    if a.action == 'list':
        return inventory(a.board)
    if a.action == 'image':
        return host.image_check(a.file, a.checksum)
    if a.action in ('probe', 'boot'):
        with console.connect(a.port, a.board) as s:
            return console.listen(s, a.seconds, a.action == 'boot')
    choice = plan(a.board, a.target)
    if a.action == 'plan':
        return {'state': 'preview', **choice, 'note': '未打开串口或执行指令。'}
    if a.action == 'auto':
        return automatic.workflow(a, progress)
    before = host.snapshot(a.target)
    progress('已记录主机基线，仅等待唯一新增设备。')
    return host.wait_for_device(a.target, before, a.seconds)
