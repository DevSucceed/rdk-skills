"""RDK board discovery and dispatch to verified device families."""
import argparse
import json
import lzma
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import board_profiles as profiles
import platform_io
import x5_driver

# Only explicitly registered families may handle hardware or reach the WSL bridge.
DRIVERS = {'x5': x5_driver}


def seconds(value):
    n = int(value)
    if not 1 <= n <= 300:
        raise argparse.ArgumentTypeError('时长须为 1 到 300 秒。')
    return n


def parser():
    p = argparse.ArgumentParser(description='RDK 烧录检查工具。默认只读，不写镜像。', allow_abbrev=False)
    p.add_argument('--json', action='store_true')
    sub = p.add_subparsers(dest='action', required=True)
    sub.add_parser('boards', help='查看已接入和预留的板型，不访问设备', allow_abbrev=False)
    for name, helptext, wait in [
        ('list', '显示端口、米家接口、USB 盘和控制方式', 0),
        ('probe', '只监听串口，不发送字符', 6),
        ('boot', '只监听启动，查登录提示和严重错误', 120),
        ('plan', '预览指定介质和 U-Boot 命令', 0),
        ('watch', '比较操作前后的 USB 盘或 Fastboot 设备', 60),
        ('auto', '米家重启、串口进模式、映射验收或自动写卡。默认预演', 90),
        ('image', '核对本地镜像与同名校验文件', 0),
    ]:
        q = sub.add_parser(name, help=helptext, allow_abbrev=False)
        q.add_argument('--board', type=profiles.normalize, choices=profiles.BOARDS, default='x5')
        if name in ('probe', 'boot', 'auto'):
            q.add_argument('--port', required=True)
        if name in ('plan', 'watch', 'auto'):
            q.add_argument('--target', required=True, choices=profiles.TARGETS)
        if wait:
            q.add_argument('--seconds', type=seconds, default=wait)
        if name == 'auto':
            q.add_argument('--apply', action='store_true', help='允许本次断电重启和切换模式')
            q.add_argument('--channel', default='C2', help='已绑定的米家独立口，默认 C2')
            q.add_argument('--boot-seconds', type=seconds, default=150)
            q.add_argument('--image', help='所选板型对应的官方镜像')
            q.add_argument('--checksum', help='校验文件，默认自动查找')
            q.add_argument('--overwrite', action='store_true', help='允许覆盖 SD 卡，与 --image 一起使用')
        if name == 'image':
            q.add_argument('file')
            q.add_argument('--checksum')
    return p


def progress(msg):
    print(msg, file=sys.stderr, flush=True)


def plan(board, target):
    """Retain the original Python entry point, scoped to the requested board."""
    profile = profiles.BOARDS[board]
    profile.mode(target)
    return DRIVERS[profile.driver].plan(board, target)


def inventory(board):
    profile = profiles.BOARDS[board]
    if profile.driver not in DRIVERS:
        return unavailable(board, 'reserved')
    return DRIVERS[profile.driver].inventory(board)


def unavailable(board, state):
    return {'state': state, **profiles.summary(board), 'capabilities': ['list'], 'modes': [],
            'note': f'{profiles.BOARDS[board].name} 已预留接口，烧录流程尚未接入。未访问硬件或电源。'}


def execute(a):
    if a.action == 'boards':
        return {'state': 'boards', 'boards': [profiles.summary(key) for key in profiles.BOARDS]}
    board = profiles.BOARDS[a.board]
    driver = DRIVERS.get(board.driver)
    if driver is None:
        return unavailable(a.board, 'reserved' if a.action == 'list' else 'board_unavailable')
    if a.action in ('plan', 'auto', 'watch'):
        board.mode(a.target)
    routed = platform_io.route(a)
    return driver.execute(a, progress) if routed is None else routed


def display_boards(rows):
    for row in rows:
        supported = '、'.join(row['targets']) if row['status'] == 'available' else '接口预留，尚未接入'
        print(f'{row["board"]:<12} {row["name"]:<16} {supported}')


def display(r):
    if r['state'] == 'boards':
        display_boards(r['boards'])
        return
    if r['state'] in ('reserved', 'board_unavailable'):
        print(r['note'])
        return
    if r['state'] == 'inventory':
        print('可运行 boards 查看全部板型及接入状态。')
        print('运行环境', r['platform'], '· 硬件执行端', r.get('hardware_host', '只读与预演'))
        print(f'板型 {r["board"]}  ·  调试串口 {r["baud"]} 8N1  ·  无流控')
        print('串口', ' / '.join(f'{k} {v}' for k, v in r['ports'].items()) or '未发现')
        print('米家供电 Skill', '已定位' if r['power_skill'] else '未定位', '· 本机绑定', r['bound_channel'] or '未配置')
        if r['bound_channel'] and r['bound_channel'] != 'C2':
            print('当前绑定不是 C2。请核对接线并通过 --channel 明确指定已绑定通道。')
        print('USB 盘', '无法读取' if r['usb_disks'] is None else (r['usb_disks'] or '无'))
        print('目标    介质                 U-Boot 命令      主机预期')
        for item in r['modes']:
            print(f'{item["target"]:7} {item["medium"]:20} {item["command"]:16} {item["expect"]}')
        print('只读操作    probe --port 串口名  /  image 镜像路径  /  boot --port 串口名')
        print('仅预演      plan --target sd     /  auto --port 串口名 --target sd')
        if 'auto-map' in r['capabilities']:
            print('保留数据    auto --port 串口名 --target sd --apply  （将重启并验证映射）')
            print('只看新增    watch --target sd')
        else:
            print('当前只支持串口监听、镜像检查与预演。未启用断电或写盘。')
        return
    if r['state'] == 'quiet':
        print('串口打开成功，静默。无法据此判断系统是否启动。')
    for k, v in r.items():
        print(k, v)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    p = parser()
    flags = [v.split('=', 1)[0] for v in argv if v.startswith('--')]
    if len(flags) != len(set(flags)):
        p.error('参数重复。请只指定一个板型、端口和目标。')
    args = p.parse_args(argv)
    try:
        result = platform_io.describe(args, execute(args))
    except KeyboardInterrupt:
        result = {'state': 'interrupted', 'note': '已停止。请人工检查板端模式，未自动重试。'}
    except ImportError:
        result = {'state': 'error', 'note': '请在当前 Python 安装 pyserial==3.5。'}
    except (OSError, ValueError, RuntimeError, EOFError, lzma.LZMAError, subprocess.TimeoutExpired) as e:
        result = {'state': 'error', 'note': str(e)}
    if args.action == 'auto' and args.apply and result['state'] in ('error', 'interrupted'):
        result.update(getattr(args, 'evidence', {}))
        result['recovery'] = '如已映射，保持供电并检查主机磁盘。写入中断时可能已部分覆盖，不要直接重启。'
    if args.json:
        print(json.dumps(result, ensure_ascii=False))
    else:
        display(result)
    if result['state'] in ('error', 'boot_error', 'interrupted', 'board_unavailable'):
        return 1
    return 3 if result['state'] in ('boot_unconfirmed', 'no_reference', 'quiet') else 0


if __name__ == '__main__':
    raise SystemExit(main())
