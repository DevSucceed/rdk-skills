"""Host discovery. Never mount, format, select a disk for writing, or expose serial numbers."""
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time


def ports():
    from serial.tools.list_ports import comports
    return {p.device: p.description for p in comports()}


def run(args):
    proc = subprocess.run(args, stdin=subprocess.DEVNULL, capture_output=True, timeout=12)
    if proc.returncode:
        raise RuntimeError(f'{Path(args[0]).name} 查询失败。请检查环境和驱动。')
    return proc.stdout.decode('utf-8-sig', errors='replace')


def usb_disks():
    if sys.platform != 'win32':
        raise RuntimeError('USB 盘差异检测仅支持 Windows。请用系统的磁盘工具核对。')
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    code = (
        "$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        "$d=@(Get-Disk | Where-Object BusType -eq 'USB' | Select-Object "
        "Number,Size,FriendlyName,LogicalSectorSize,IsBoot,IsSystem,IsOffline,IsReadOnly,UniqueId,Path);"
        "ConvertTo-Json -InputObject $d -Compress"
    )
    raw = json.loads(run([str(shell), '-NoProfile', '-NonInteractive', '-Command', code]))
    result = {}
    for d in raw:
        # Keep the stable identity local. Numbers can be reused even within one run.
        if type(d.get('Size')) is not int or type(d.get('Number')) is not int:
            raise RuntimeError('USB 磁盘容量或编号未就绪。')
        key = (d['Path'], d['UniqueId'], d['Number'], d['Size'])
        if key in result or not d['Path']:
            raise RuntimeError('USB 磁盘标识不可靠，请人工核对。')
        result[key] = {'disk': int(d['Number']), 'bytes': int(d['Size']),
                       'ums': d['FriendlyName'] == 'Linux UMS disk 0' and d['LogicalSectorSize'] == 512,
                       'eligible': d['Size'] > 0 and all(d[k] is False for k in
                            ('IsBoot', 'IsSystem', 'IsOffline', 'IsReadOnly'))}
    return result


def fastboot_devices():
    if sys.platform != 'win32':
        raise RuntimeError('此实现使用 Windows 内置设备枚举。')
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    code = (
        "$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        "$d=@(Get-PnpDevice -PresentOnly | Where-Object {"
        "$_.InstanceId -like 'USB\\*' -and $_.FriendlyName -match 'Fastboot|Bootloader Interface'"
        "} | Select-Object -ExpandProperty InstanceId);ConvertTo-Json -InputObject $d -Compress"
    )
    return {node: {'mode': 'fastboot', 'eligible': True} for node in json.loads(run([str(shell), '-NoProfile', '-NonInteractive', '-Command', code]))}


def snapshot(target):
    return fastboot_devices() if target == 'nand' else usb_disks()


def difference(before, after):
    if before == after:
        return None
    added = after.keys() - before.keys()
    if len(added) != 1 or any(after.get(k) != v for k, v in before.items()):
        raise RuntimeError('多个设备变化或原设备消失，无法确认唯一新增目标。')
    key = next(iter(added))
    entry = after[key]
    if not entry['eligible']:
        raise RuntimeError('新设备为系统盘、启动盘、离线、只读或容量无效，停止。')
    if 'disk' in entry and any(d['disk'] == entry['disk'] for d in before.values()):
        raise RuntimeError('盘号复用，无法确认目标。')
    return key, entry


def wait_for_device(target, before, seconds, *, identity=False):
    end = time.monotonic() + seconds
    previous = None
    while time.monotonic() < end:
        current = difference(before, snapshot(target))
        if current is not None and current == previous:
            if identity:
                return current
            return {'state': 'candidate_only', 'target': target, **current[1],
                    'note': '只确认新增设备。请另核对介质、容量和连接，不代表已写入。'}
        if previous and current != previous:
            raise RuntimeError('新增设备不稳定，停止。')
        previous = current
        time.sleep(1)
    raise RuntimeError('未连续两次发现唯一新增设备，请查数据线、驱动和烧录模式。')


def image_check(image, checksum=None):
    """Stream the exact file named by the checksum. A checksum is not a board match."""
    path = Path(image)
    if not path.is_file() or not path.name.lower().endswith(('.img', '.img.xz')):
        raise ValueError('需要本地 .img 或 .img.xz 镜像，不能用校验文件代替。')
    if re.search(r'rdk[-_]?(?:x3|s100|s600|ultra)', path.name, re.I):
        raise ValueError('文件名指向其他板型，请选择 X5 镜像。')
    sums = [Path(str(path) + ext) for ext in ('.sha256', '.sha256sum', '.md5sum', '.md5')]
    ref = Path(checksum) if checksum else next((q for q in sums if q.is_file()), None)
    expected = None
    if ref:
        if not ref.is_file() or ref.stat().st_size > 65536:
            raise ValueError('校验文件无效。')
        matches = []
        lines = ref.read_text(encoding='utf-8-sig').strip().splitlines()
        for line in lines:
            m = re.fullmatch(r'([a-fA-F0-9]{32}|[a-fA-F0-9]{64})(?:[ \t]+\*?(.+))?', line.strip())
            if m and (m[2] in (path.name, './' + path.name) or (m[2] is None and len(lines) == 1)):
                matches.append(m[1].lower())
        if len(matches) != 1:
            raise ValueError('校验文件与镜像文件名不匹配，或有重复条目。')
        expected = matches[0]
    algo = 'md5' if expected and len(expected) == 32 else 'sha256'
    h = hashlib.new(algo, usedforsecurity=False)
    initial = path.stat()
    compressed = path.name.lower().endswith('.xz')
    with path.open('rb') as f:
        if initial.st_size < 512 or (f.read(6) == b'\xfd7zXZ\x00') != compressed:
            raise ValueError('文件过小或压缩格式与扩展名不一致。')
        f.seek(0)
        for block in iter(lambda: f.read(4 * 1024 * 1024), b''):
            h.update(block)
    final = path.stat()
    if (initial.st_size, initial.st_mtime_ns, initial.st_ino) != (final.st_size, final.st_mtime_ns, final.st_ino):
        raise ValueError('读取期间镜像已变化，请重新校验。')
    if expected and h.hexdigest() != expected:
        raise ValueError('镜像校验失败。不要烧录。')
    return {'state': 'checksum_match' if expected else 'no_reference',
            'bytes': initial.st_size, algo: h.hexdigest(), 'extract_img_first': compressed,
            'note': '校验只覆盖当前文件，需另核对官方来源、板型和解压后大小。'}
