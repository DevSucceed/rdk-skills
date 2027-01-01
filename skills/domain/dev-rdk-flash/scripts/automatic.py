"""C2 -> U-Boot -> UMS -> optional SD image -> safe ejection -> boot evidence."""
from contextlib import contextmanager, nullcontext
import hashlib
import lzma
from pathlib import Path
import re
import sys
import tempfile

import console
import host
from power_bridge import Power
import windows_ums as usb
from windows_ums import require

BLOCK = 4 * 1024 * 1024


@contextmanager
def prepare(image, checksum):
    """Freeze a verified copy before touching power. The host needs space for the raw image."""
    path = Path(image)
    require(re.match(r'(?i)^rdk[-_]x5[-_].+\.img(?:\.xz)?$', path.name), '请使用明确标识 RDK X5 的官方镜像。')
    result = host.image_check(path, checksum)
    require(result['state'] == 'checksum_match', '缺少官方校验文件。')
    algo = 'sha256' if 'sha256' in result else 'md5'
    verify = hashlib.new(algo, usedforsecurity=False)
    raw_hash = hashlib.sha256()
    size = 0
    with tempfile.TemporaryFile() as copied, path.open('rb') as src:
        for data in iter(lambda: src.read(BLOCK), b''):
            verify.update(data)
            copied.write(data)
        require(verify.hexdigest() == result[algo], '镜像在校验后发生变化。')
        copied.seek(0)
        xz = result['extract_img_first']
        temp = tempfile.TemporaryFile() if xz else nullcontext(copied)
        with temp as raw:
            if xz:
                with lzma.LZMAFile(copied) as stream:
                    for data in iter(lambda: stream.read(BLOCK), b''):
                        raw.write(data)
                raw.seek(0)
            for data in iter(lambda: raw.read(BLOCK), b''):
                if not size:
                    require(data[510:512] == b'\x55\xaa', '未识别到系统磁盘分区表。')
                raw_hash.update(data)
                size += len(data)
            require(size >= 512 and size % 512 == 0, '镜像不是完整扇区。')
            raw.seek(0)
            yield raw, size, raw_hash.hexdigest()


def transfer(prepared, disk):
    raw, size, expected = prepared
    written = 0
    while written < size:
        data = raw.read(min(BLOCK, size - written))
        require(data and disk.write(data) == len(data), '短写入，停止。')
        written += len(data)
    disk.flush()
    disk.rewind()
    readback = hashlib.sha256()
    remaining = size
    while remaining:
        count = min(BLOCK, remaining)
        data = disk.read(count)
        require(len(data) == count, '回读不完整，停止。')
        readback.update(data)
        remaining -= count
    require(readback.hexdigest() == expected, '回读校验不符。保持 UMS，禁止重启。')
    return {'written': written, 'verified_bytes': size, 'sha256': expected}


def workflow(a, progress):
    """Never take a disk number or power-device id from CLI input."""
    writing = bool(a.image)
    require(a.target != 'emmc' or a.board == 'x5-module', 'eMMC 只适用于 X5 Module。')
    if a.overwrite != writing or (a.checksum and not writing):
        raise ValueError('写入需要同时指定 --image 和 --overwrite。不写入请省略两者。')
    require(not writing or a.target == 'sd', '镜像写入仅支持 SD 卡。')
    if not a.apply:
        return {'state': 'preview', 'port': a.port, 'board': a.board, 'channel': a.channel,
                'target': a.target, 'command': console.COMMANDS[a.target], 'will_overwrite': writing,
                'note': '预演。未打开串口、重启或写入。'}
    require(sys.platform == 'win32', '自动流程使用 Windows 的设备枚举和安全移除接口。')
    if writing:
        usb.check_admin()
    with prepare(a.image, a.checksum) if writing else nullcontext(None) as prepared:
        power = Power(a.channel)
        before = host.snapshot(a.target)
        require(not before, '请先移除无关 USB 存储或其他 Fastboot 设备，防止目标混淆。')
        with console.connect(a.port, a.board) as s:
            s.reset_input_buffer()
            progress('串口已打开，米家绑定口将断电 5 秒。')
            with power.restarting() as future:
                size = console.enter_mode(s, a.board, a.target, a.seconds, future)
            progress('已切换模式，等待唯一新增设备。')
            if a.target == 'nand':
                return host.wait_for_device(a.target, before, a.seconds)
            key, disk = host.wait_for_device(a.target, before, a.seconds, identity=True)
            usb.confirm(before, key, disk, size)
            _, parent_id, _ = usb.identify(disk['disk'])
            result = {'target': a.target, 'mapped_bytes': size, 'written': 0, 'power_cycle': 'verified'}
            if prepared is not None:
                require(prepared[1] <= size, '镜像超过 SD 卡容量，未写入。')
                progress('独立核对目标并锁定卷，开始写入与全量回读。')
                with usb.locked(before, key, disk, size, parent_id) as device:
                    result.update(transfer(prepared, device))
                progress(f'回读一致，共 {result["written"]} 字节。')
            usb.eject(before, key, disk, size, parent_id)
            progress('已安全移除映射盘，退出 UMS 并重启，等待串口登录提示。')
            boot = console.leave_and_boot(s, a.boot_seconds)
            result['state'] = boot['state']
            result['markers'] = boot['markers']
            result['safe_eject'] = True
            return result
