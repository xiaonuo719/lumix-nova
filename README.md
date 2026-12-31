# Lumix Nova · Panasonic LUMIX S5M2X 原生 AirDrop

[English](README_EN.md) · [研发计划](PLAN.md) · [参与贡献](CONTRIBUTING.md)

**目标是在相机回放时选中一张 JPEG，按键选择附近的 iPhone，通过系统 AirDrop 把原图送入「照片」。** 发送时断开 USB，无需电脑中转、手机伴侣应用、路由器或互联网。

> **研发中，暂无可安装的相机版本。** 已验证 Linux 主机向实体 iPhone 投送测试图。S5M2X 机内直发成功记录为 **0**。首个验收机型为国行 DC-S5M2X（MC8223X），固件 2.7（0274），Linux 4.19.124 ARM64。

**2026-12-31 真机进展** · 国行 0274 已有 RAM 写入、回读、还原以及机内命令执行的[实测记录](research/ram-inject-20261231.md)，阶段复盘与瓶颈判断见[2026-12-31 状态总结](research/status-20261231.md)。测试位置的原值已写回，整机重启恢复、独立运行 Nova 和相机无线直发仍未验证。

## 目标架构

```mermaid
flowchart LR
    A["机身回放选片"] --> B["Nova Send"]
    B --> C["BLE 广播与附近设备发现"]
    C --> D["AWDL 直连"]
    D --> E["Owly · AirDrop 传输"]
    E --> F["iPhone 接受并入库"]
    B --> G["机身进度与取消"]
```

图中展示预期流程。Nova Send 在相机端的运行、无线连接和按键交互仍需真机验证。

## 哪些环节已经跑通

| 环节 | 实测环境和结果 | 仍待确认 |
|---|---|---|
| [相机只读诊断](research/m3.md) | USB 串口确认 0274，已记录 [Wi-Fi 开启状态](stage1/wifi-recon-snapshot.json) | 机内运行自编应用并安全退出 |
| [机内 RAM 实验](research/ram-inject-20261231.md) | 真机日志记录了命令执行标记，进程身份为 `uid=0` | 退出和重启后拍照、回放、Wi-Fi 与蓝牙能否正常工作 |
| [实体 iPhone 接收](sender/integration/m1.md) | NAS 直接调用 Owly，用户确认收到一张 1080×1080 测试图 | 该次未使用 Nova Send，未比对接收文件字节 |
| [ARM64 发送程序](sender/README.md) | 160 MiB QEMU 4.19 / 6.1，虚拟网络传输 21,896,213 字节合成 JPEG 并逐字节核对 | 机身原图直发、速度及稳定性 |
| [模拟 Wi-Fi 与 AWDL](sender/integration/hwsim/README.md) | ARM64 QEMU 4.19.124，禁用 veth，双模拟网卡连续 3 轮通过双向发现与 24 MP JPEG 比对 | QCA9377-3、原厂驱动及实体 iPhone 互通 |
| [BLE](sender/ble/) 与 [机身交互](sender/overlay/README.md) | 广播控制已做模拟测试，进度图层与按键原型已在模拟环境验证 | 机身蓝牙、当前照片映射、实体按键与屏幕 |
| [QCA9377-3 SDIO](research/qca9377-awdl.md) | [离线 ABI 审计](radio-kmod/)核对 8,028 项导出 CRC、6 个模块与 818 项导入版本 | 真机驱动运行及 AWDL 能力尚无结论 |

## 最需要社区帮助的三件事

1. [机内程序运行](docs/issues/runtime.md) · 寻找适用于原厂 0274、无需刷机、支持正常退出的应用运行环境。已观察到机内命令执行，尚无 Nova 应用的完整启动与退出记录。
2. [无线硬件兼容性](docs/issues/wireless.md) · 希望获得同款 SDIO 模组的可复核兼容性记录。[radio-gate](radio-gate/README.md) 目前支持能力枚举、离线预演、需显式确认的发送测试和被动统计，尚不能独立完成全部无线验收。
3. [回放选片](docs/issues/playback.md) · 寻找稳定的只读接口，将屏幕上选中的照片对应到正确的卡槽和 JPEG 文件。

如现有硬件路径被证实不可行，将记录证据并重新评估原生 AirDrop 的可行路径。VividGate Lite 仅提供设计参考。[早期回环实验](sender/cmd/nova-lite/README.md)保留用于追溯，热点相册、实况照片和手机伴侣均不在交付范围内。

## 新增工具与证据

- [stage1](stage1/) 增加 Windows COM 支持。只读身份核验可用 `python stage1\hj.py identity`。默认只自动选择唯一的 USB CDC-ACM 串口，多端口时须明确指定。目录还包含独立的 RAM 实验工具，不能把所有脚本视为只读。
- [captures](captures/) 包含这次实机的状态、日志和二进制样本。两次采样的模块列表不同，确认 SDIO 驱动绑定仍需设备侧证据。请勿在贡献中附加未经脱敏的抓取内容。
- [sdfw](sdfw/) 是单独的离线固件重打包研究。远端报告原包无改动往返逐字节一致。未验证在相机上安装或恢复，原厂系统直发的验收不依赖刷机。

