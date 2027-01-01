"""Board registry. An absent driver means status queries only, with no fallback."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Mode:
    target: str
    medium: str
    command: str
    expect: str
    mmc_index: int | None = None
    writable: bool = False


@dataclass(frozen=True)
class Board:
    name: str
    driver: str | None = None
    baud: int | None = None
    model_pattern: str | None = None
    modes: tuple[Mode, ...] = ()

    def mode(self, target):
        for mode in self.modes:
            if mode.target == target and self.driver:
                return mode
        raise ValueError(f'{self.name} 未开放 {target}，请先运行 boards 查看板型能力。')


SD = Mode('sd', 'Micro SD', 'ums 0 mmc 1', '新增 USB 磁盘', mmc_index=1, writable=True)
EMMC = Mode('emmc', 'eMMC', 'ums 0 mmc 0', '新增 USB 磁盘', mmc_index=0)
NAND = Mode('nand', 'NAND / miniboot', 'fastboot 0', 'Fastboot 设备')

BOARDS = {
    'x5': Board('RDK X5', 'x5', 115200, r'(?:Horizon|RDK|D-Robotics) X5', (SD, NAND)),
    'x5-module': Board('RDK X5 Module', 'x5', 921600,
                       r'(?:Horizon|RDK|D-Robotics) X5[ _-]+Module', (SD, EMMC, NAND)),
    's100': Board('RDK S100'),
    's600': Board('RDK S600'),
}
TARGETS = tuple(dict.fromkeys(m.target for b in BOARDS.values() for m in b.modes))


def normalize(value):
    return value.lower().removeprefix('rdk-')


def x5_profile(key):
    board = BOARDS.get(key)
    if not board or board.driver != 'x5' or not board.baud or not board.model_pattern:
        raise ValueError('不允许将该板型交给 X5 烧录流程。')
    return board


def summary(key):
    board = BOARDS[key]
    return {'board': key, 'name': board.name, 'status': 'available' if board.driver else 'reserved',
            'baud': board.baud, 'targets': [mode.target for mode in board.modes],
            'write_targets': [mode.target for mode in board.modes if mode.writable]}
