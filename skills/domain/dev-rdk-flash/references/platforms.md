# 平台接口和验收

## WSL Ubuntu

将两套 Skill 放在同一 Windows 本地磁盘的同级目录。Windows 侧沿用现有米家登录和默认绑定，先确认调试口能在 Windows 看到。WSL 侧需 Python 3.10+、pyserial 3.5、可运行 Windows 程序且有 `wslpath`。用 WSL 格式的绝对路径指向 Windows 虚拟环境，替换示例路径。

```sh
export RDK_WINDOWS_PYTHON="/mnt/c/rdk/flash-env/Scripts/python.exe"
export RDK_POWER_PYTHON="/mnt/c/rdk/power-env/Scripts/python.exe"
sh scripts/rdk-flash-wsl --json list
sh scripts/rdk-flash-wsl auto --port COM5 --target sd
```

如果 Windows 两种依赖装在同一环境，省略 `RDK_POWER_PYTHON`。入口使用 WSL 的路径转换。不要复制登录文件。不要将同一串口或同一 USB 映射盘同时交给两个系统。

- `list` 返回 `platform`、`hardware_host` 与 `capabilities`。在 WSL 联动时前两项应为 `wsl` 和 `windows`。接口可用不代表已获授权或具备写盘权限。未配置 Windows Python 时仍可做本地检查。
- 使用 Windows 实际枚举的 COM 号。以 `/dev/` 开头的原生 Linux 端口可以被动监听。WSL 只有 COM 口支持与 Windows 磁盘联动。WSL 中的虚拟系统盘不会被选作 SD 卡。
- 只验证映射时，核实已授权重启后给上述 `auto` 命令追加 `--apply`。不要传镜像或覆盖参数。结果应同时包含 `power_cycle=verified`、`mapped_bytes`、`safe_eject=true`、`written=0` 和 `state=login_seen`。
- 仅在明确授权覆盖时使用 [写入流程](flash.md)。WSL 下的镜像参数和校验文件必须位于 Windows 本地盘，自动转换为 Windows 路径。系统互操作出错时停止，禁止把失败当作未执行再试一次。

## 接口与验证范围

| 环境 | 只读与预演 | 自动化验证记录 |
| --- | --- | --- |
| Windows | 原有 CLI | X5 实测重启、SD 映射、安全退出、登录提示。真实卡未覆盖 |
| WSL Ubuntu 24.04 | 原生镜像检查与预演，COM 端口由 Windows 执行 | 已实测从 Ubuntu 发起保留数据的完整 Windows 联动流程 |
| WSL Ubuntu 22.04 | 枚举、监听、预演、模拟串口 | 未重复执行硬件重启 |
| 原生 Linux、macOS | 保留公共参数，预演不触碰硬件 | 禁止未验证平台执行自动化通断、映射和写入 |

## 后续 Mac 验证

`scripts/platform_io.py` 按平台决定执行端。继续沿用原有子命令、超时、JSON 状态和退出码。macOS 使用实际枚举出的串口名称，不能复用 COM 号。先从无设备测试开始。

```sh
sh scripts/selfcheck.sh
python3 -I -B tests/serial_loop.py
python3 -I -B scripts/rdk_flash.py --json list
python3 -I -B scripts/rdk_flash.py auto --port /dev/cu.usbserial-example --target sd
```

第二项需要 pyserial，用系统伪终端回放启动和映射流程，无需板卡。第四项为预演。后续在真机上依次验证端口权限、米家独立口、USB 新增设备身份和容量、挂载与安全移除，先完成保留数据的重启验收，再单独评估写盘和回读。不把模拟通过当成 Mac 实机通过。
