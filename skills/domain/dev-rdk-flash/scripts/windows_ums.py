"""Windows X5 USB identity, volume locks and aligned raw I/O. No user-supplied drive numbers."""
from contextlib import contextmanager, ExitStack
import ctypes as c
from ctypes import wintypes as w
import json
import mmap
import os
from pathlib import Path
import re
import time

import host


def require(ok, message):
    if not ok:
        raise RuntimeError(message)


def confirm(before, key, entry, reported):
    require(entry.get('ums') is True and entry.get('eligible') is True and entry['bytes'] == reported,
            'USB 名称、扇区大小、容量或磁盘状态与板端不匹配。')
    require(host.difference(before, host.usb_disks()) == (key, entry), 'USB 设备发生变化，停止。')


def identify(number):
    """Resolve disk -> UMS child -> X5 USB parent, never the hub."""
    shell = Path(os.environ['SystemRoot']) / 'System32/WindowsPowerShell/v1.0/powershell.exe'
    code = (
        "$ErrorActionPreference='Stop';[Console]::OutputEncoding=[Text.Encoding]::UTF8;"
        f"$n={int(number)};"
        "$dev=Get-CimInstance Win32_DiskDrive -Filter ('Index = '+$n);"
        "$part=@(Get-Partition -DiskNumber $n);"
        "$paths=@($part | ForEach-Object {$_.AccessPaths} | Where-Object {$_ -like '*Volume{*'});"
        "$bad=@($part | Where-Object {$_.IsSystem -or $_.IsBoot -or "
        "($_.DriveLetter -match '[A-Z]' -and !($_.AccessPaths -like '*Volume{*'))});"
        "ConvertTo-Json -InputObject @{node=$dev.PNPDeviceID;vols=$paths;blocked=$bad.Count} -Compress"
    )
    info = json.loads(host.run([str(shell), '-NoProfile', '-NonInteractive', '-Command', code]))
    node_id = info['node']
    require(isinstance(node_id, str) and node_id.upper().startswith('USBSTOR\\DISK&VEN_LINUX&PROD_UMS_DISK_0&'),
            '未确认 Linux UMS 磁盘。')
    cm = c.WinDLL('cfgmgr32')
    child, parent = w.DWORD(), w.DWORD()
    ident = c.create_unicode_buffer(512)
    require(cm.CM_Locate_DevNodeW(c.byref(child), c.c_wchar_p(node_id), 0) == 0
            and cm.CM_Get_Parent(c.byref(parent), child, 0) == 0
            and cm.CM_Get_Device_IDW(parent, ident, len(ident), 0) == 0
            and ident.value.upper().startswith('USB\\VID_3652&PID_0533\\'),
            'USB 父设备与已验证的 X5 UMS 标识不匹配。')
    return parent.value, ident.value, info


def eject(before, key, disk, size, parent_id):
    parent, check, _ = identify(disk['disk'])
    require(check == parent_id, 'USB 身份变化，不能弹出。')
    confirm(before, key, disk, size)
    veto, buf = c.c_int(), c.create_unicode_buffer(512)
    code = c.WinDLL('cfgmgr32').CM_Request_Device_EjectW(parent, c.byref(veto), buf, len(buf), 0)
    require(code == 0, f'Windows 未完成安全弹出 ({code}/{veto.value})，保持 UMS，不断电。')
    for _ in range(4):
        time.sleep(1)
        if host.usb_disks() == before:
            return
    raise RuntimeError('仍检测到映射盘，保持 UMS，不断电。')


def check_admin():
    if os.name != 'nt' or not c.WinDLL('shell32').IsUserAnAdmin():
        raise RuntimeError('实际写卡需在管理员 Windows 终端运行。本次未重启。')


class Drive:
    """Keep disk and volume handles open across write, flush and full read-back."""
    def __init__(self, stack, kernel, handle):
        self.kernel, self.handle = kernel, handle
        self.block = 4 * 1024 * 1024
        self.memory = stack.enter_context(mmap.mmap(-1, self.block))
        self.pointer = c.c_void_p(c.addressof(c.c_char.from_buffer(self.memory)))

    def transfer(self, func, size):
        count = w.DWORD()
        if not func(self.handle, self.pointer, size, c.byref(count), None):
            raise c.WinError(c.get_last_error())
        require(count.value == size, '磁盘传输不完整，停止。')

    def write(self, data):
        require(0 < len(data) <= self.block and len(data) % 512 == 0, '未对齐的镜像块。')
        self.memory[:len(data)] = data
        self.transfer(self.kernel.WriteFile, len(data))
        return len(data)

    def flush(self):
        if not self.kernel.FlushFileBuffers(self.handle):
            raise c.WinError(c.get_last_error())

    def rewind(self):
        if not self.kernel.SetFilePointerEx(self.handle, c.c_longlong(0), None, 0):
            raise c.WinError(c.get_last_error())

    def read(self, count):
        require(0 < count <= self.block and count % 512 == 0, '未对齐的读取。')
        self.transfer(self.kernel.ReadFile, count)
        return self.memory[:count]


@contextmanager
def locked(before, key, entry, reported, parent_id):
    check_admin()
    number = entry['disk']
    _, check, info = identify(number)
    require(check == parent_id and not info['blocked'], '盘已变化或存在无法锁定的卷。')
    confirm(before, key, entry, reported)
    k = c.WinDLL('kernel32', use_last_error=True)
    k.CreateFileW.restype = w.HANDLE
    k.CreateFileW.argtypes = (w.LPCWSTR, w.DWORD, w.DWORD, c.c_void_p, w.DWORD, w.DWORD, w.HANDLE)

    with ExitStack() as stack:
        def open_device(name, flags):
            h = k.CreateFileW(name, 0xc0000000, 3, None, 3, flags, None)
            if h in (None, w.HANDLE(-1).value):
                raise c.WinError(c.get_last_error())
            handle = w.HANDLE(h)
            stack.callback(k.CloseHandle, handle)
            return handle

        def control(handle, code, output=None):
            n = w.DWORD()
            if not k.DeviceIoControl(handle, code, None, 0,
                                     c.byref(output) if output is not None else None,
                                     c.sizeof(output) if output is not None else 0,
                                     c.byref(n), None):
                raise c.WinError(c.get_last_error())

        def check_number(handle):
            result = (w.DWORD * 3)()
            control(handle, 0x2d1080, result)  # IOCTL_STORAGE_GET_DEVICE_NUMBER
            require(result[0] == 7 and result[1] == number, '设备句柄和映射盘编号不一致。')

        disk = open_device('\\\\.\\PhysicalDrive' + str(number), 0xa0000000)
        check_number(disk)
        length = c.c_longlong()
        control(disk, 0x7405c, length)  # IOCTL_DISK_GET_LENGTH_INFO
        require(length.value == reported, '句柄容量不一致。')
        volumes = []
        for path in sorted(set(info['vols'])):
            require(re.fullmatch(r'\\\\\?\\Volume\{[a-fA-F0-9-]{36}\}\\', path), '异常卷路径。')
            volume = open_device(path[:-1], 0)
            check_number(volume)
            control(volume, 0x90018)  # FSCTL_LOCK_VOLUME
            volumes.append(volume)
        confirm(before, key, entry, reported)
        for volume in volumes:
            control(volume, 0x90020)  # FSCTL_DISMOUNT_VOLUME
        yield Drive(stack, k, disk)
