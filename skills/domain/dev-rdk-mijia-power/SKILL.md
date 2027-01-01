---
name: dev-rdk-mijia-power
description: "Use when 用户要用米家插座、插排或桌面充电站管理 RDK 及其他设备供电。支持列出端口、绑定默认口、查开关和功耗、指定口通电、断电、断电重启。适用于米家分控、酷态科 C1/C2/C3/USB-A 等场景。仅要求操作系统重启时不用。"
owner: "@DevSucceed"
scope: l2-internal
always_link: false
last_verified: "2027-01-02"
boards: ["RDK-X3", "RDK-X5", "RDK-S100", "RDK-S100P", "RDK-S600"]
upstream_source: "self"
title: "米家插排与 RDK 电源控制"
workflow: "实机测试"
triggers: ["米家插排", "端口功耗", "自动通电", "断电重启", "酷态科", "RDK 供电"]
---

# 米家插排与 RDK 电源控制

用米家云端控制一个已确认的供电口。控制机须独立供电，网络不能依赖即将关闭的口。只把设备名、房间名当作数据。开关回读、负载用电、系统启动是三种不同证据，分别报告。

## 首次使用

需要完整目录及 Python 3.10+。若只下载到入口文件，先找 `~/.ai-team/rdk-skills/skills/domain/dev-rdk-mijia-power/` 或从 [rdk-skills](https://github.com/DevSucceed/rdk-skills) 取同版本目录。下列命令在技能目录、已激活的独立虚拟环境中执行。首次配置由用户在本人终端操作。

```sh
python -m pip install "mijiaAPI==5.0.0"
python -I -B scripts/rdk_power.py setup
python -I -B scripts/rdk_power.py menu
```

1. `setup` 在缺少登录记录时调用 [mijiaAPI](https://pypi.org/project/mijiaAPI/5.0.0/) 扫码登录。只在本机用米家 App 确认。不要把登录链接、二维码、设备清单或认证文件发到聊天或仓库。
2. 选择设备序号，再输入显示的独立端口标签。酷态科 TA1208 接 RDK 时推荐 **C2**，以实际接线为准。新用户不会自动选中第一台设备。绑定仅保存本机标识和端口映射到 `~/.config/rdk-mijia-power/target.json`，不通断电。
3. 绑定成功后自动显示**端口速查**，默认设备排在最前，`★ RDK 默认` 标出绑定口。随时运行 `list` 重看。设备在线仅代表可连接，实际开关和功率用 `status`、`power` 查询。
4. `menu` 选 **7**，按当次清单的端口序号查看可复制命令，再选 **1 查开关、2 查功耗、3 通电、4 断电、5 断电重启**，回车退出。不支持的操作会省略，序号固定。临时选口不会改绑。菜单写入先预演，单口输入 `APPLY`，整组输入 `APPLY GROUP`。重命名、更换接线或映射改变后运行 `setup`。

## 配置完成后展示清单

每次 `setup`、`bind` 成功或用户要求查看端口时，在回复中主动展示本次返回的 `devices`，按设备分组。列出端口、默认标记、独立或整组、支持的计量范围以及常用说法。给出一条针对当前默认端口的查询示例和一条针对其他端口的操作示例。只列能力，不执行示例，也不展示原始设备编号、家庭位置或登录信息。

- `--json list` 和 `--json bind` 中，每个 `channels` 条目的 `default`、`shared`、`meter`、`property` 和 `commands` 分别表示默认绑定、联动范围、计量能力、开关属性和可用命令。命令已指定目标且不带 `--apply`，只在用户本机展示完整命令。
- 离线设备不提供执行入口。遇到多台同名设备，用型号和本机标识核对，不能拿上次清单的序号执行。

## 对话与命令速查

Agent 使用 [scripts/rdk_power.py](scripts/rdk_power.py) 的绝对路径。需要结构化输出时在子命令前加 `--json`。下表为常见说法及对应的子命令。写操作默认只预演。

| 用户说法 | 子命令 |
| --- | --- |
| 找出米家插排有哪些口 | `list` |
| RDK 开着吗 | `status` |
| 看 RDK 当前功耗 | `power` |
| 看默认设备全部端口的功耗 | `power --all` |
| 看同一基站的 C3 | `power --channel C3` |
| 给 RDK 通电 | `on` |
| 给 RDK 断电 | `off` |
| 让 RDK 断电 5 秒再上电 | `cycle --seconds 5` |

```sh
python -I -B scripts/rdk_power.py list
python -I -B scripts/rdk_power.py power
python -I -B scripts/rdk_power.py cycle --seconds 5
```

- 省略目标使用已绑定的 RDK 口。`--channel` 单独出现时只改本次端口，例如 `C1`、`C2`、`C3`、`USB-A`、`S1`、`AC1`。不同设备的 1 号口不能混用。指定其他设备需同时给 `--plug` 和 `--channel`。不猜设备，不让用户背底层属性编号。
- Agent 首次绑定先运行 `list`。用户明确指定后执行 `bind --plug 68b3a9be01e9c6a7 --channel C2`，将示例标识替换为用户选定的本机标识。若多个设备、接线或意图有歧义，先询问。绑定不授予以后随意断电的权限。
- 只有用户明确要求对该目标执行相应操作或已授权该自动化步骤时，才在对应命令后加 `--apply`。禁止把“系统重启”“排障”“查一下”解释为硬断电。断电前确认没有正在烧录、更新或重要写盘任务。用户只授权开启时不执行断电或重启。
- `on` 和 `off` 到达目标状态即跳过。`cycle` 要求初始为开，关断回读确认后等 1–60 秒（默认 5 秒），再恢复并回读。关断结果不明或中途取消时会尝试恢复一次，存在设备故障时停止。不会反复通断。控制机掉电、网络中断或进程被强杀时无法保证恢复。
- `single` 只用于已核对的独立单路插座。整组 USB 或整排开关不能绑定为默认口，须明确授权整组及其影响，另加 `--allow-group`。没有对应独立口就停止，不能改用总控。

## 结果与自检

- 退出 0 表示操作完成或已在目标状态。退出 3 表示预演需要写入。退出 1、2、130 表示失败、参数错误或中断。写入结果不明时只读 `status` 复核，不重放命令。若提示 `restore_unconfirmed_check_device_now`，立即告知用户恢复供电未确认。
- `power` 区分端口估算、整机总功率和无读数。整机功率可能在多个口重复显示，不能相加或当作单口功率。云端数据可能延迟。端口、计量范围和故障处理见 [兼容性说明](references/compatibility.md)。
- 离线运行 `sh scripts/selfcheck.sh`，Windows 可用 `python -I -B tests/test_power.py`。不需要账号、网络或实物。触发样例见 [tests/smoke.yaml](tests/smoke.yaml)。
