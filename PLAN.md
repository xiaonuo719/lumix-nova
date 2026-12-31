# Lumix Nova · S5M2X 原生 AirDrop 续接执行计划（Codex Handoff Plan）

> **工作目录**：仓库根目录
> **目标设备**：国行 Panasonic LUMIX DC-S5M2X（`MC8223X`，固件 V2.7 / `0274`，Linux `4.19.124` aarch64，无线模组 Murata Type 1PJ / Qualcomm **QCA9377-3** SDIO Wi-Fi + UART BT 5.0）\
> **制定日期**：2026-12-31\
> **适用对象**：交由 Codex 按阶段（Phase / Task）接力实现与验证

---

## 0. 全局红线与环境约定（Codex 必读）

1. **安全红线（绝对禁止越界）**：
   - **严禁写 NAND / EEPROM / Flash / 刷机**：不触碰 `/dev/nvmd0`、`/dev/mtd*`、`/dev/mtdblock*`，不调用 HJ Shell 任何写命令（`eq`/`ed`/`ew`/`eh`/`eb`/`mw`/`mm`/`fill`/`memset`/`write*`/`erase*`/`flash*`/`prog*`）。
   - **所有机内实验必须为只读或易失性（RAM / `/tmp` tmpfs）**：用户已确认允许易失性运行。只在进程 RAM 和经核验的 tmpfs 使用临时数据，禁止持久修改、写卡或刷机。须单独核验退出与恢复，不预先保证断电能消除所有副作用。
   - **隐私与脱敏**：任何提交或落盘的快照/日志不得包含真实 Wi-Fi 密码、机身序列号、原始 MAC 地址或用户照片。
2. **NAS 环境约束**：
   - 大体积源码、内核构建缓存和镜像优先放在项目内 `.tmp/` 或已有的 `~/.cache/nova-build/`。
   - 不修改 NAS 系统服务、不用 `sudo`；访问 `/dev/ttyACM0` 沿用既定无特权容器方式：
     ```bash
     docker run --rm --network=none --read-only --cap-drop=ALL --user 1000:20 \
       --device=/dev/ttyACM0 \
       -v "$PWD/stage1:/work:ro" \
       --entrypoint python3 jxxghp/moviepilot-v2:latest \
       /work/hj.py identity
     ```
   - 遵循 WorkSpace 防乱规范：临时产物放项目内 `.tmp/` 或 `artifacts/`，不向 WorkSpace 根目录散落文件。
3. **关键上下文文档（开始任务前先只读核对）**：
   - 总体路线与进度：`README.md`
   - 无线可行性与 Gate 0–2 门禁标准：`research/qca9377-awdl.md`
   - M3 机内条件与实机联机记录：`research/m3.md`
   - 发送端与 QEMU 复测说明：`sender/README.md`、`sender/overlay/README.md`
   - 同平台开源生态调研与可吸收工程经验：`research/s9-ecosystem-lessons.md`

---

## 1. 唯一交付目标

在原厂 DC-S5M2X 2.7 上从回放画面选中 JPEG，直接通过 AirDrop 发到附近的 iPhone。电脑可用于开发与临时准备，发送时必须断开 USB。无需手机伴侣、NAS、路由器或互联网。验收以真机结果为准。

VividGate Lite 仅为临时运行与用户交互的设计参考。保留 [nova-lite](sender/cmd/nova-lite/README.md) 和 `sender/integration/lite-*` 作为早期回环实验。停止推进热点相册、实况配对、伴侣应用及旧 Phase E。不要将 S9 专用程序下发到 S5M2X。

### S5M2X 同机型项目索引

核对固件内容和 Linux 用户空间时，先查以下已有记录。区分社区解包报告、本地文件和本机实测。

