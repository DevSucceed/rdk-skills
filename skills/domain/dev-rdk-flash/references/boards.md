# 板型接入说明

`boards` 和 `--json boards` 读取 [板型表](../scripts/board_profiles.py)，不访问硬件。每个板型都保留稳定的命令行标识。S100 和 S600 目前没有驱动、波特率和目标介质。查询 `list --board s100` 或 `list --board s600` 返回 `reserved`。其他操作返回 `board_unavailable` 和非零退出码，在平台转发前结束。

## 后续实现

1. 分板型、硬件版本及固件版本核实串口参数、电源通道、启动打断时机、提示符、介质与固件格式。记录板端和主机的身份核对方法，不从 X5 推导。
2. 按板型协议实现独立驱动模块，提供 `plan(board, target)`、`inventory(board)` 和 `execute(args, progress)`。可参考 [X5 驱动入口](../scripts/x5_driver.py) 的返回字段。只有该板型确实使用相同协议时才复用具体逻辑。板型和主机平台应分别判断。
3. 将驱动加入 [命令分发](../scripts/rdk_flash.py) 的 `DRIVERS`，为对应 `Board` 指定驱动和明确的能力。按实测补充 `Mode`。新介质默认关闭写入。按需更新 [平台适配](../scripts/platform_io.py) 的参数转发、支持范围和校验，保留现有调用和退出码。
4. 每种板型先做离线回放和错板拒绝测试，再做只读识别、受控重启及保留数据的介质验证。写入和回读须使用另行授权的测试介质。未验证的平台和目标保持关闭，确认后再更新技能元数据、文档及测试。

## 回归检查

- 保留 X5 与 X5 Module 原命令，未知板型一律停止。
- 未接入的板型在 Windows、WSL、Linux 与 macOS 都不能触发串口、米家电源或磁盘访问。
- 预演不带硬件副作用。只允许重启时禁止写入。写入失败要保留结果，不自动重试。
- 用 `sh scripts/selfcheck.sh` 跑离线用例，Linux 另可用 `python3 -I -B tests/serial_loop.py` 回放原有 X5 串口流程。
