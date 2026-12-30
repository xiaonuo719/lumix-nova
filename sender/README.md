# Nova Send 0.4 · Linux JPEG 批量发送端

当前采用 Go 应用与外部 Owly CLI 分离的方案。目标是让两者最终运行在同一台相机上。此版本为 Linux 命令行程序，无机内菜单、相机部署包或网络中转。能构建 ARM64 程序不代表相机支持运行它。

接口对照 [Owly CLI 文档](https://github.com/t4t5/owly/blob/b611c3024924cf9fa20a048dfeaaafd3ce1e39c2/docs/cli-json.md)。程序通过 PATH 查找独立安装的 owly，无线后端单独构建。需要已支持的 Linux 无线环境。默认使用已经就绪的 Owly 会话，仅在明确指定 -radio 时由程序申请并保持会话，退出时释放。此操作可能中断普通 Wi-Fi，勿在依赖无线连接的远程主机上启用。

## 本地复测

在 sender 目录用 Go 1.22+ 执行 make test 和 make build。测试使用合成 JPEG 与模拟 Owly，不开无线、不传照片。输出文件在 ../dist 下。

在已配好 Owly 的兼容 Linux 测试设备，可执行 ../dist/nova-send-amd64 /path/to/photo.JPG。程序先检查 JPEG 格式，列出设备名称和 ID。选序号后需输入 YES 确认。发送的是包含原有元数据的文件。选择前请核对目标，发现的名称不能证明身份。未确认则不发送。

## 当前验证边界

- 接收端重名时按 ID 区分。重复选择同一路径只发一次，不同路径的同名照片会阻止整批发送。发送前复查文件标识、尺寸与修改时间。无自动重试。
- 浏览默认 10 秒，默认连续 90 秒未获接受或字节进展才超时。选项 -seconds 与 -timeout 可调整。后端无发送阶段 JSON，退出码不代表 iPhone 入库，已识别 Owly 0.5.0 的明确拒收提示。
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

## 0.3 双卡选片与进度

这是 Linux ARM64 命令行测试包。不能用于相机刷机或直接放进 SD 卡启动。包内 owlyd 仅供兼容性测试，未安装系统服务。已有可用 Owly 会话的 Linux ARM64 环境可在解压目录运行以下命令。

```sh
sha256sum -c SHA256SUMS
PATH="$PWD:$PATH" ./nova-send -dcim /media/card1/DCIM /media/card2/DCIM
```

按参数顺序标记卡号，列出 DCIM 及其下一层目录的 JPEG，按路径倒序排列。n 和 p 翻页，输入全局序号如 1 3 9 后回车。检查选片清单、设备名称和 ID 后输入 YES，回车取消。不同卡同名请分开发送。Ctrl+C 可中断，已交给对方的内容无法撤回。

进度源是 Owly 0.5.0 的标准错误输出，按传输数据量计算，与照片大小之和可能不同。后端格式改变时可能没有进度。达到 100% 只代表发送字节进度，最终仍须核对接收端。

在源码 sender 目录完成 ARM64 两项构建后运行 make bundle 即可打包。使用 BUNDLE 指向压缩包执行 bash integration/vm.sh 可复测包内发送程序。

## 4.19 与 6.1 对照验证

沿用上面的 ARM_ROOT、QEMU_ARM 和包路径，在 sender 目录执行。vm419.sh 用 dpkg-deb 临时提取 Debian 4.19.118 内核和 veth，支持用 KERNEL_DEB 指向已缓存的同一安装包。校验值锁定复测版本。

```sh
export BUNDLE="$PWD/../dist/nova-send-0.4-linux-arm64.tar.gz"
bash integration/vm419.sh
bash integration/vm.sh
```

2026-12-30 两组均在 QEMU virt、四核 Cortex-A53、768 MiB、无外置网卡条件下通过。关闭系统总线且没有 awdl0 时发现设备失败（NO_LINK_PASS）。创建 veth 后，双卡选片、进度和两张 JPEG 逐字节比对通过（ARM64_NOVA_PASS）。这里的 awdl0 只是接口名。没有运行松下 Linux 4.19.124、原厂根文件系统、RTOS 或真实无线驱动。内存大小是实验参数。

## 0.4 慢速传输与原图测试

-timeout 现在表示最长无进展时间，默认 90 秒。首次接受和已发送字节数创新高会重置计时，重复通知不会。使用固定版本 Owly，若后端没有输出进度则仍受该超时约束。超时后需人工核对接收结果。

2026-12-30 在上述两个虚拟环境中均通过 17,456,485 字节的 6000×4000 合成 JPEG 与小图的双文件比对。单元测试另用模拟后端验证持续进展能超过原定时长，重复进度无法续时。没有测量相机无线速度。机内启动和无线发现仍待验证，勿把本包写入机身。
