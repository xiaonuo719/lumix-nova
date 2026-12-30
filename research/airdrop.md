# S5M2X 机内直发可行性 · 2026-12-30

目标是断开 USB，无电脑、路由器或接收 App，由机身发送一张 JPEG 并在 iPhone 的系统隔空投送中接收。尚未实现。当前优先调研 Owly 单独发送与 S9 原作者直接适配。DevPilot 原有任务不计入本目标。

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
