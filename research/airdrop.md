# S5M2X 机内直发可行性 · 2026-12-30

目标是断开 USB，无电脑、路由器或接收 App，由机身发送一张 JPEG 并在 iPhone 的系统隔空投送中接收。尚未实现。当前由 Nova 独立评估国行 S5M2X 2.7 的机内运行和原装无线兼容性，不依赖 S9 作者提供适配。DevPilot 原有任务不计入本目标。

## 量产硬件证据 · 北美版本

已分别从松下 [DC-S5M2X 快速指南](https://help.na.panasonic.com/wp-content/uploads/2023/06/DCS5M2X_DVQX2378ZA_ENG.pdf) 与 [DC-S9 快速指南](https://help.na.panasonic.com/wp-content/uploads/2024/07/DCS9_QuickStartGuide_ENG.pdf) 第 1 页提取并对照 FCC ID，两者均为 VPYLBEE5ZZ1PJ。[村田 Type 1PJ 规格](https://www.murata.com/en-US/products/connectivitymodule/wi-fi-bluetooth/overview/lineup/type1pj?videoId=6323114074112) 对应 LBEE5ZZ1PJ，QCA9377-3，Wi-Fi 经 SDIO，蓝牙经 UART。手册证据独立于 QEMU，优先于早期猜测。

证据限于上述版本。用户已确认机身为国行 DC-S5M2X 2.7，国行无线模组待核实。VividGate 演示机地区未确认。无线模块相同并不说明驱动或可调用的接口相同。后续重点是这款 SDIO 模块在实际机身上的发送支持与机内应用接口。仅有 PCIe 同系列案例不能通过验收。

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
