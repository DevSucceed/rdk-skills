---
name: dev-rdk-flash
description: "Use when 用户要用米家电源和串口自动烧录 RDK X5、验证 SD 卡映射、检查串口、核对镜像和启动结果，或在 U-Boot 进入 eMMC UMS、NAND Fastboot。S100、S600 仅查询接口状态，尚未接入烧录。仅电源通断、软件安装不用。"
owner: "@DevSucceed"
scope: l2-internal
always_link: false
last_verified: "2027-01-02"
boards: ["RDK-X5"]
upstream_source: "self"
title: "RDK X5 自动烧录与启动验证"
workflow: "系统烧录"
triggers: ["X5 烧录", "SD 卡", "UMS", "U-Boot", "Fastboot", "串口验证"]
---

# RDK X5 自动烧录与启动验证

在 Windows 或 WSL Ubuntu 上，通过米家独立供电口、调试串口和 USB 数据线自动操作。主机直接写入和回读，板上无需安装服务。默认预演。**允许重启不等于允许覆盖 SD 卡。** 只验证重启和映射时，省略所有镜像参数。禁止通过其他插座或整组开关兜底。

## 板型入口

运行 `python -I -B scripts/rdk_flash.py boards` 查看板型、介质和接入状态。需要机器可读结果时使用 `--json boards`。旧命令省略板型时默认 X5，执行前必须核对用户的实际板型。

| 板型 | 查询方式 | 当前范围 |
| --- | --- | --- |
| X5 | `list --board x5` | SD 卡映射、写入与回读，NAND 进入 Fastboot |
| X5 Module | `list --board x5-module` | 另有 eMMC 映射入口，Module 待实机验证 |
| S100 | `list --board s100` | 仅查询预留状态 |
| S600 | `list --board s600` | 仅查询预留状态 |

收到 S100 或 S600 请求时，只报告当前接入状态。不能删掉板型参数再试，也不能用 X5 的电源、波特率、介质编号或启动脚本代替。后续扩展见 [板型接入说明](references/boards.md)。

## 平台入口

- Windows 保留 `python -I -B -X utf8 scripts/rdk_flash.py`。
- WSL Ubuntu 配置后使用 `sh scripts/rdk-flash-wsl`，子命令与 Windows 相同。COM 串口、米家和 UMS 在 Windows 侧统一操作，镜像检查和预演可在 Ubuntu 本地执行。
- 原生 Linux 与 macOS 保留 `list`、`probe`、`boot`、`image`、`plan` 和 `auto` 预演。实机自动重启、映射和写入尚未开放。macOS 待真机测试。
- 首次配置 WSL、核对平台能力或准备 Mac 测试时读 [跨平台验证](references/platforms.md)。

## 配置一次

1. 将本技能与 [dev-rdk-mijia-power](https://github.com/DevSucceed/rdk-skills/tree/main/skills/domain/dev-rdk-mijia-power) 两个完整目录放在同一级。控制机、网络和调试串口须独立供电。SD 卡预先插好，调试口和闪连数据口都要接主机。不要带电拔卡。
2. 使用 Python 3.10+ 的独立环境，在本技能目录运行下列命令。米家已正确绑定时跳过 setup。若供电技能有独立环境，可用环境变量 `RDK_POWER_PYTHON` 指向其 Python。Agent 从其他目录运行时使用脚本绝对路径。

```sh
python -m pip install pyserial==3.5 mijiaAPI==5.0.0
python -I -B -X utf8 ../dev-rdk-mijia-power/scripts/rdk_power.py setup
python -I -B -X utf8 scripts/rdk_flash.py list
```

3. 配置后主动列出实际串口、板型、波特率、米家绑定口、USB 基线、支持范围及下一条预演命令。多个串口不轮发。标准 X5 使用 115200，X5 Module 加 `--board x5-module` 使用 921600，均为 8N1 无流控。米家默认 C2，其他已绑定独立口需传 `--channel`。示例 COM5 替换为本机端口。
4. [RDK Knowledge MCP](https://rdk.d-robotics.cc/rdk-knowledge-mcp.md) 只负责查资料。缺少时可运行 `codex mcp add rdk-knowledge --url https://rdk.d-robotics.cc/mcp`。重载后用 `get_status`、`search_docs(query="烧录系统镜像", board="x5", manual="rdk-x")` 和命中页的 `get_page` 核实手册。只传公开技术词。

## 快速使用

| 用户目标 | `scripts/rdk_flash.py` 后的参数 | 操作范围 |
| --- | --- | --- |
| 查可用接口 | `list` | 只读主机状态 |
| 只听串口 | `probe --port COM5` | 不发字符。静默无法证明系统故障 |
| 看自动化计划 | `auto --port COM5 --target sd` | 不打开串口、不通断 |
| 重启并验证映射，保留卡上数据 | `auto --port COM5 --target sd --apply` | 断电 5 秒、进 U-Boot、映射、确认容量、安全弹出、恢复启动 |
| 核对下载镜像 | `image rdk-x5-demo.img.xz` | 核对同名校验文件，缺值仅计算摘要 |
| 监听启动 | `boot --port COM5 --seconds 150` | 只观察串口登录提示或严重错误 |

- 仅获准中断目标板运行且确认没有重要写盘任务时，才允许 `auto --apply`。先核对供电接线、串口和目标介质。绝不因串口静默或失败自动反复断电。
- 实际写卡需明确本次镜像、目标 SD 卡、备份和整卡覆盖授权。先读 [写入与恢复](references/flash.md)。仅在上述条件满足时同时使用 `--image`、`--overwrite` 和 `--apply`。不会根据盘符猜目标。
- 只输出本机需要的字段。不要上传日志、设备原始编号、米家绑定文件。分别报告重启、映射、写入字节、回读、弹出、登录及版本证据。看到登录提示不能单独证明新版本生效。

## U-Boot 模式

| 介质 | 目标参数 | 板端指令 | 范围 |
| --- | --- | --- | --- |
| Micro SD | `--target sd` | `ums 0 mmc 1` | 标准 X5 实测映射。支持镜像写入和全量回读 |
| eMMC | `--board x5-module --target emmc` | `ums 0 mmc 0` | 仅 Module 映射验收，未做实机验证 |
| NAND | `--target nand` | `fastboot 0` | 仅进入 Fastboot 并枚举，保持该模式，不写固件 |

`plan --target sd` 只看命令。映射前脚本检查当次启动板型、MMC 编号、介质和容量。任何不符均停止。未识别的固件不能套用其他设备的编号。

子命令前加 `--json` 获取结构化输出。退出码 0 表示当前步骤完成，3 表示静默、缺校验值或启动未确认，1 表示错误或取消，2 表示参数错误。离线验证用 `sh scripts/selfcheck.sh` 或 `python -I -B tests/test_flash.py`，无需硬件。触发样例见 [tests/smoke.yaml](tests/smoke.yaml)。
