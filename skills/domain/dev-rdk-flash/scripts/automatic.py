"""C2 -> U-Boot -> UMS -> optional SD image -> safe ejection -> boot evidence."""
from contextlib import contextmanager, nullcontext
import hashlib
import lzma
from pathlib import Path
import re
import struct
import sys
import tempfile
import zlib

import console
import host
from power_bridge import Power
import windows_ums as usb
from windows_ums import require

BLOCK = 4 * 1024 * 1024


def check_layout(raw, size):
    """Require populated partitions fully contained in the raw disk image."""
    raw.seek(0)
    sector = raw.read(512)
    require(sector[510:] == b'\x55\xaa' and size % 512 == 0, '镜像的引导签名或扇区长度异常。')
    mbr = [struct.unpack_from('<B3xB3xII', sector, i) for i in range(446, 510, 16)]
    sectors, spans = size // 512, []
    if any(kind == 0xee for _, kind, _, _ in mbr):
        header = bytearray(raw.read(512))
        require(header[:8] == b'EFI PART' and len(header) == 512, 'GPT 头缺失。')
        length, crc = struct.unpack_from('<II', header, 12)
        header[16:20] = bytes(4)
        require(92 <= length <= 512 and zlib.crc32(header[:length]) == crc, 'GPT 头校验失败。')
        lba, count, stride, crc = struct.unpack_from('<QIII', header, 72)
        require(2 <= lba < sectors and 0 < count <= 4096 and 128 <= stride <= 4096, 'GPT 表异常。')
        raw.seek(lba * 512)
        table = raw.read(count * stride)
        require(len(table) == count * stride and zlib.crc32(table) == crc, 'GPT 分区表校验失败。')
        for i in range(0, len(table), stride):
            if any(table[i:i + 16]):
                start, last = struct.unpack_from('<QQ', table, i + 32)
                require(start * 512 >= lba * 512 + len(table), '分区覆盖 GPT 表。')
                spans.append((start, last + 1))
    else:
        for status, kind, start, count in mbr:
            if not kind:
                continue
            require(status in (0, 128), 'MBR 分区状态非法。')
            spans.append((start, start + count))
    require(bool(spans), '镜像分区表为空。')
    bound = 1
    for start, end in sorted(spans):
        require(bound <= start < end <= sectors, '镜像分区重叠、越界或已截断。')
        bound = end
    raw.seek(0)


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
                raw_hash.update(data)
                size += len(data)
            check_layout(raw, size)
            yield raw, size, raw_hash.hexdigest()


def transfer(prepared, disk, evidence=None):
    raw, size, expected = prepared
    written = 0
    while written < size:
        data = raw.read(min(BLOCK, size - written))
        require(data and disk.write(data) == len(data), '短写入，停止。')
        written += len(data)
        if evidence is not None:
            evidence['written'] = written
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
    result = a.evidence = {'target': a.target, 'written': 0, 'verified_bytes': 0}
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
            result['power_cycle'] = 'verified'
            progress('已切换模式，等待唯一新增设备。')
            if a.target == 'nand':
                return host.wait_for_device(a.target, before, a.seconds)
            key, disk = host.wait_for_device(a.target, before, a.seconds, identity=True)
            usb.confirm(before, key, disk, size)
            _, parent_id, _ = usb.identify(disk['disk'])
            result['mapped_bytes'] = size
            if prepared is not None:
                require(prepared[1] <= size, '镜像超过 SD 卡容量，未写入。')
                progress('独立核对目标并锁定卷，开始写入与全量回读。')
                with usb.locked(before, key, disk, size, parent_id) as device:
                    result.update(transfer(prepared, device, result))
                progress(f'回读一致，共 {result["written"]} 字节。')
            usb.eject(before, key, disk, size, parent_id)
            result['safe_eject'] = True
            progress('已安全移除映射盘，退出 UMS 并重启，等待串口登录提示。')
            boot = console.leave_and_boot(s, a.boot_seconds)
            result['state'] = boot['state']
            result['markers'] = boot['markers']
            return result
