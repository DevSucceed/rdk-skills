"""RDK X5 mapping tests and explicitly authorized SD imaging."""
import argparse
import json
import lzma
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import host
import console
import automatic
import platform_io

LABELS = {'sd': 'Micro SD', 'emmc': 'eMMC', 'nand': 'NAND / miniboot'}


def seconds(value):
    n = int(value)
    if not 1 <= n <= 300:
        raise argparse.ArgumentTypeError('时长须为 1 到 300 秒。')
    return n


def parser():
    p = argparse.ArgumentParser(description='RDK X5 烧录检查工具。默认只读，不写镜像。', allow_abbrev=False)
    p.add_argument('--json', action='store_true')
    sub = p.add_subparsers(dest='action', required=True)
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
        q.add_argument('--board', choices=console.RATES, default='x5')
        if name in ('probe', 'boot', 'auto'):
            q.add_argument('--port', required=True)
        if name in ('plan', 'watch', 'auto'):
            q.add_argument('--target', required=True, choices=console.COMMANDS)
        if wait:
            q.add_argument('--seconds', type=seconds, default=wait)
        if name == 'auto':
            q.add_argument('--apply', action='store_true', help='允许本次断电重启和切换模式')
            q.add_argument('--channel', default='C2', help='已绑定的米家独立口，默认 C2')
            q.add_argument('--boot-seconds', type=seconds, default=150)
            q.add_argument('--image', help='官方 X5 系统 .img 或 .img.xz')
            q.add_argument('--checksum', help='校验文件，默认自动查找')
            q.add_argument('--overwrite', action='store_true', help='允许覆盖 SD 卡，与 --image 一起使用')
        if name == 'image':
            q.add_argument('file')
            q.add_argument('--checksum')
    return p


def plan(board, target):
    if board == 'x5' and target == 'emmc':
        raise ValueError('标准 X5 使用 SD 卡。请仅在确认是 X5 Module 时选 eMMC。')
    return {'board': board, 'target': target, 'medium': LABELS[target],
            'baud': console.RATES[board], 'command': console.COMMANDS[target],
            'expect': 'Fastboot 设备' if target == 'nand' else '新增 USB 磁盘'}


def inventory(board):
    power = Path(__file__).resolve().parents[2] / 'dev-rdk-mijia-power/scripts/rdk_power.py'
    channel = None
    config = Path.home() / '.config/rdk-mijia-power/target.json'
    try:
        value = json.loads(config.read_text(encoding='utf8'))['channel']
        if isinstance(value, str) and value.isprintable() and len(value) <= 16:
            channel = value
    except (OSError, ValueError, KeyError, TypeError):
        pass
    disks = None
    if platform_io.system() == 'windows':
        try:
            disks = list(host.usb_disks().values())
        except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
            pass
    return {'state': 'inventory', 'board': board, 'baud': console.RATES[board],
            'ports': host.ports(), 'power_skill': power.is_file(), 'bound_channel': channel, 'usb_disks': disks,
            'modes': [plan(board, t) for t in LABELS if board != 'x5' or t != 'emmc']}


def progress(msg):
    print(msg, file=sys.stderr, flush=True)


def execute(a):
    if a.action == 'list':
        return inventory(a.board)
    if a.action == 'image':
        return host.image_check(a.file, a.checksum)
    if a.action in ('probe', 'boot'):
        with console.connect(a.port, a.board) as s:
            return console.listen(s, a.seconds, a.action == 'boot')
    choice = plan(a.board, a.target)
    if a.action == 'plan':
        return {'state': 'preview', **choice, 'note': '未打开串口或执行指令。'}
    if a.action == 'auto':
        return automatic.workflow(a, progress)
    before = host.snapshot(a.target)
    progress('已记录主机基线，仅等待唯一新增设备。')
    return host.wait_for_device(a.target, before, a.seconds)


def display(r):
    if r['state'] == 'inventory':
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
        routed = platform_io.route(args)
        result = platform_io.describe(args, execute(args) if routed is None else routed)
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
    if result['state'] in ('error', 'boot_error', 'interrupted'):
        return 1
    return 3 if result['state'] in ('boot_unconfirmed', 'no_reference', 'quiet') else 0


if __name__ == '__main__':
    raise SystemExit(main())
