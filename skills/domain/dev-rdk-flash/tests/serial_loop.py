"""Optional Linux/macOS PTY integration. Never accesses physical ports, power or disks."""
from concurrent.futures import ThreadPoolExecutor
import os
import pty
import select
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import console
import host


def emulate(master):
    def expect(data):
        actual = b''
        while len(actual) < len(data):
            if not select.select([master], [], [], 4)[0]:
                raise RuntimeError('No response from controller')
            actual += os.read(master, 256)
        if actual != data:
            raise RuntimeError(f'Unexpected serial command: {actual!r}')

    def emit(text):
        os.write(master, text.encode('ascii'))

    emit('U-Boot 2022.10+ (test)\r\nModel: Horizon X5\r\nHit <SPACE> key to stop autoboot in  1s')
    expect(b' ')
    emit('\r\nHobot>')
    for cmd, output in [('mmc list', 'sdio-host: 1 (SD)'),
                        ('mmc dev 1', 'mmc1 is current device'),
                        ('mmc info', 'SD version 3.0\r\nCapacity: 29.7 GiB')]:
        expect(cmd.encode('ascii') + b'\r')
        emit(cmd + '\r\n' + output + '\r\nHobot>')
    expect(b'ums 0 mmc 1\r')
    emit('UMS: LUN 0, dev mmc 1, hwpart 0, sector 0x0, count 0x3b72400\r\n')
    expect(b'\x03')
    emit('\r\nHobot>')
    expect(b'reset\r')
    emit('U-Boot 2022.10+ (test)\r\nModel: Horizon X5\r\nLinux version 6.1\r\nubuntu login: ')


def main():
    master, slave = pty.openpty()
    try:
        label = os.ttyname(slave)
        with patch.object(host, 'ports', return_value={label: 'test PTY'}), \
                console.connect(label, 'x5') as serial, ThreadPoolExecutor(max_workers=1) as pool:
            board = pool.submit(emulate, master)
            size = console.enter_mode(serial, 'x5', 'sd', 4)
            result = console.leave_and_boot(serial, 4)
            board.result()
            if size != 31914983424 or result['state'] != 'login_seen':
                raise RuntimeError('Serial evidence did not match')
            print('PASS PTY 115200 8N1, U-Boot, MMC, UMS, reset, login')
    finally:
        os.close(slave)
        os.close(master)


if __name__ == '__main__':
    main()
