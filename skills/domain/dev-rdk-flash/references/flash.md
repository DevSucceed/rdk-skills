# X5 自动写卡与恢复

Windows 直接使用下列命令。WSL 先按 [平台说明](platforms.md) 配置，再把命令前缀换成 `sh scripts/rdk-flash-wsl`。需要实际写入时，Windows 执行进程须具备管理员权限，WSL 内的 root 权限不能替代它。

## 准备镜像

查阅 [X5 官方手册](https://developer.d-robotics.cc/rdk_x_doc/RDK/quick-start-system-burn-burn-sd-card) 并从 [官方镜像目录](https://archive.d-robotics.cc/downloads/os_images/rdk_x5/) 取所选版本的 Desktop 或 Server 镜像和对应校验文件。保留文件名，镜像应以 `rdk-x5-` 开头。标准 X5 建议至少 16 GB Micro SD，实际容量必须容纳解压后的镜像。

`image` 自动寻找同名追加 `.sha256`、`.sha256sum`、`.md5sum` 或 `.md5` 的文件，也可以用 `--checksum` 指定。校验值与镜像必须对应同一压缩状态。MD5 仅用于传输差错检查，始终从官方可信来源取文件。自动写入在断电前核验源文件、固定临时副本、解压并检查扇区对齐和引导签名。系统临时目录需有足够空间保存压缩包副本和完整原始镜像。

## 三种运行方式

在技能目录中操作，替换示例端口和镜像名。断电会中断运行中的系统。排除重要写盘任务，确认控制机和米家网络独立供电，保持调试口和闪连口连接，关闭占用串口的程序，不要同时连接其他 USB 存储。

仅预演，不读取镜像或改变电源。

```sh
python -I -B -X utf8 scripts/rdk_flash.py auto --port COM5 --target sd
```

已允许重启，保留数据，只做完整映射验证。

```sh
python -I -B -X utf8 scripts/rdk_flash.py auto --port COM5 --target sd --apply
```

仅在用户已确认覆盖该卡和镜像、数据已备份后，在管理员 Windows 终端执行写卡。此命令将覆盖分区表和系统。不得用于单纯验证。

```sh
python -I -B -X utf8 scripts/rdk_flash.py auto --port COM5 --target sd --image rdk-x5-demo.img.xz --overwrite --apply
```

## 自动流程与停止条件

1. 读取米家本机绑定，核对指定独立口处于开启状态。记录 Windows USB 磁盘基线，先打开调试口，再并发执行米家断电 5 秒后恢复和串口监听。
2. 识别本次 U-Boot 型号与倒计时，发送空格，在 `Hobot>` 或 `=>` 下读取 `mmc list`、`mmc dev 1`、`mmc info`。确认 SD 类型后发送 `ums 0 mmc 1`。Module 选择 eMMC 时核对编号 0 和 MMC 类型。指令仅限 U-Boot。参见 [U-Boot UMS](https://docs.u-boot.org/en/latest/usage/cmd/ums.html)。
3. 比较板端 LUN 0、起始扇区、总扇区数和主机新增磁盘。要求连续两次枚举一致、逻辑扇区为 512 字节、容量相等，且为 Linux UMS disk 0、USB 父设备 VID 3652 / PID 0533。其他固件或标识不符时停止。Windows 如果提示格式化，请取消。
4. 验证模式不打开裸盘写句柄。写入模式使用系统接口识别盘号与卷、核对设备句柄、锁卷并卸载文件系统，分块写入，刷新后按原始镜像长度完整回读并比对 SHA-256。禁止在此期间拔线、弹出、断电或手动执行串口命令。
5. 通过 Windows 安全移除目标 USB 父设备，确认磁盘消失后才发 Ctrl+C 退出 UMS，再在 U-Boot 发送 `reset` 恢复启动。登录提示只证明串口到达登录阶段。确认新系统版本还需在获准的板端会话中查看 `rdkos_info`、`lsb_release -a` 和 `findmnt -no SOURCE /`，核对目标版本和根分区。
6. 若已映射后报错，先查主机磁盘和串口状态，保持供电。写入或回读失败可能已部分覆盖，禁止自动重试或重启。安全弹出失败需先解除主机占用，确认已安全移除才可退出 UMS。若只验证映射，退出后可正常启动。若写卡中断，先恢复可信镜像。不要把 `fastboot 0` 当作 NAND 烧录完成的证据。

串口监听、模式切换和启动有超时，电源故障、串口掉线或进程被强杀后无法保证自动恢复。Windows 写盘接口按 [卷锁定](https://learn.microsoft.com/en-us/windows/win32/api/winioctl/ni-winioctl-fsctl_lock_volume) 与 [设备安全移除](https://learn.microsoft.com/en-us/windows/win32/api/cfgmgr32/nf-cfgmgr32-cm_request_device_ejectw) 实现。
