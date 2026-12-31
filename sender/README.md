# Nova Send 0.5 · Linux JPEG 批量发送端

当前采用 Go 应用与外部 Owly CLI 分离的方案。目标是让两者最终运行在同一台相机上。此版本为 Linux 命令行程序，无机内菜单、相机部署包或网络中转。能构建 ARM64 程序不代表相机支持运行它。

接口对照 [Owly CLI 文档](https://github.com/t4t5/owly/blob/b611c3024924cf9fa20a048dfeaaafd3ce1e39c2/docs/cli-json.md)。程序通过 PATH 查找独立安装的 owly，无线后端单独构建。需要已支持的 Linux 无线环境。默认使用已经就绪的 Owly 会话，仅在明确指定 -radio 时由程序申请并保持会话，退出时释放。此操作可能中断普通 Wi-Fi，勿在依赖无线连接的远程主机上启用。

## 按键模式（开发版）

在配置好 Owly 的测试环境中运行 `nova-send -keys -dcim /card1/DCIM /card2/DCIM`。按键由标准输入逐行提供，尚未连接机身按钮或屏幕。每行只代表一次按下，接入硬件时需过滤按住产生的重复事件。

1. 用 `up` 和 `down` 浏览文件名，`ok` 勾选或取消勾选。至少勾选一张后按 `next` 进入搜索。
2. 用上下键浏览设备，核对名称和 ID 后按 `ok`。发现的名称不能证明身份。
3. 确认页默认选中取消。确认要发送含元数据的原图时，按 `down` 选中发送，再按 `ok`。发送前各输入界面支持 `back` 退出，断流或未知键也会取消。

可与 `-status` 组合。标准输出只包含进度事件，交互提示走标准错误。未加 `-keys` 时仍使用序号和 YES。2026-12-31 的 ARM64 虚拟机测试使用两张模拟卡和隔离的虚拟网线，已比对两张原图。尚未验证机身 Wi-Fi 或 iPhone 接收。

## 单张回放选片实验

Linux 开发环境可用 `nova-send -keys -playback STATE DIR1 [DIR2]`。目录按物理卡槽顺序指定，分别指向两张模拟卡的 DCIM。与 `-dcim` 互斥。跳过相册浏览，显示当前卡号、路径、尺寸和大小，仍需选设备并确认发送。确认页默认取消。

`STATE` 是实验宿主提供的只读快照。原厂回放接口尚未接入。宿主用原子重命名发布一行 UTF-8 文本，以制表符分隔正整数版本号、卡槽（1 或 2）、相对 DCIM 的 JPEG 路径，以 LF 结束。例如 `printf '7\t2\t100/P1000001.JPG\n'` 表示卡 2 的照片。只接受 DCIM 根目录或下一层相册内的普通 JPEG。每次切图、切回或换卡都必须更新版本号，退出回放或失去可靠映射时撤掉快照。过期但未更新的宿主数据无法由发送端自行识别。

选片时打开只读文件，确认后复核快照、DCIM 目录身份、文件身份、大小和修改时间。失效时停止，本次不调用 `owly send`。确认后通过继承的文件描述符传给 Owly，在私有临时目录用指向 `/proc/self/fd/3` 的符号链接保留原名，不复制照片。退出时清理链接。需 Linux procfs 和可信的临时目录，任何机内实验前须先确认临时目录为 tmpfs。文件描述符能固定选中的文件，无法冻结对同一文件的原地写入。仅选择已完成写入的 JPEG。

使用下文的 ARM64 QEMU 环境，在 sender 目录运行 `make build` 后，以当前构建和打过补丁的 Owly 运行 `NOVA_PLAYBACK=1 bash integration/vm.sh`，不要指定旧版 `BUNDLE`。两个卡槽具有同名、不同内容的合成 JPEG。测试先检查默认取消后接收目录为空，再明确发送卡 1 的照片，逐字节比对并检查只收到这一张。成功输出 `NOVA_PLAYBACK_PASS`。此测试使用虚拟网线，未涉及真机按键、AWDL 或 iPhone。

## 模拟无线链路

[双网卡 AWDL 验收](integration/hwsim/README.md)使用松下发布的 Linux 4.19.124 源码、QEMU virt 和两块 mac80211_hwsim 模拟网卡。已禁用 veth，测试覆盖模拟蓝牙控制、双向发现与 IPv6、拒收、超时、24 MP JPEG 逐字节比对、退出后重开无线发送另一张同名照片以及对端下线。接收端为 Linux Owly，尚未验证手机或原厂无线驱动。旧版 veth 测试继续用于发送端回归。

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

## 快速发现与分段计时

加上 -quick 后，首个有效接收端响应时就结束发现并显示候选。仍须核对名称和 ID、选择序号并输入 YES。仅显示首个响应，无法判断是否有同名设备。设备不符或存在歧义时请取消，移除 -quick 查看完整列表。默认仍等待完整发现窗口。该选项不改变 Owly 的无线速率和再次查找目标的流程。

输出分别记录发现、发送命令启动至收到接受确认、接受至命令结束耗时。最后一段包括上传与等待响应，不包含 iPhone 照片入库。固定版本 Owly 在等待接受时超时或出错也可能报告 declined，不能推断用户主动拒绝。

在 sender 目录运行 make build 和 unshare -rn bash integration/quick.sh。需要 PATH 中有 owly、ffmpeg、ip。两种模式向隔离网络中的虚拟接收端发送同一合成 JPEG，收到文件后逐字节比较。一次本地对照中发现分别为 5.008 秒和 30 毫秒，不能外推到实际无线环境。

## 0.5 实验包与验证边界

本包针对 Linux ARM64。相机上未验证临时程序启动，不能放入 SD 卡自动运行。压缩包内不含照片、机身固件或无线驱动。先在解压目录运行 `sha256sum -c SHA256SUMS`。用 `./nova-ble-wake --dry-run` 可离线检查五条 H4 命令。默认模拟 v3，兼容参数为 `--version 1`。未加 dry-run 的独立程序会操作 UART，仅适用于已初始化、可独占的实验控制器。SIGUSR1、SIGTERM 或 Ctrl+C 会请求停播并恢复串口设置。

- nova-send 的 `-ble-mode auto` 和 `bluez` 沿用 Owly 的广播行为，BlueZ 不可用时后端可能只做发现。`off` 让 browse 和 send 都跳过 BLE。`uart` 使用独立 H4 控制器，默认 `-ble-uart /dev/ttyUSI0`、3000000、RTS/CTS，按需启用 `-ble-ibs`。未发现时每 8 秒停播 2.5 秒，最多轮换两次。收到首个接收端事件后停止轮换，接受时请求停播。要覆盖两个重试周期，设置 `-seconds 30`。
- 已有网络接口时可用环境变量 `NOVA_MDNS_ONLY=1` 跳过发送端的 owlyd 查询。上传开始前已结束浏览，传输期间不继续轮询 mDNS。保留原有 `-radio` 供支持 Owly 的 Linux 主机使用。
- 四个补丁针对 Owly b611c3024924cf9fa20a048dfeaaafd3ce1e39c2。发送时先建立源文件清单，接收端同意后再编码，以两个 128 KiB 队列槽发送分块正文。进度按源文件字节估计，100% 后仍需等待最终响应。可选的 `owly send --file-icon` 接受最多 96 KiB 的 JPEG 缩略图。只在同一次 owly send 进程内按端点核对首次 TLS 证书，不跨独立 browse 进程或重启持久信任。退出码 1 表示 Ask 返回 401 或 403，2 表示其他失败，不自动重试。
- 在 sender 目录先执行 `bash integration/build-arm.sh` 和 `make test build ble-build`，再按 overlay/README.md 构建图层。执行 `bash integration/package.sh` 生成 0.5 实验包。vm.sh 和 vm419.sh 使用 160 MiB，发送端 /tmp 的 tmpfs 上限为 1536 KiB，接收目录为单独的 tmpfs，测试会核对两张合成 JPEG 的内容。加 `NOVA_OVERLAY=1` 检验按键和图层事件。

## 历史实验

[nova-lite](cmd/nova-lite/README.md) 与 `integration/lite-*` 保留用于回环兼容性复测。原生 AirDrop 发送端无需启动该服务。计划和真机验收见 [PLAN.md](../PLAN.md)。
