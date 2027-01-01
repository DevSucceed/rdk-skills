"""Offline tests. Never open a real port or touch a disk device."""
import contextlib
from contextlib import contextmanager
import hashlib
import io
import json
import lzma
import random
import struct
import zlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import automatic
import windows_ums as usb
import console
import host
import rdk_flash as cli
import platform_io


class Serial:
    port = 'SIM'
    baudrate = 115200

    def __init__(self, *parts):
        self.parts = list(parts)
        self.tx = []

    @property
    def in_waiting(self):
        return len(self.parts[0]) if self.parts else 0

    def read(self, count):
        if not self.parts:
            raise AssertionError('unexpected read')
        return self.parts.pop(0)

    def write(self, b):
        self.tx.append(b)
        return len(b)

    def reset_input_buffer(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass


def boot(model='X5'):
    return f'U-Boot 2022.10\r\nModel: RDK {model}\r\nHit any key to stop autoboot:  2'.encode()


def sequence(i=1, kind='SD', model='X5'):
    return [boot(model), b'\r\n=> ', b'mmc list\r\ncontroller: 0\r\ncontroller: 1\r\n=> ',
            f'mmc dev {i}\r\nmmc{i} is current device\r\n=> '.encode(),
            f'mmc info\r\n{kind} version 3.0\r\nCapacity: 29.8 GiB\r\n=> '.encode(),
            f'UMS: LUN 0, dev mmc {i}, hwpart 0, sector 0x0, count 0x3b72400\r\n'.encode()]


def main(*args):
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(io.StringIO()):
        code = cli.main(['--json', *args])
    return code, json.loads(output.getvalue())


DISK = {'disk': 3, 'bytes': 32000000000, 'eligible': True}


class Commands(unittest.TestCase):
    def setUp(self):
        backend = patch('platform_io.system', return_value='windows')
        backend.start()
        self.addCleanup(backend.stop)
        for method in ['console.connect', 'host.snapshot', 'host.ports', 'host.run']:
            p = patch(method, side_effect=AssertionError('unexpected real device access'))
            p.start()
            self.addCleanup(p.stop)

    def test_table(self):
        for board, target, cmd, baud in [('x5', 'sd', 'ums 0 mmc 1', 115200),
                                         ('x5-module', 'emmc', 'ums 0 mmc 0', 921600),
                                         ('x5', 'nand', 'fastboot 0', 115200)]:
            rc, data = main('plan', '--board', board, '--target', target)
            self.assertEqual((rc, data['command'], data['baud']), (0, cmd, baud))

    def test_standard_x5_rejects_emmc(self):
        self.assertEqual(main('auto', '--port', 'SIM', '--target', 'emmc', '--apply')[0], 1)

    def test_enter_defaults_to_no_io(self):
        self.assertEqual(main('auto', '--target', 'sd', '--port', 'SIM')[1]['state'], 'preview')

    def test_duplicate_target_or_abbreviated_apply(self):
        for extra in [('--target', 'nand'), ('--app',), ('--apply', '--apply')]:
            with self.assertRaises(SystemExit):
                main('auto', '--target', 'sd', '--port', 'SIM', *extra)

    def test_negative_duration(self):
        with self.assertRaises(SystemExit):
            main('probe', '--port', 'SIM', '--seconds', '-1')

    def test_probe_quiet(self):
        s = Serial()
        with patch('console.connect', return_value=s), patch('console.time.monotonic', side_effect=[0, 10]):
            code, result = main('probe', '--port', 'SIM')
        self.assertEqual((code, result['state'], s.tx), (3, 'quiet', []))

    def test_boot_privacy_and_silence(self):
        s = Serial(boot(), b'\r\nLinux version 6.1\r\n', b'demo-host log', b'in: ')
        with patch('console.connect', return_value=s):
            rc, data = main('boot', '--port', 'SIM')
        self.assertEqual((rc, data['state'], s.tx), (0, 'login_seen', []))
        self.assertNotIn('demo-host', str(data))

    def test_panic(self):
        s = Serial(b'Kernel panic - not syncing')
        self.assertEqual(console.listen(s, 1, True)['state'], 'boot_error')
        self.assertFalse(s.tx)

    def test_wrong_board(self):
        for board in ['X3', 'X5 Module', 'S100']:
            s = Serial(boot(board))
            with self.assertRaises(RuntimeError):
                console.enter_mode(s, 'x5', 'sd', 2)
            self.assertFalse(s.tx)

    def test_login_no_cmd(self):
        s = Serial(b'ubuntu login: ')
        with self.assertRaises(RuntimeError):
            console.enter_mode(s, 'x5', 'sd', 1)
        self.assertFalse(s.tx)

    def test_wrong_media(self):
        for kind in ('MMC', 'unknown'):
            s = Serial(*sequence(kind=kind))
            with self.assertRaises(RuntimeError):
                console.enter_mode(s, 'x5', 'sd', 1)
            self.assertFalse(any(x.startswith(b'ums') for x in s.tx))

    def test_missing_mmc_index(self):
        s = Serial(boot(), b'=> ', b'mmc list\r\ncontroller: 0\r\n=> ')
        with self.assertRaises(RuntimeError):
            console.enter_mode(s, 'x5', 'sd', 1)
        self.assertEqual(s.tx, [b' ', b'mmc list\r'])

    def test_mmc_not_selected(self):
        seq = sequence()
        seq[3] = b'mmc dev 1\r\nmmc0 is current device\r\n=> '
        s = Serial(*seq)
        with self.assertRaises(RuntimeError):
            console.enter_mode(s, 'x5', 'sd', 1)
        self.assertEqual(s.tx[-1], b'mmc dev 1\r')

    def test_emmc(self):
        s = Serial(*sequence(0, 'MMC', 'X5 Module'))
        console.enter_mode(s, 'x5-module', 'emmc', 2)
        self.assertEqual(s.tx, [b' ', b'mmc list\r', b'mmc dev 0\r', b'mmc info\r', b'ums 0 mmc 0\r'])

    def test_nand_fastboot_only(self):
        s = Serial(boot(), b'\r\n=> ')
        console.enter_mode(s, 'x5', 'nand', 2)
        self.assertEqual(s.tx, [b' ', b'fastboot 0\r'])

    def test_nand_connected_refusal(self):
        with patch('automatic.Power', return_value=None), patch('host.snapshot', return_value={'preexisting': {}}):
            self.assertEqual(main('auto', '--target', 'nand', '--port', 'SIM', '--apply')[0], 1)

    def test_sd_commands(self):
        s = Serial(*sequence())
        self.assertEqual(console.enter_mode(s, 'x5', 'sd', 1), 31914983424)
        self.assertEqual(s.tx, [b' ', b'mmc list\r', b'mmc dev 1\r', b'mmc info\r', b'ums 0 mmc 1\r'])

    def test_unchanged_usb_is_not_a_candidate(self):
        self.assertIsNone(host.difference({'a': DISK}, {'a': DISK}))

    def test_reject_ambiguous_disks(self):
        for old, new in [({}, {'a': DISK, 'b': DISK}), ({'a': DISK}, {'b': DISK}),
                         ({}, {'sys': {**DISK, 'eligible': False}})]:
            with self.assertRaises(RuntimeError):
                host.difference(old, new)

    def test_removal_during_wait(self):
        with patch('host.snapshot', side_effect=[{}, {'a': DISK}, {}]), patch('host.time.sleep'):
            self.assertEqual(main('watch', '--target', 'sd')[0], 1)

    def test_watch_never_uses_serial(self):
        with patch('host.snapshot', side_effect=[{}, {'a': DISK}, {'a': DISK}]), patch('host.time.sleep'):
            self.assertEqual(main('watch', '--target', 'sd')[1]['state'], 'candidate_only')

    def test_ignore_serial_numbers(self):
        with patch('host.run', return_value='["private-serial"]'), patch('sys.platform','win32'), patch.dict('os.environ', SystemRoot='windows'):
            result = host.difference({}, host.fastboot_devices())[1]
            self.assertNotIn('private-serial', str(result))


class Image(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.img = Path(tmp.name) / 'rdk-x5-test.img'
        self.data = random.Random(42).randbytes(4096)
        self.img.write_bytes(self.data)

    def test_no_reference(self):
        self.assertEqual(main('image', str(self.img))[0], 3)

    def test_compressed(self):
        data = lzma.compress(self.data)
        p = self.img.with_suffix('.img.xz')
        p.write_bytes(data)
        ref = Path(str(p) + '.md5sum')
        ref.write_text(hashlib.md5(data, usedforsecurity=False).hexdigest() + '  ' + p.name)
        rc, d = main('image', str(p))
        self.assertEqual((rc, d['state'], d['extract_img_first']), (0, 'checksum_match', True))
        self.assertEqual(main('image', str(ref))[0], 1)

    def test_digest(self):
        ref = Path(str(self.img) + '.sha256')
        ref.write_text(hashlib.sha256(self.data).hexdigest() + ' *' + self.img.name)
        self.assertEqual(main('image', str(self.img))[0], 0)
        self.img.write_bytes(self.data[::-1])
        self.assertEqual(main('image', str(self.img))[0], 1)

    def test_wrong_name(self):
        ref = Path(str(self.img) + '.sha256')
        ref.write_text(hashlib.sha256(self.data).hexdigest() + ' *other.img')
        self.assertEqual(main('image', str(self.img))[0], 1)

    def test_fake_xz(self):
        self.assertEqual(main('image', str(self.img.rename(self.img.with_suffix('.img.xz'))))[0], 1)

    def test_wrong_board(self):
        self.assertEqual(main('image', str(self.img.rename(self.img.with_name('rdk-s100-test.img'))))[0], 1)



class Automatic(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.image = Path(tmp.name) / 'rdk-x5-unit.img'
        self.data = bytearray(random.Random(12).randbytes(4194816))
        self.data[446:510] = bytes(64)
        struct.pack_into('<B3xB3xII', self.data, 446, 0, 0x83, 2048, 6144)
        self.data[510:512] = b'\x55\xaa'
        self.image.write_bytes(self.data)
        Path(str(self.image) + '.sha256').write_text(hashlib.sha256(self.data).hexdigest())
        self.disk = io.BytesIO()
        self.disk.rewind = lambda: self.disk.seek(0)
        self.steps = []
        self.args = ['auto', '--port', 'SIM', '--target', 'sd', '--apply']
        self.extra = ['--image', str(self.image), '--overwrite']
        seq = sequence()
        seq[0] = b'U-Boot 2022.10+ (test)\r\nModel: Horizon X5\r\nHit <SPACE> key to stop autoboot in  1s'
        seq[2] = b'mmc list\r\nsdio-host@35040000: 0\r\nsdio-host@35020000: 1 (SD)\r\n=> '
        self.s = Serial(*(b.replace(b'=> ', b'Hobot>') for b in seq),
                        b'\r\nHobot>', b'U-Boot 2022.10\r\nModel: Horizon X5\r\nubuntu login: ')
        self.ums = {1: {'disk': 3, 'bytes': 31914983424, 'eligible': True, 'ums': True}}

        @contextmanager
        def power():
            self.steps.append('C2')
            yield None

        @contextmanager
        def locked(*args):
            self.steps.append('lock')
            yield self.disk

        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        for name, value in [('sys.platform', 'win32')]:
            self.stack.enter_context(patch(name, value))
        def mock(name, **kw):
            return self.stack.enter_context(patch(name, **kw))
        mock('automatic.Power').return_value.restarting = power
        mock('console.connect', return_value=self.s)
        mock('host.snapshot', side_effect=[{}, self.ums, self.ums])
        mock('host.usb_disks', return_value=self.ums)
        mock('host.run', side_effect=AssertionError('external command'))
        mock('host.time.sleep')
        mock('windows_ums.check_admin')
        mock('windows_ums.identify', return_value=(4, 'sim', {}))
        mock('windows_ums.locked', side_effect=locked)
        mock('windows_ums.eject', side_effect=lambda *a: self.steps.append('eject'))

    def test_no_write_hardware_trace(self):
        rc, data = main(*self.args)
        self.assertEqual((rc, data['state'], data['written']), (0, 'login_seen', 0))
        self.assertEqual(self.steps, ['C2', 'eject'])
        self.assertEqual(self.s.tx[-3:], [b'ums 0 mmc 1\r', b'\x03', b'reset\r'])

    def test_write_and_verify(self):
        rc, data = main(*self.args, *self.extra)
        self.assertEqual((rc, data['verified_bytes']), (0, len(self.data)))
        self.assertEqual(self.disk.getvalue(), self.data)
        self.assertEqual(self.steps, ['C2', 'lock', 'eject'])

    def test_compressed_write(self):
        path = self.image.with_suffix('.img.xz')
        packed = lzma.compress(self.data, preset=0)
        path.write_bytes(packed)
        Path(str(path) + '.sha256').write_text(hashlib.sha256(packed).hexdigest())
        self.assertEqual(main(*self.args, '--image', str(path), '--overwrite')[0], 0)
        self.assertEqual(self.disk.getvalue(), self.data)

    def test_bad_image_before_power(self):
        self.image.write_bytes(self.data[::-1])
        self.assertEqual(main(*self.args, *self.extra)[0], 1)
        self.assertFalse(self.steps)

    def test_empty_or_out_of_bounds_mbr(self):
        for count in (0, 100000):
            self.data[446:510] = bytes(64)
            if count:
                struct.pack_into('<B3xB3xII', self.data, 446, 0, 0x83, 1, count)
            self.image.write_bytes(self.data)
            Path(str(self.image) + '.sha256').write_text(hashlib.sha256(self.data).hexdigest())
            self.assertEqual(main(*self.args, *self.extra)[0], 1)
        self.assertFalse(self.steps)

    def test_gpt_table_and_corrupt_entry(self):
        self.data[450] = 0xee
        header, table = bytearray(512), bytearray(128)
        table[0] = 1
        struct.pack_into('<QQ', table, 32, 2048, 8191)
        header[:8] = b'EFI PART'
        struct.pack_into('<I', header, 12, 92)
        struct.pack_into('<QIII', header, 72, 2, 1, 128, zlib.crc32(table))
        struct.pack_into('<I', header, 16, zlib.crc32(header[:92]))
        self.data[512:1152] = header + table
        automatic.check_layout(io.BytesIO(self.data), len(self.data))
        self.data[1056] ^= 1
        with self.assertRaises(RuntimeError):
            automatic.check_layout(io.BytesIO(self.data), len(self.data))

    def test_unconfirmed_power_stops_before_mapping(self):
        from concurrent.futures import Future
        power = Future()
        power.set_exception(RuntimeError('power'))
        with self.assertRaises(RuntimeError):
            console.enter_mode(self.s, 'x5', 'sd', 2, power)
        self.assertFalse(self.s.tx)

    def test_mmc_size_inconsistent(self):
        self.s.parts[4] = self.s.parts[4].replace(b'29.8', b'3.8')
        self.assertEqual(main(*self.args, *self.extra)[0], 1)
        self.assertEqual(self.steps, ['C2'])

    def test_eject_failure_keeps_evidence(self):
        with patch('windows_ums.eject', side_effect=RuntimeError):
            rc, result = main(*self.args, *self.extra)
        self.assertEqual((rc, result['written'], result['verified_bytes']), (1, len(self.data), len(self.data)))
        self.assertEqual(result['power_cycle'], 'verified')
        self.assertNotIn(b'reset\r', self.s.tx)

    def test_no_overwrite_by_accident(self):
        for opts in [self.extra[:-1], ['--overwrite'], ['--checksum', 'fake']]:
            self.assertEqual(main(*self.args, *opts)[0], 1)
        self.assertFalse(self.steps)

    def test_bad_readback_stops_reset(self):
        self.disk.read = lambda size: b'Z' * size
        self.assertEqual(main(*self.args, *self.extra)[0], 1)
        self.assertEqual(self.steps, ['C2', 'lock'])
        self.assertNotIn(b'reset\r', self.s.tx)

    def test_size_mismatch(self):
        self.ums[1]['bytes'] += 512
        self.assertEqual(main(*self.args, *self.extra)[0], 1)
        self.assertEqual(self.steps, ['C2'])

    def test_wrong_disk_model(self):
        self.ums[1]['ums'] = False
        self.assertEqual(main(*self.args, *self.extra)[0], 1)
        self.assertEqual(self.steps, ['C2'])

    def test_safe_eject_failure_no_reset(self):
        with patch('windows_ums.eject', side_effect=RuntimeError):
            self.assertEqual(main(*self.args)[0], 1)
        self.assertNotIn(b'\x03', self.s.tx)
        self.assertNotIn(b'reset\r', self.s.tx)

    def test_stale_boot_identity(self):
        for extra in [boot('X5') + b'\r\n' + boot('S100'), boot('X3\r\nImage: X5 Module')]:
            s = Serial(extra)
            with self.assertRaises(RuntimeError):
                console.enter_mode(s, 'x5', 'sd', 1)
            self.assertFalse(s.tx)

    def test_ambiguous_selection(self):
        self.s.parts[3] = b'mmc dev 1\r\nmmc0 is current device\r\nmmc1 is current device\r\nHobot>'
        self.assertEqual(main(*self.args)[0], 1)
        self.assertNotIn(b'ums 0 mmc 1\r', self.s.tx)



class BoardRegistry(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        for name in ('platform_io.route', 'platform_io.subprocess.run', 'automatic.Power',
                     'console.connect', 'host.ports', 'host.usb_disks', 'host.image_check'):
            self.stack.enter_context(patch(name, side_effect=AssertionError('unexpected I/O ' + name)))

    def test_board_list_separates_available_and_reserved(self):
        rc, data = main('boards')
        self.assertEqual(rc, 0)
        rows = {x['board']: x for x in data['boards']}
        self.assertEqual(rows['x5']['targets'], ['sd', 'nand'])
        self.assertEqual(rows['x5-module']['targets'], ['sd', 'emmc', 'nand'])
        self.assertEqual(rows['x5']['write_targets'], ['sd'])
        for key in ('s100', 's600'):
            self.assertEqual(rows[key]['status'], 'reserved')
            self.assertIsNone(rows[key]['baud'])
            self.assertEqual(rows[key]['targets'] + rows[key]['write_targets'], [])

    def test_reserved_aliases(self):
        for name in ('S100', 'RDK-S100', 'S600', 'rdk-s600'):
            rc, row = main('list', '--board', name)
            self.assertEqual((rc, row['state'], row['modes']), (0, 'reserved', []))
            self.assertEqual(row['capabilities'], ['list'])
            self.assertNotIn('command', row)

    def test_reserved_stop_before_platform_or_power(self):
        for key in ('s100', 's600'):
            for action, args in [('probe', ['--port', 'SIM']), ('boot', ['--port', 'SIM']),
                                 ('watch', ['--target', 'nand']), ('image', ['dummy.img']),
                                 ('plan', ['--target', 'emmc']),
                                 ('auto', ['--target', 'sd', '--port', 'SIM', '--apply']),
                                 ('auto', ['--target', 'sd', '--port', 'SIM', '--apply',
                                           '--image', 'dummy.img', '--overwrite'])]:
                with self.subTest(board=key, action=action):
                    rc, data = main(action, '--board', key, *args)
                    self.assertEqual((rc, data['state']), (1, 'board_unavailable'))
                    self.assertNotIn('command', data)

    def test_direct_x5_entry_points_refuse_other_families(self):
        for key in ('s100', 's600'):
            args = cli.parser().parse_args(['auto', '--board', key, '--port', 'SIM',
                                            '--target', 'sd', '--apply'])
            self.assertEqual(cli.inventory(key)['state'], 'reserved')
            with self.assertRaises(ValueError):
                cli.plan(key, 'sd')
            with self.assertRaises(ValueError):
                automatic.workflow(args, lambda _: None)
            with self.assertRaises(ValueError):
                platform_io.win_request(args)
            with self.assertRaises(ValueError):
                console.enter_mode(Serial(), key, 'sd', 1)

    def test_unknown_key_never_defaults_to_x5(self):
        with self.assertRaises(SystemExit):
            main('list', '--board', 's60')


class Platforms(unittest.TestCase):
    def setUp(self):
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        for name in ('console.connect', 'automatic.Power', 'host.snapshot', 'host.ports'):
            self.stack.enter_context(patch(name, side_effect=AssertionError('live device access')))
        self.run = self.stack.enter_context(patch('platform_io.subprocess.run',
                                                 side_effect=AssertionError('unmocked subprocess')))

    def wsl(self, state='login_seen', rc=0):
        self.stack.enter_context(patch('platform_io.system', return_value='wsl'))
        self.stack.enter_context(patch.dict('os.environ', RDK_WINDOWS_PYTHON='/mnt/c/venv/python.exe'))
        self.stack.enter_context(patch.object(Path, 'is_absolute', return_value=True))
        self.stack.enter_context(patch.object(Path, 'is_file', return_value=True))
        self.stack.enter_context(patch('platform_io.win_path', side_effect=lambda p: 'C:\\test dir\\' + Path(p).name))
        self.run.side_effect = None
        self.run.return_value.returncode = rc
        self.run.return_value.stdout = json.dumps({'state': state, 'ports': {'COM7': 'USB'}})

    def test_wsl_preview_is_local(self):
        self.wsl()
        self.assertEqual(main('auto', '--target', 'sd', '--port', 'COM7')[1]['state'], 'preview')
        self.run.assert_not_called()

    def test_wsl_map_no_image(self):
        self.wsl()
        rc, data = main('auto', '--port', 'COM7', '--target', 'sd', '--apply')
        self.assertEqual((rc, data['platform'], data['hardware_host']), (0, 'wsl', 'windows'))
        cmd = self.run.call_args.args[0]
        self.assertEqual(cmd.count('--apply'), 1)
        self.assertNotIn('--image', cmd)
        self.assertNotIn('--overwrite', cmd)

    def test_wsl_keeps_image_and_checksum_as_arguments(self):
        self.wsl()
        rc, _ = main('auto', '--port', 'COM7', '--target', 'sd', '--apply', '--overwrite',
                     '--image', 'rdk-x5-测试 A.img', '--checksum', '校验文件.sha256')
        self.assertEqual(rc, 0)
        cmd = self.run.call_args.args[0]
        self.assertIn('C:\\test dir\\rdk-x5-测试 A.img', cmd)
        self.assertIn('C:\\test dir\\校验文件.sha256', cmd)
        self.assertEqual(cmd.count('--overwrite'), 1)
        self.assertFalse(self.run.call_args.kwargs.get('shell'))

    def test_wsl_port_ownership(self):
        self.wsl('inventory')
        with patch('host.ports', return_value={'/dev/ttyUSB0': 'UART'}):
            rc, data = main('list')
        self.assertEqual((rc, sorted(data['ports'])), (0, ['/dev/ttyUSB0', 'COM7']))
        self.assertEqual(main('auto', '--port', '/dev/ttyUSB0', '--target', 'sd', '--apply')[0], 1)
        self.run.assert_called_once()

    def test_failure_is_not_retried(self):
        self.wsl()
        self.run.return_value.stdout = ''
        self.assertEqual(main('auto', '--port', 'COM7', '--target', 'sd', '--apply')[0], 1)
        self.run.assert_called_once()

    def test_wsl_preserves_quiet(self):
        self.wsl('quiet', 3)
        self.assertEqual(main('probe', '--port', 'COM7')[0], 3)

    def test_macos_and_linux_keep_dry_run_and_reject_power(self):
        for kind, port in [('macos', '/dev/cu.usbserial-test'), ('linux', '/dev/ttyUSB0')]:
            with patch('platform_io.system', return_value=kind), patch('host.ports', return_value={port:'USB'}):
                with patch.object(Path, 'read_text', side_effect=FileNotFoundError):
                    _, inv = main('list')
                self.assertIn(port, inv['ports'])
                self.assertNotIn('auto-map', inv['capabilities'])
                for board, target in [('x5', 'sd'), ('x5-module', 'emmc'), ('x5', 'nand')]:
                    args = ['auto', '--target', target, '--port', port, '--board', board]
                    self.assertEqual(main(*args)[1]['state'], 'preview')
                    self.assertEqual(main(*args, '--apply')[0], 1)
                self.assertEqual(main('watch', '--target', 'sd')[0], 1)
        self.run.assert_not_called()


if __name__ == '__main__':
    unittest.main(verbosity=2)
