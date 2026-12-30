# Nova Send 0.2 · Linux JPEG 批量发送端

当前采用 Go 应用与外部 Owly CLI 分离的方案。目标是让两者最终运行在同一台相机上。此版本为 Linux 命令行程序，无机内菜单、相机部署包或网络中转。能构建 ARM64 程序不代表相机支持运行它。

接口对照 [Owly CLI 文档](https://github.com/t4t5/owly/blob/b611c3024924cf9fa20a048dfeaaafd3ce1e39c2/docs/cli-json.md)。程序通过 PATH 查找独立安装的 owly，无线后端单独构建。需要已支持的 Linux 无线环境。默认使用已经就绪的 Owly 会话，仅在明确指定 -radio 时由程序申请并保持会话，退出时释放。此操作可能中断普通 Wi-Fi，勿在依赖无线连接的远程主机上启用。

## 本地复测

在 sender 目录用 Go 1.22+ 执行 make test 和 make build。测试使用合成 JPEG 与模拟 Owly，不开无线、不传照片。输出文件在 ../dist 下。

在已配好 Owly 的兼容 Linux 测试设备，可执行 ../dist/nova-send-amd64 /path/to/photo.JPG。程序先检查 JPEG 格式，列出设备名称和 ID。选序号后需输入 YES 确认。发送的是包含原有元数据的文件。选择前请核对目标，发现的名称不能证明身份。未确认则不发送。

## 当前验证边界

- 接收端重名时按 ID 区分。重复选择同一路径只发一次，不同路径的同名照片会阻止整批发送。发送前复查文件标识、尺寸与修改时间。无自动重试。
- 浏览默认 10 秒，发送默认 90 秒。选项 -seconds 与 -timeout 可调整。后端无发送阶段 JSON，退出码不代表 iPhone 入库，已识别 Owly 0.5.0 的明确拒收提示。
- 测试覆盖参数、同名选择、空列表、坏数据、确认、取消、文件变化、超时、模拟无线会话退出。构建产物不含用户照片。
- 下一道验收门槛为在有明确支持的主机上用原版 Owly 与 iPhone 实际收发。此结果仅能验证发送端。最终仍须单独证明 S5M2X 支持机内应用和无线后端，并在无 USB、无 NAS 的条件下完成实机测试。

## 2026-12-30 隔离集成测试

在 sender 目录执行。ARM64 构建需要 Rust 的 aarch64-unknown-linux-musl 标准库、Zig、llvm-ar、patch。将 OWLY_SRC 指向含上述固定提交的 Owly Git 仓库。脚本解包到临时目录，通过 rustix 保留原子重命名时禁止覆盖的语义，解决 musl 编译问题。改动仅用于 Owly，未修改相机固件。

```sh
bash integration/build-arm.sh
make test build
ARM_OWLY="$PWD/../dist/arm64/owly" bash integration/vm.sh
unshare -rn bash integration/decline.sh
```

- 虚拟机需要 ffmpeg、cpio、QEMU_ARM 指向 qemu-system-aarch64，ARM_ROOT 下放置 ARM64 静态 bin/busybox、单个 boot/vmlinuz-* 和匹配的 lib/modules/*/kernel/drivers/net/veth.ko。本次使用 Debian Linux 6.1。无外部网卡，awdl0 是虚拟以太网接口。Nova 与 Owly 在同一虚拟机运行。三次选片包含一个重复路径，两张合成 JPEG（6000×4000、800×600）逐字节比对通过，输出 ARM64_NOVA_PASS。
- 拒收测试使用 amd64 原版 owly 0.5.0（加入 PATH）、ffmpeg、iproute2 和独立网络命名空间。接收端拒绝后目录为空，发送端报告拒收，输出 NOVA_DECLINE_PASS。
- 两项测试均未启动 owlyd，未验证蓝牙、AWDL 无线链路、苹果设备互通或相机运行环境。
