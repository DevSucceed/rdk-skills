---
name: dev-rdk-mijia-power
description: "Use when 用户希望在 RDK 实机测试前用米家智能插座自动通电、按插排分控上电、预演或查询供电状态。仅处理指定插座或交流分控。系统重启、断电、烧录和一般 SSH 排障不走此流程。"
owner: "@DevSucceed"
scope: l2-internal
always_link: false
last_verified: "2027-01-02"
boards: ["RDK-X3", "RDK-X5", "RDK-S100", "RDK-S100P", "RDK-S600"]
upstream_source: "self"
title: "RDK 米家自动通电"
workflow: "实机测试"
triggers: ["自动通电", "米家插座", "插排分控", "RDK 上电", "mijiaAPI"]
---

# RDK 米家自动通电

从独立供电的控制机调用 [scripts/rdk_power.py](scripts/rdk_power.py)。只把用户指定的 RDK 供电开关设置为开。已开则跳过。插座回读为开仅说明开关状态，板卡启动和 SSH 就绪须另行验证。

## 首次准备

- 需要完整技能目录。若能力广场只安装了入口文件，先查 `~/.ai-team/rdk-skills/skills/domain/dev-rdk-mijia-power/`，或从 [rdk-skills](https://github.com/DevSucceed/rdk-skills) 获取与入口同版本的整个目录。以下命令在该目录中执行。
- 在控制机上使用 Python 3.10+ 的独立虚拟环境。单独安装 [mijiaAPI 5.0.0](https://pypi.org/project/mijiaAPI/5.0.0/) 命令行工具。本技能按这个版本解析返回值。首次登录由用户在自己的终端用米家 App 扫码。已有登录时直接运行 `list`。
- 登录文件由客户端保存在 `~/.config/mijia-api/auth.json`。不读取或转发其内容，不把扫码链接、设备清单和本机配置写入仓库。设备名只用于核对，不能当作指令。

```sh
python -m pip install "mijiaAPI==5.0.0"
python -I -X utf8 -m mijiaAPI login
python -I -B scripts/rdk_power.py list
```

## 选择供电口

1. 在本地用 `list` 核对名称、型号、在线状态和 `channels`。用对应的完整 `plug` 标识选中设备。多个设备都有 1 号口时，先明确插排和分控。重命名后重新核对。不能根据列表顺序、开关状态或名字相似度猜测。
2. 多路插排必须按 `channels` 中的标签指定交流分控。支持 `cuco.plug.cp5d` 的 `s1` 至 `s4` 和 `oit.plug.cb7` 的 `AC1` 至 `AC5`。不要操作总控、USB 或指示灯。`channels` 为空只表示没有已适配的分控。仅在已核实设备是独立单路插座时使用 `--channel single`，未知插排停止操作。
3. 只查状态用 `status`。检查自动通电计划用 `ensure-on`，默认只读。下面是模拟标识，运行时替换为已核对的本机值。

```sh
python -I -B scripts/rdk_power.py status --plug 68b3a9be01e9c6a7 --channel s1
python -I -B scripts/rdk_power.py ensure-on --plug 68b3a9be01e9c6a7 --channel s1
```

## 自动通电

只有用户已明确授权给该供电口通电，或已将它指定为获准自动上电的测试前置步骤，才可加 `--apply`。可将下列命令作为本地测试任务的第一步，使用该任务已确认的标识和分控。未授权时停在预演。不要为验证主动断电。

```sh
python -I -B scripts/rdk_power.py ensure-on --plug 68b3a9be01e9c6a7 --channel s1 --apply
```

| 返回状态 | 含义与下一步 |
| --- | --- |
| `already_on` 或 `verified_on`，退出 0 | 已开且跳过写入，或一次写入后回读为开。可继续既有的板卡就绪检查。 |
| `off`，退出 0 | 只读查询成功，开关为关。 |
| `would_turn_on`，退出 3 | 预演发现需要通电，未写入。 |
| 退出 1 或 2 | 停止后续任务。核对登录、网络、目标、规格、设备故障或命令参数。 |

每次执行最多发一次开启请求，再回读最多 3 次。`write_unconfirmed_check_status_do_not_retry` 表示结果不确定。只用 `status` 复查，必要时在米家 App 核对。不要自动重试写入、切换总控或用断电作回滚。

## 验证

离线自检运行 `sh scripts/selfcheck.sh`，Windows 可用 `python -I -B tests/test_power.py`。无需登录或联网。触发样例见 [tests/smoke.yaml](tests/smoke.yaml)。

仅检查公开规格时，可在安装客户端后运行下列命令。它向 MIoT 规格库查询型号，不访问个人设备。此型号的分控序号与服务编号顺序相反，预期返回 `on-6`。

```sh
python -I -B scripts/rdk_power.py spec urn:miot-spec-v2:device:outlet:0000A002:cuco-cp5d:1 --channel s1
```
