# 用两块模拟 Wi-Fi 网卡验证 Nova 的 AWDL 传图

2026-12-31 使用 ARM64 QEMU 测试同一次开机内重复分享。先发卡 1 的 6000×4000 合成 JPEG（17,456,485 字节），关闭相机侧程序和模拟无线后重新打开，再发卡 2 的 480×320 同名 JPEG（14,320 字节）。接收端持续运行，分别逐字节比对。相机直发实绩仍为 0。

## 模拟范围

- 采用[松下公开源码](https://ospo.panasonic.com/oss/dsc/DC-S5M2X.html)构建 Linux 4.19.124，MC8223X 源码归档 SHA-256 为 `2468af4cfb8fa6e22cca5d2660ea270e14e1cceaa1c63359756aab396b791d67`。[内核配置](../kernel-virt.sh)面向 QEMU virt，使用 GICv3、一个 Cortex-A53 虚拟 CPU、160 MiB RAM。发送端临时目录限 1536 KiB，接收目录另设 32 MiB tmpfs，均在同一虚拟机内。未使用松下原厂根文件系统、RTOS 或量产内核配置。
- QEMU 无外接网卡或 USB 直通。运行时确认内核未编入 veth。两个网络命名空间各持有一块 [mac80211_hwsim](https://wireless.docs.kernel.org/en/latest/en/users/drivers/mac80211_hwsim.html) 模拟无线网卡。两端运行固定版本的 Owly 无线后端，采用单信道 6 和独占模式。各自的 awdl0 是由 Owly 建立的 TAP。仅允许在模拟驱动和指定客体内核运行测试适配器。
- [模拟端点](sim_peer.rs)参考 [Owly hwsim 测试](https://github.com/t4t5/owly/blob/b611c3024924cf9fa20a048dfeaaafd3ce1e39c2/crates/owly-radio/tests/hwsim.rs)，使用相同版本的 owly-radio 和 owly-awdl，保留 [MIT 许可](../OWLY-LICENSE)。两端直接调用后端，省去 owlyd 和系统 D-Bus。接收端是 Linux Owly。测试不覆盖 iOS 的发现策略、系统弹窗和照片入库。
- [伪串口](testdata/uart.go)模拟已初始化的蓝牙控制器，逐项核对 IBS 唤醒、H4 命令顺序和广播载荷，回送完成事件，并检查结束时关闭广播、termios 还原、锁释放。首次会话由脚本在第二轮重试后才启动接收应用。此时底层模拟 AWDL 已经连通，测试无法证明广播能唤醒实体手机。
- 真实 QCA9377-3 的 SDIO、芯片固件、原厂驱动、硬件应答、跨信道时序、干扰及吞吐仍待验证。模拟数据不可填入 [radio-gate](../../../radio-gate/README.md) 的实机判定。

## 每轮断言

1. 两端分别发现 AWDL 对端，双向 IPv6 ping 均成功。
2. 首次搜索使用 30 秒窗口，验证两次至少 8 秒的广播和两次至少 2.5 秒的停播。第三次启播后才启动 Owly 接收应用。Nova 须发现接收端并进入选择页。默认取消、确认前切换到另一张卡均在接收请求前停止。双卡具有同名不同内容的 JPEG。
3. 接收端明确拒收一次、保持静默一次。验证对应的错误和 3 秒无进展超时，接收目录保持空。
4. 再次选卡 1 并确认，接收端明确接受。接收目录中仅有一张，与卡 1 原图执行 cmp 比对。
5. 参考 [Nikon ZR 首次成功后无法重开分享窗口的记录](https://github.com/kaconAh/zr-airdrop/blob/59548f2c22db7ca12cb0c7918e92a7ac5ad0c055/README.md)，关闭相机侧模拟无线，验证 awdl0 移除和 managed 模式恢复。清除旧的对端记录，重启相机侧无线进程并重新发现、ping 对端。接收端将首张改名保留。重新启动 Nova，发送卡 2 同名照片，两张均须匹配各自原图。两次发送的图层事件回放均须到达进度 100% 和完成。六次会话共四次接收请求，每次会话均须清理临时链接和恢复模拟串口。
6. 关闭接收侧无线，确认发送侧 awdl0 仍在、对端 ping 已失败。两端均须移除 awdl0 并还原 managed 模式。

## 延迟发现与重开测试记录

测试显式使用 `-seconds 30`。UART 模式第一次重新广播最早在约 10.5 秒，第二次在约 21 秒。命令行默认搜索 10 秒，无法保证覆盖第一次重试。脚本要求 `BLE_REPULSE_PASS` 和 `HWSIM_LATE_DISCOVERY_PASS` 同时出现。

三台独立冷启动的虚拟机均通过。每轮相机侧两次报告 `RADIO_DOWN_PASS camera`，两张照片均与各自原图逐字节相同，模拟串口恢复 6/6。相机侧无线的关闭和启动由测试脚本负责，未覆盖真机回放窗口或原厂服务的恢复。

## 初版单张测试记录

| 冷启动 | 相机侧模拟监听接口收包 | 接收侧模拟监听接口收包 | 原图比对 | 伪串口恢复 |
|---|---:|---:|---|---|
| 1 | 2,077 | 13,280 | 通过 | 5/5 |
| 2 | 2,275 | 13,276 | 通过 | 5/5 |
| 3 | 2,383 | 13,494 | 通过 | 5/5 |

收包数取自客体接口统计，包括控制流量和重传，不等于硬件 ACK 数量。重开测试会重建相机侧监听接口，其计数从零开始。

## 复测

已备好依赖和产物时，从仓库根目录执行 `bash sender/integration/hwsim/run.sh`。成功须退出码为 0 且输出 `NOVA_HWSIM_PASS`。脚本不连接相机，不在宿主机创建网络设备，不安装系统包。不要在宿主机直接运行 init。

从源码准备时，按 [sender 构建说明](../../README.md)准备补丁版 ARM64 Owly、Go、Zig、Lumix-Core、Rust aarch64-unknown-linux-musl 目标和本机 C 工具链。另需内核交叉工具链 aarch64-linux-gnu-、make、bison、flex、bc、OpenSSL 开发文件、curl、dpkg-deb、cpio、ffmpeg 和 QEMU。以下变量使用绝对路径。

```bash
export KERNEL_SRC=/path/to/linux-4.19.124
export ARM_ROOT=/path/to/arm-root   # 内有 bin/busybox，ARM64 静态链接
export QEMU_ARM=/path/to/qemu-system-aarch64
export OWLY_SRC=/path/to/owly
export LUMIX_CORE=/path/to/lumix-core
cd sender
make build check-build
bash overlay/build.sh
bash integration/build-arm.sh
bash integration/kernel-virt.sh
bash integration/hwsim/prepare.sh
bash integration/hwsim/build.sh
bash integration/hwsim/run.sh
```

prepare.sh 按 [Debian Bookworm arm64 校验表](debian-arm64.sha256)下载并解包 iproute2、iw 及运行库到项目缓存。校验表取自经 Debian InRelease 签名验证的 Packages.xz。缓存完整时可设 OFFLINE=1，或用 DEB_DIR 指向含对应文件名的目录。内核及模拟端点输出分别位于项目 .tmp/arm-virt-419124 和 .tmp/hwsim。内核是 QEMU 实验产物，不能用于机身更新。
