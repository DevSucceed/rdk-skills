"""Never send an empty line (U-Boot may repeat a command)."""
import re
import time
from board_profiles import BOARDS, x5_profile

# Backwards-compatible X5 views. Never infer parameters for a different family.
RATES = {k: b.baud for k, b in BOARDS.items() if b.driver == 'x5'}
COMMANDS = {m.target: m.command for m in x5_profile('x5-module').modes}
BANNER = r'(?m)^U-Boot\s+20[0-9]{2}\.'
PROMPT = r'(?m)^(?:=>|Hobot>)[ \t]*\Z'
COUNTDOWN = r'(?m)^(?:Hit any key to stop autoboot[ \t]*:[ \t]*|Hit <SPACE> key to stop autoboot in[ \t]+)[1-9]\d*s?[ \t]*\n?\Z'
FATAL = r'(?i)kernel panic|unable to mount root|emergency mode|VFS: Cannot open root'
LOGIN = r'(?m)^(?:[\w.-]+[ \t]+)?login:[ \t]*$'


def connect(port, board):
    profile = x5_profile(board)
    import serial
    from host import ports
    if port not in ports():
        raise ValueError('串口未被枚举，请先运行 list 核对。')
    s = serial.Serial(port=None, baudrate=profile.baud, timeout=0.12, write_timeout=1,
                      bytesize=8, parity='N', stopbits=1, xonxoff=False, rtscts=False, dsrdtr=False)
    s.port = port
    s.rts = s.dtr = False
    try:
        s.open()
    except serial.SerialException as err:
        raise RuntimeError('串口无法打开，请先检查驱动或关闭占用端口的终端。') from err
    return s


def clean(data):
    return re.sub(r'\x1b\[[0-9;?]*[a-zA-Z]', '', data.decode('utf-8', errors='replace')).replace('\r', '')


def receive(s):
    return s.read(min(4096, max(1, s.in_waiting)))


def listen(s, seconds, boot=False):
    end = time.monotonic() + seconds
    size, buf, markers = 0, b'', set()
    while time.monotonic() < end:
        block = receive(s)
        if not block:
            continue
        size += len(block)
        buf = (buf + block)[-16384:]
        text = clean(buf)
        for name, pattern in [('uboot', BANNER), ('prompt', PROMPT), ('x5', r'(?i)\bX5\b'),
                              ('kernel', r'Linux version \d'), ('login', LOGIN), ('fatal', FATAL)]:
            if re.search(pattern, text):
                markers.add(name)
        if boot and ('fatal' in markers or 'login' in markers):
            break
    state = 'rx_data' if size else 'quiet'
    if 'fatal' in markers:
        state = 'boot_error'
    elif boot:
        state = 'login_seen' if 'login' in markers else 'boot_unconfirmed'
    return {'state': state, 'port': s.port, 'baud': s.baudrate, 'format': '8N1',
            'rx_bytes': size, 'tx_bytes': 0, 'markers': sorted(markers)}


def until(s, pattern, seconds, future=None):
    end = time.monotonic() + seconds
    buf = bytearray()
    while time.monotonic() < end and len(buf) < 131072:
        if future is not None and future.done():
            future.result()
        block = receive(s)
        if not block:
            continue
        buf.extend(block)
        text = clean(buf)
        if re.search(r'(?im)^(?:Unknown command|Error:|Failed|No MMC|MMC: no card|.*login:)|Kernel panic', text):
            raise RuntimeError('串口返回错误或已进入系统，停止发送。')
        if re.search(pattern, text):
            return text
    raise RuntimeError('未识别预期的 U-Boot 输出，停止。请人工检查屏幕和接线。')


def send(s, data):
    if s.write(data) != len(data):
        raise RuntimeError('串口发送不完整，请人工检查。')


def query(s, cmd):
    send(s, cmd.encode('ascii') + b'\r')
    reply = until(s, PROMPT, 5)
    if not re.search(r'(?m)^(?:=>\s*)?' + re.escape(cmd) + r'\s*$', reply):
        raise RuntimeError('未看到完整的 U-Boot 命令回显，停止。')
    return reply


def enter_mode(s, board, target, seconds, future=None):
    """Watch a fresh boot. No reboot, erase, flash, or retry."""
    profile = x5_profile(board)
    mode = profile.mode(target)
    command = mode.command
    lines = until(s, COUNTDOWN, seconds, future)
    starts = list(re.finditer(BANNER, lines))
    current = lines[starts[-1].start():] if starts else ''
    names = re.findall(r'(?im)^Model:[ \t]*(.*?)[ \t]*$', current)
    if len(names) != 1 or not re.fullmatch(profile.model_pattern, names[0], re.I):
        raise RuntimeError('本次启动未确认预期 X5 板型，不中断启动。')
    send(s, b' ')
    until(s, PROMPT, 5)
    if future is not None:
        future.result()
    if target != 'nand':
        index = mode.mmc_index
        if index is None:
            raise ValueError('未配置 MMC 编号。')
        listing = query(s, 'mmc list')
        if not re.search(rf'(?m):\s*{index}(?:\s|$|\()', listing):
            raise RuntimeError('目标 MMC 编号未列出，保持在 U-Boot。')
        selected = query(s, f'mmc dev {index}')
        if re.findall(r'(?im)^mmc(\d+)(?:\(part \d+\))? is current device[ \t]*$', selected) != [str(index)]:
            raise RuntimeError('目标 MMC 未确认，保持在 U-Boot。')
        info = query(s, 'mmc info')
        kinds = re.findall(r'(?im)^(SD|MMC) version\s+\d', info)
        if [k.upper() for k in kinds] != [('SD' if target == 'sd' else 'MMC')]:
            raise RuntimeError('介质类型不符或未知，拒绝映射。')
        capacities = re.findall(r'(?im)^Capacity:\s*([1-9]\d*(?:\.\d+)?)\s*([GM]i?B)', info)
        if len(capacities) != 1:
            raise RuntimeError('无法确认介质容量，拒绝映射。')
        value, unit = capacities[0]
        scale = (1024 if 'i' in unit.lower() else 1000) ** (3 if unit.upper().startswith('G') else 2)
        expected = float(value) * scale
        tolerance = scale / 10 ** len(value.partition('.')[2])
    send(s, command.encode('ascii') + b'\r')
    if target == 'nand':
        return None
    report = until(s, r'(?im)^UMS:\s*LUN [^\n]*count 0x[0-9a-f]+[ \t]*\n', 10)
    rows = re.findall(r'(?im)^UMS:\s*LUN 0, dev mmc (\d+), hwpart 0, sector 0x0+, count (0x[0-9a-f]+)[ \t]*$', report)
    if len(rows) != 1 or rows[0][0] != str(index) or int(rows[0][1], 16) <= 0:
        raise RuntimeError('UMS 设备或扇区范围不符，不操作磁盘。')
    size = int(rows[0][1], 16) * 512
    if abs(size - expected) > tolerance:
        raise RuntimeError('UMS 扇区总数不符合 MMC 容量，停止。')
    return size


def leave_and_boot(s, seconds):
    # Called only after Windows has confirmed safe removal.
    send(s, b'\x03')
    until(s, PROMPT, 8)
    send(s, b'reset\r')
    return listen(s, seconds, boot=True)
