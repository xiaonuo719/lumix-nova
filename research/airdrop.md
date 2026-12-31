# S5M2X 机内直发可行性 · 2026-12-31

目标是断开 USB，无电脑、路由器或接收 App，由机身发送一张 JPEG 并在 iPhone 的系统隔空投送中接收。尚未实现。当前由 Nova 独立评估国行 S5M2X 2.7 的机内运行和原装无线兼容性，不依赖 S9 作者提供适配。DevPilot 原有任务不计入本目标。

## 量产硬件证据 · 北美版本

已分别从松下 [DC-S5M2X 快速指南](https://help.na.panasonic.com/wp-content/uploads/2023/06/DCS5M2X_DVQX2378ZA_ENG.pdf) 与 [DC-S9 快速指南](https://help.na.panasonic.com/wp-content/uploads/2024/07/DCS9_QuickStartGuide_ENG.pdf) 第 1 页提取并对照 FCC ID，两者均为 VPYLBEE5ZZ1PJ。[村田 Type 1PJ 规格](https://www.murata.com/en-US/products/connectivitymodule/wi-fi-bluetooth/overview/lineup/type1pj?videoId=6323114074112) 对应 LBEE5ZZ1PJ，QCA9377-3，Wi-Fi 经 SDIO，蓝牙经 UART。手册证据独立于 QEMU，优先于早期猜测。

证据限于上述版本。用户已确认机身为国行 DC-S5M2X 2.7，国行无线模组待核实。VividGate 演示机地区未确认。无线模块相同并不说明驱动或可调用的接口相同。后续重点是这款 SDIO 模块在实际机身上的发送支持与机内应用接口。仅有 PCIe 同系列案例不能通过验收。

[VividGate 维护版官网](https://vividgate.cc/)的隔空投送说明涉及机身蓝牙、手机接收设置和机内相册。[Lite 公开版](https://github.com/xiaosuhuai/vividgate#readme)则记录了相机热点与手机端工具。两者应分开评估。公开说明没有给出维护版所用驱动及其与国行 S5M2X 的兼容性证明。

## S9 VividGate Beta 视频复核 · 2026-12-31

两条笔记对应 DC-S9 的机内隔空投送。以下时间是视频内位置。用画面核对操作结果，用作者口述记录实现声明。

| 来源 | 时间 | 可复核的内容 |
|---|---|---|
| [12 月 27 日实机演示](https://xhslink.com/o/AVgFHnkAtie) | 00:19–00:23 | 机内菜单标题有 VHT80。扫描页初始显示 `AWDL:0 SRV:0 DISC:0`，随后列出 iPhone 和 Mac。视频没有给出三个字段的定义。 |
| 同一演示 | 00:24–00:34 | 机身显示实况照片封装和投送进度，iPhone 出现 AirDrop 接收提示，随后照片应用显示对应画面和 LIVE 标记。 |
| 同一演示 | 00:38–00:59 | 再次扫描并选择 MacBook Air。Mac 系统隔空投送通知显示 LUMIX S9 分享一张照片，接受后在照片应用打开。 |
| [12 月 29 日进度说明](https://xhslink.com/o/1Tq56hQDMVA) | 00:13–00:27 | 作者口述机内 Linux、BLE 唤醒、切换至 5 GHz 点对点通信、发现和加密传输。约 00:20 的示意图还标注了 80 MHz。 |

这与 [Apple 的隔空投送说明](https://support.apple.com/zh-cn/guide/security/sec2261183f4/web)中 BLE、点对点 Wi-Fi 和 TLS 的分工相符。视频支持 S9 上的系统接收体验，未独立测量实际信道宽度，也未展示驱动、服务调用、协议库或握手记录。可优先验证松下原厂服务能否初始化并维持无线接口，单独核对 Nova 的 AWDL 发现与传输。不能将 Lite 热点相册或原厂 LUMIX Sync 视为已实现这套直连的证据。

[Nova 双网卡实验](../sender/integration/hwsim/README.md)在信道 6 上验证应用流程。固定版本 [Owly 的无线接口](https://github.com/t4t5/owly/blob/b611c3024924cf9fa20a048dfeaaafd3ce1e39c2/crates/owly-radio/src/sys.rs#L64-L70)使用 HT20。本次在同一 QEMU 内核下用 `iw phy phy0 info` 核对，模拟网卡列出了 VHT 能力，但 5220 和 5745 MHz（信道 44、149）均标为 `no IR`。这只描述该虚拟机的当前状态。5 GHz 直连、实际协商带宽及实体接收端仍需分别验证。

## NekoDrop 与黑苹果的无线适配证据

2026-12-31 核对。NekoDrop 可作为 S9 维护版的候选设计参考。公开材料没有确定 S9 使用的代码、后端或驱动版本。

- [NekoDrop 架构](https://github.com/zheznanohana/nekodrop/blob/d166ae0e26ab60a15985b3528a9f77f4cd89410c/docs/ARCHITECTURE.md)将 AirDrop、AWDL 和各网卡后端分开。[硬件实测表](https://github.com/zheznanohana/nekodrop/blob/d166ae0e26ab60a15985b3528a9f77f4cd89410c/README.md#L261-L263)记录了三款 WCN7850 板卡按需使用无线并交还系统的结果。[同一提交的兼容性文档](https://github.com/zheznanohana/nekodrop/blob/d166ae0e26ab60a15985b3528a9f77f4cd89410c/docs/COMPATIBILITY.md#L107-L112)仍将 WCN7850 列为不可行，与实测表冲突。以具体板卡记录为准，未找到 QCA9377-3 SDIO 的对应记录。
- [Intel AX210 黑苹果项目](https://github.com/kevineduardo/ax210-airdrop-awdl-hackintosh#what-works)报告测试机双向投送成功，发现仍有失败，且同一网络下部分文件可经过普通 Wi-Fi。验收时应区分设备发现、接收确认和文件实际经过的接口。
- [AirportQCA 的 QCA9377 Tahoe 实测](https://github.com/Xtuber14/AirportQCA/blob/main/docs/TAHOE_QCA9377_V18.md)覆盖 PCIe 网卡扫描、连接和睡眠恢复，明确未实现 AWDL。[Ath10kMac](https://github.com/jonasw8/Ath10kMac)也未支持 AWDL。两者无法判定国行机身的 SDIO 版本可行或不可行。

Nova 继续使用 Owly 的 Linux 后端。借鉴按需启停、失败后恢复和延迟发现重试。原厂热点可用于观察无线启动状态，热点是否能与 AWDL 同时运行仍未知。[虚拟机测试](../sender/integration/hwsim/README.md)隔离普通网络并延迟启动接收应用，覆盖两轮蓝牙广播重试与同次开机再次投送。

## 松下公开源码对照

分别从 [DC-S5M2X](https://ospo.panasonic.com/oss/dsc/DC-S5M2X.html) 和 [DC-S9](https://ospo.panasonic.com/oss/dsc/DC-S9.html) 的 OSS 目录获取 linux-4.19.124.tar.gz。S9 页面也列出 S1RM2，[独立机型资料](https://github.com/iampaulc/lumix-s9-firmware-tools) 支持 MC8259 对应 S9。两页还列出 glibc 2.27 和 libnl 3.4.0。没有将这些清单绑定到用户当前的固件版本。

使用 Python 3.11 运行 `python3 research/compare_boards.py S5M2X.tar.gz S9.tar.gz`。只读取两份公开源码包的 ARM64 默认配置与板级文件。原包 SHA-256 顺序如下。

- MC8223X  2468af4cfb8fa6e22cca5d2660ea270e14e1cceaa1c63359756aab396b791d67
- MC8259  44623ea2ef253d0e98d1b97dc9d351a2df3ccdd247b361c67c6911f80ba870c3

比较含 CONFIG_ 的文本记录（包含注释与重复项），两边共有 545 行且顺序相同。MC8223X 额外两项位于 USB 缓冲区配置。统一板名后 .dtsi 和 GPIO 头文件逐行相同，.dts 有 SD 时序差异。默认配置不等于实机运行配置。未从这些文件确认无线芯片具体型号。

## 决策与证据缺口

- [S5M2X 社区系统清单](https://github.com/Gordon-shin/lumix-s5m2x-research/blob/main/docs/128-program结构与rootfs分析.md) 提到 QCA 无线固件及 wlan.ko。厂商和文件名不能证明当前加载的驱动、型号或 AWDL 支持。
- [Owly](https://github.com/t4t5/owly#supported-hardware) 自带发现和发送。支持表中同属 Qualcomm 的不同驱动结果有成功也有失败。未找到 MC8223X 实测。[Omdrop](https://github.com/netmojo-systems/omdrop-plugin) 依赖额外无线后端，移植桌面层无法弥补驱动兼容性。
- [VividGate](https://vividgate.cc/) 目前只列 S9 2.1。未见其公开确认使用 OWL、Owly 或 Omdrop。[松下官方 SDK](https://av.jpn.support.panasonic.com/support/global/cs/soft/tool/sdk.html) 的 S5M2X 条目是 Windows USB 工具，未提供机内应用部署依据。
- 下一次复核重点是 S5M2X 适配公告、实际无线模块和驱动版本的公开证据，以及受支持的机内执行接口。若社区已有适配，优先要求可复核的单镜头演示，展示型号、固件、断开 USB、机身选片、iOS 系统弹窗和收图信息。暂不安排真机改动。

## 新线索 · 1RHorizon 与 doubleloves

- [1RHorizon AI AF](https://github.com/1RHorizon/lumix-s5m2x-ai-af) 的作者报告 S5M2X 上 v1.4.0 检测框工作。[Issue 1](https://github.com/1RHorizon/lumix-s5m2x-ai-af/issues/1) 对应非 X 机型。NPU 检测模型可被原有程序调用，不能据此推断可运行自定义无线服务。
- 作者引用的 [doubleloves 项目](https://github.com/doubleloves/lumix-s5m2x-research) 有插件宿主和 960×640 菜单原型，作者标记为模拟器验证。其 [OpenHarmony 分支目录](https://github.com/doubleloves/lumix-s5m2x-research/tree/main/OpenHarmony) 将 QCA9377 SDIO 列为无线适配目标。新系统与无线方案的验收环境为 QEMU。原厂系统的实机采样并不等于无线方案已上机。
- 下一步只接受能指明量产机无线模块及总线的原厂资料或实测记录，再核对 [Owly 的设备表](https://github.com/t4t5/owly#supported-hardware)。当前未找到对应机型与驱动完成 iOS 收图的案例。不要将同芯片 PCIe 版本或网页演示当作验收结果。

## 0.3 选型复核

- [omdrop-awdl](https://github.com/netmojo-systems/omdrop-awdl) 针对 Broadcom BCM4387 与 brcmfmac。缺少适用于上述 QCA9377 SDIO 的证据。
- [airdrop-linux](https://github.com/kimsherry/airdrop-linux) 将协议层接到 OWL，仍依赖无线硬件能力。替换发送协议层不能证明机身能发现 iPhone。
- [Owly 发送端实现](https://github.com/t4t5/owly/blob/b611c3024924cf9fa20a048dfeaaafd3ce1e39c2/crates/owly-cli/src/airdrop.rs#L267-L296) 提供接收确认和字节计数。Nova 0.3 对固定版本解析这两项，在虚拟以太网中复测通过。

## 2026-12-30 同类机身案例复核

- [GRLife Pro 2.19.0 / 理光 GR IV](https://grlife.app/blog/grlife-pro-2-19-0-airdrop-ricoh-gr-iv/)（12 月 26 日）公开描述了回放直发、JPEG 和 RAW 选择、每张确认、退出恢复原机无线服务。
- [GRLife Pro 2.20.0 / GR III 和 IIIx](https://grlife.app/blog/grlife-pro-2-20-0-airdrop-ricoh-gr-iii-iiix/)（12 月 27 日）在 2.4 GHz 上提供 JPEG 原图和两档缩图，作者估计 13 MB 原图约一分钟。两篇均为项目自述，示意图不能代替实测。没有确认驱动、源码复用或 S5M2X 适配。
- [ESP32Drop](https://github.com/s-iwaki-d/ESP32Drop) 报告 M5Stack StopWatch 到 iPhone 的小图片测试，较大文件只在 Mac 验证。不可代替原图测试。
- [qualcomm-airdrop](https://github.com/Th0rgal/qualcomm-airdrop) 报告 Motorola Razr 60 Ultra 与 iPhone 互通，使用 WCN7851，不能外推至 QCA9377 SDIO。

Nova 后续验收建议保留原图默认值。优先测一张 13 MB 以上 JPEG、单次接收、留在同页切换照片。对 90 秒整批超时增加慢链路测试，关注持续传输会不会被中断。分别检查正常退出、拒收、取消后的无线服务恢复。以上是待测项。

## 2026-12-31 · 机内应用、协议复用与安装方式

| 项目 | 能核对到的实现 | 真机证据与限制 |
|---|---|---|
| 尼康 ZR · zr-airdrop | [Linux 发送程序](https://github.com/kaconAh/zr-airdrop/blob/59548f2c22db7ca12cb0c7918e92a7ac5ad0c055/linux/zr_airdrop_linux.c)处理发现、确认与上传。[第三方说明](https://github.com/kaconAh/zr-airdrop/blob/59548f2c22db7ca12cb0c7918e92a7ac5ad0c055/THIRD_PARTY.md)明确复用并适配 OWL 分支，另有内核模块和无线芯片固件依赖。 | [作者记录](https://github.com/kaconAh/zr-airdrop/blob/59548f2c22db7ca12cb0c7918e92a7ac5ad0c055/README.md)是改过 C2.00 的 pt181 真机向 MacBook 发送首张 JPEG。同次开机无法再次打开分享窗口。公开构建与实测版本有差异。 |
| 理光 GR · GRLife Pro | [2.21.0](https://grlife.app/blog/grlife-pro-2-21-0-airdrop-from-playback-ricoh-gr/)将当前照片接入回放菜单，要求固件、卡上应用和 AIRDROP 目录配套更新。 | [2.21.1 更新记录](https://grlife.app/updates/index.html?lang=zh-hans)显示已装 2.21.0 的 GR IV 仅更新卡上文件即可修复慢读时关机的问题，III / IIIx 仍需重刷。GR III 仅做离线验证。 |
| 松下 S9 · VividGate | [维护版](https://vividgate.cc/)列出默认 RAM 模式、可选持久化模式及机内隔空投送。作者说明 RAM 模式不写机身闪存，设置仍可写卡。 | [公开 Lite 版](https://github.com/xiaosuhuai/vividgate#readme)记录的是热点加手机端 a-Shell mini。无法从 Lite 判定维护版使用哪个 AWDL 实现，也未独立验证维护版各模式的收图效果。 |

Nova 采用临时机内应用方案。自行实现回放选片、确认和会话管理，复用 Owly 完成隔空投送。无需松下提供 AirDrop 功能，也无需为此重打包整机固件。机身适配仍要验证应用启停、只读取得当前 JPEG、无线驱动能否支持 AWDL，以及退出后能否恢复原有服务。保留不写卡、不写机身闪存的约束。

[模拟无线测试](../sender/integration/hwsim/README.md)已覆盖取消、拒收、超时后成功发送。参照 ZR 的复开失败，新增同一次开机内「发送成功 → 退出并重启相机侧无线 → 再次进入 → 第二张不同原图发送成功」。三轮冷启动均通过逐张比对和模拟无线退出检查。真机仍需重测回放窗口、无线恢复与 iPhone 收图。[NAS 到 iPhone 的单次成功](../sender/integration/m1.md)不能替代此项。
