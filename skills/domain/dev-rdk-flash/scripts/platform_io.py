"""Host routing. Use a single OS for a live power/serial/USB transaction."""
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys

import host
from board_profiles import BOARDS


def system():
    if sys.platform == 'win32':
        return 'windows'
    if sys.platform == 'darwin':
        return 'macos'
    if sys.platform.startswith('linux'):
        if 'microsoft' in platform.release().lower() or os.environ.get('WSL_DISTRO_NAME'):
            return 'wsl'
        return 'linux'
    return 'unsupported'


def win_path(p):
    result = subprocess.run(['wslpath', '-w', str(Path(p).resolve(strict=True))],
                            capture_output=True, timeout=10, encoding='utf-8')
    name = result.stdout.rstrip('\r\n')
    if result.returncode or not re.match(r'^[a-zA-Z]:\\', name):
        raise ValueError('WSL 联动时请将技能和镜像放在 Windows 本地磁盘，例如 /mnt/c 下。')
    return name


def win_request(a):
    """Forward only parsed, explicit values. No shell expansion or mutation retries."""
    if not BOARDS[a.board].driver:
        raise ValueError('板型尚未接入，不转发硬件操作。')
    exe = Path(os.environ.get('RDK_WINDOWS_PYTHON', ''))
    if not (exe.is_absolute() and exe.is_file() and exe.name.lower() == 'python.exe'):
        raise RuntimeError('WSL 未定位 Windows Python。请设置 RDK_WINDOWS_PYTHON 或使用配套入口。')
    args = [str(exe), '-I', '-B', '-u', '-X', 'utf8', win_path(Path(__file__).with_name('rdk_flash.py')),
            '--json', a.action, '--board', a.board]
    if a.action not in ('list', 'probe', 'boot', 'watch', 'auto'):
        raise ValueError('此操作应在本地运行。')
    if a.action in ('probe', 'boot', 'auto'):
        if not re.fullmatch('COM[1-9][0-9]*', a.port, re.I):
            raise ValueError('自动联动使用 Windows 枚举出的 COM 口。Linux 串口可用 probe 和 boot。')
        args += ['--port', a.port.upper()]
    if a.action in ('auto', 'watch'):
        args += ['--target', a.target]
    if a.action != 'list':
        args += ['--seconds', str(a.seconds)]
    if a.action == 'auto':
        if a.overwrite != bool(a.image) or (a.checksum and not a.image):
            raise ValueError('写入模式必须同时指定 --image 和 --overwrite。')
        if a.image and not BOARDS[a.board].mode(a.target).writable:
            raise ValueError('此板型未开放所选介质的写入。')
        args += ['--channel', a.channel, '--boot-seconds', str(a.boot_seconds)]
        if a.image:
            args += ['--image', win_path(a.image)]
        if a.checksum:
            args += ['--checksum', win_path(a.checksum)]
        if a.overwrite:
            args.append('--overwrite')
        if a.apply:
            args.append('--apply')
    proc = subprocess.run(args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, encoding='utf-8')
    try:
        data = json.loads(proc.stdout)
    except ValueError as error:
        raise RuntimeError('Windows 端未返回完整结果。请核对硬件状态，不要重复重启。') from error
    if not isinstance(data, dict) or not data.get('state') or proc.returncode not in (0, 1, 3):
        raise RuntimeError('Windows 接口异常，停止执行。')
    if proc.returncode and data['state'] not in ('error', 'interrupted', 'boot_error', 'quiet',
                                                'boot_unconfirmed', 'no_reference'):
        raise RuntimeError('Windows 返回状态不一致。')
    data['platform'] = 'wsl'
    data['hardware_host'] = 'windows'
    return data


def route(a):
    """None means run the original local operation, without changing its arguments."""
    kind = system()
    if kind == 'wsl':
        if a.action == 'list' and os.environ.get('RDK_WINDOWS_PYTHON'):
            result = win_request(a)
            if result['state'] == 'inventory':
                result['ports'].update(host.ports())
            return result
        if a.action == 'watch' or (a.action == 'auto' and a.apply):
            return win_request(a)
        if a.action in ('probe', 'boot') and re.fullmatch('COM[1-9][0-9]*', a.port, re.I):
            return win_request(a)
    if kind != 'windows' and (a.action == 'watch' or (a.action == 'auto' and a.apply)):
        raise RuntimeError('此平台尚未完成 USB 设备身份、锁定与弹出验证。未重启或写入。')
    return None


def describe(a, result):
    """Report the frontend separately from the host that owns the hardware."""
    kind = system()
    result.setdefault('platform', kind)
    if result.get('state') == 'inventory':
        if kind == 'windows':
            result['hardware_host'] = 'windows'
        result['capabilities'] = ['list', 'probe', 'boot', 'image', 'plan', 'auto-preview']
        if result.get('hardware_host') == 'windows':
            result['capabilities'].extend(['watch', 'auto-map'])
            result['capabilities'].extend(m.target + '-write' for m in BOARDS[a.board].modes if m.writable)
    return result