- [Gordon-shin/lumix-s5m2x-research · docs/128-program结构与rootfs分析.md](https://github.com/Gordon-shin/lumix-s5m2x-research/blob/main/docs/128-program结构与rootfs分析.md) 涉及固件 program 结构、根文件系统和原厂模块清单。见[本地摘记](research/airdrop.md)和[证据索引](research/qca9377-awdl.md)。
- [doubleloves/lumix-s5m2x-research](https://github.com/doubleloves/lumix-s5m2x-research) 涉及同机型探针、CamTop、Lumix-Core 和 OpenHarmony。各自的机身实测及模拟验证范围见 [M3 记录](research/m3.md)。
- [1RHorizon/lumix-s5m2x-ai-af](https://github.com/1RHorizon/lumix-s5m2x-ai-af) 涉及对焦模型，参考范围见[本地记录](research/airdrop.md)。

## 2. 当前进度与证据

| 阶段 | 已完成 | 尚缺证据 |
|---|---|---|
| A · 基线与只读摸底 | 已完成分组提交、离线测试、[Wi-Fi 快照](stage1/wifi-recon-snapshot.json)及串口身份和恢复检查 | 联机仅说明诊断通信正常 |
| 机内运行 · 0274 | [真机记录](research/ram-inject-20261231.md)显示 RAM 测试位置原值还原及机内命令执行 | 独立运行 Nova、正常退出、重启和原厂功能恢复 |
| B · 发送端 | [NAS 直接调用 Owly 的一次实体 iPhone 投送](sender/integration/m1.md)，[ARM64 虚拟机传输和模拟交互](sender/README.md) | Nova Send 在机身上的实际发现、选机、发送和取消 |
| C1 · 驱动构建 | [ABI 离线核验](radio-kmod/)已完成 | 未验证机身加载、无线兼容性或退出恢复 |
| C2 · 无线模拟 | [ARM64 QEMU 双网卡](sender/integration/hwsim/README.md)三轮通过 AWDL 发现、双向 IPv6、拒收、超时、24 MP JPEG 比对和退出检查 | 仅模拟单信道，不能判定真机 Gate 0b / 1b |
| C2 · 无线能力 | [工具](radio-gate/README.md)支持枚举、预演、显式确认的发送测试和被动统计 | Gate 0b、1a、1b 均未完成实机验收。缺少证据时保持未判定 |
| D · 相机直发 | 成功次数为 0 | 机内运行、回放映射、直发及退出恢复 |

## 3. 下一批工作

以下三项可分别收集证据。当前优先确认前两项的可行性。

1. **[机内运行](docs/issues/runtime.md)**。确认符合第 0 节且适配 0274 的运行环境。记录最小自检进程的启动、退出和原厂功能恢复。已有 USB 身份检查无需作为独立里程碑重复执行。
2. **[无线兼容性](docs/issues/wireless.md)**。先对照[两次采样](research/m3.md)，在 Wi-Fi 开启时核实 SDIO 设备实际绑定的驱动及模块。按[无线研究记录](research/qca9377-awdl.md)区分同芯片参考、相机实测和模拟数据。独立观察到的候选 ACK 不能计作已确认的硬件应答。仅在证据充分时判定当前配置可行或不可行。若不可行，记录具体限制，重新评估支持原生 AirDrop 的驱动或硬件条件。
3. **[回放选片](docs/issues/playback.md)**。验证当前照片与卡槽、路径的只读映射。切图、换卡、同名文件和文件失效时不得误发。[模拟回放](sender/README.md)已在 ARM64 QEMU 6.1 验证双卡同名选片、默认取消和单图字节一致性，实际回放状态来源待确认。

## 4. 真机验收条件

确认机内运行和无线条件后再联调。逐项记录结果与失败阶段。

- 断开 USB，回放选中真实 24 MP JPEG（至少 13 MB），核对目标设备并明确确认发送。
- iPhone 出现系统 AirDrop 请求。接受后在「照片」中打开原图，核对尺寸及文件完整性。分别记录发现、接受、传输和入库，单独记录字节比对结果。
- 对拒收、取消和超时分别验证停止行为，避免错误重试。退出后核对拍照、回放、原厂 Wi-Fi 和蓝牙恢复情况。
- 只保留脱敏结果。主机投送、模拟接收和回环 HTTP 均不计入真机直发次数。

## 5. 历史交接

[旧版任务与审核记录](https://github.com/xiaonuo719/lumix-nova/blob/1a5f31003b36154135657d4a45318468a0062ef2/PLAN.md)保留原始任务细节。R2 目录归属和 R3 分组提交已完成，R1 的实际覆盖范围见第 2 节。后续按本版第 3、4 节推进。详细实验结果见 [M3](research/m3.md)。