[本次同步前的远端说明](https://github.com/xiaonuo719/lumix-nova/blob/720f47a73d7b95d6b53496b0cc20022f1bc4f2e7/README.md)保留工具目录、平台差异和历史测试范围。

## 无需相机的本地测试

在 Linux 仓库根目录运行，需 Go 1.22 或更新版本、支持竞态检测的 C 工具链、Python 3、Bash 和 POSIX shell。构建产物位于未跟踪的 `dist/`。下列测试不依赖这些产物。

```bash
# 1. Go 全包单测（含竞态检测：sender、ble、nova-check、nova-lite）
(cd sender && go test -race -count=1 ./... && go vet ./...)

# 2. stage1 离线单测（含串口模拟、恢复和 RAM 工具测试）
python3 -B -m unittest discover -s stage1 -p "test_*.py" -v

# 3. radio-gate 探测/回滚预演与证据汇总单测
python3 -B -m unittest discover -s radio-gate -p "test_*.py" -v
```

## 安全与贡献

坚持只读诊断或经过核验的易失性运行。禁止写 NAND、EEPROM、Flash 或刷机。请勿将实验包直接部署到相机。提交前移除个人照片、设备标识、凭据及原始日志。详见 [安全边界](PLAN.md) 和 [贡献指南](CONTRIBUTING.md)。

## 上游项目与致谢

| 项目 | 许可协议 | 本项目借鉴与参考内容 |
|---|---|---|
| **[t4t5/owly](https://github.com/t4t5/owly)** | MIT | 本项目 ARM64 Linux 原生 AirDrop 发送栈（`owly-awdl` / `owly-radio` / `owly-airdrop`）的核心底座与 CLI 协议；`sender/integration/patches/` 基于其源码以 MIT 方式打嵌入式流式补丁。 |
| **[zheznanohana/nekodrop](https://github.com/zheznanohana/nekodrop)** | GPL-2.0-only | 仅参考其工程架构与协议容错设计思路（2 槽有界流式 chunked 上传、慢链路自适应块长退避、BLE 2.5s 上升沿重脉冲 `repulse` 与传输期暂停 `hold`、单会话状态机与错误分类）；**本项目未直接链接或拷贝其 GPL 源码**。 |
| **[Th0rgal/qualcomm-airdrop](https://github.com/Th0rgal/qualcomm-airdrop)** | 见原仓 | 参考高通芯片 AWDL 能力验证的 Gate 0 思路（`nl80211` 帧测试与外部射频抓包对照）及慢链路/嵌入式 mDNS 调优经验。 |
| **[doubleloves/lumix-s5m2x-research](https://github.com/doubleloves/lumix-s5m2x-research)** | MIT / CC BY-NC 4.0 | 参考 DC-S5M2X V2.7（`0274`）硬件平台、RTOS/Linux 内存布局、按键/回放态资料以及 **Lumix-Core** 图层插件接口（`sender/overlay/` 严格固定提交哈希并保留 `LUMIX-CORE-LICENSE`）。 |
| **[Gordon-shin/lumix-s5m2x-research](https://github.com/Gordon-shin/lumix-s5m2x-research)** | 见原仓 | 参考 DC-S5M2X 服务模式 USB 枚举观察与 rootfs/模块结构分析。 |
| **[xiaosuhuai/vividgate](https://github.com/xiaosuhuai/vividgate)** | [后续源码快照](https://github.com/xiaosuhuai/vividgate/tree/ce49bf1fa17a0c0d57579571a2ceb31ddb466818)含 MIT 许可 | 借鉴临时运行与机身交互设计。v1.0-rc1 标签未见根目录 LICENSE，版本区别见 [M3](research/m3.md)。 |
| **[1RHorizon/lumix-s5m2x-ai-af](https://github.com/1RHorizon/lumix-s5m2x-ai-af)** | 见原仓 | 参考同机型（DC-S5M2X）研究背景与硬件对照。 |
| **[latteye/lumix-s9-hdr](https://github.com/latteye/lumix-s9-hdr)** | MITNC-1.0 | 仅参考其纯文本配置分离、多锚点预检、组合键唤醒、OSD 脏矩形局部刷新及 Unicorn ARM64 硬件写陷阱离线测试思路（见 [生态调研](research/s9-ecosystem-lessons.md)）；**未拷贝其源码**。 |
| **[wlxz-v/latent-venus](https://github.com/wlxz-v/latent-venus)** | 见原仓 | 仅参考其启动锚点/热重入守卫、OSD 属性存档复原核对、黑匣子日志与打包规范（见 [生态调研](research/s9-ecosystem-lessons.md)）；**不采用其 Flash 持久化底座**。 |
| **[hesperus-project/hesperus-emulator](https://github.com/hesperus-project/hesperus-emulator)** | GPL-3.0-or-later | 仅作同代 Venus Engine 硬件架构与离线仿真边界的只读文档参考（见 [生态调研](research/s9-ecosystem-lessons.md)）；**未拷贝或链接其 GPLv3 源码**。 |
| **Panasonic OSS（[DC-S5M2X](https://ospo.panasonic.com/oss/dsc/DC-S5M2X.html) / [DC-S9](https://ospo.panasonic.com/oss/dsc/DC-S9.html)）** | GPL-2.0 | 官方公开 Linux `4.19.124` 内核源码与板级配置（`MC8223X` / `MC8259`），用于内核配置对照与 `radio-kmod/` 的 `backports` ABI 核验。 |
