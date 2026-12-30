# Lumix Nova · S5M2X 原生 AirDrop 续接执行计划（Codex Handoff Plan）

> **项目路径**：`/vol3/1000/Me Pro/WorkSpace/lumix-nova`\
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
   - 系统盘（`/`、`/home/iwly`、`/tmp`）仅 63 GB；大体积源码、内核构建缓存、镜像产物优先放 `/vol3/1000/Me Pro/WorkSpace/` 下项目内 `.tmp/` 或既定缓存目录（已有工具链在 `/home/iwly/.cache/nova-build/`）。
   - 不修改 NAS 系统服务、不用 `sudo`；访问 `/dev/ttyACM0` 沿用既定无特权容器方式：
     ```bash
     docker run --rm --network=none --read-only --cap-drop=ALL --user 1000:20 \
       --device=/dev/ttyACM0 \
       -v "/vol3/1000/Me Pro/WorkSpace/lumix-nova/stage1:/work:ro" \
       --entrypoint python3 jxxghp/moviepilot-v2:latest \
       /work/hj.py <subcmd>
     ```
   - 遵循 WorkSpace 防乱规范：临时产物放项目内 `.tmp/` 或 `artifacts/`，不向 WorkSpace 根目录散落文件。
3. **关键上下文文档（开始任务前先只读核对）**：
   - 总体路线与进度：`README.md`
   - 无线可行性与 Gate 0–2 门禁标准：`research/qca9377-awdl.md`
   - M3 机内条件与实机联机记录：`research/m3.md`
   - 发送端与 QEMU 复测说明：`sender/README.md`、`sender/overlay/README.md`

---

## 用户补充 · VividGate Lite 1.0 的 S5M2X 适配

以 **VividGate Lite 1.0** 为基础（本地客户端标记为 `v1.0-rc1`），保留其使用流程和传图功能。逐项用已有 S5M2X 项目的成果替换 S9 专用实现，缺少对应实现的部分单独开发、验证。Nova 原生 AirDrop 是在此基础上新增的功能。后文 Route B 只指机外伴侣方案。

电脑端连接与临时启动以 VividGate Lite 1.0 原版流程为适配基准。按原版区分首次连接和已有串口的后续会话。S5M2X 资料用于核对机型差异。验收时分别记录连接、机身启动、传图及退出恢复。客户端兼容测试和虚拟机自检只覆盖各自的环节。

| Lite 功能 | S5M2X 替换依据与现状 |
|---|---|
| 电脑连接、临时启动 | [Gordon-shin、doubleloves 和 CamTop 的记录](research/m3.md#首次连接与运行证据更正)可用于核对连接条件及运行前提。只读联机已验证，机身程序启动待验。 |
| 机身菜单与进度显示 | Lumix-Core 仅作为图层参考。模拟器中已验证进度显示，尚未替代 S9 机身菜单。 |
| 回放选片与文件读取 | sender 已实现文件与 DCIM 选片。尚缺本机回放当前照片与文件路径的对应关系。 |
| 热点传图与实况照片 | [双卡传图实验版](sender/cmd/nova-lite/README.md)已在回环环境验证原版客户端、双卡目录、SSE 刷新和三种合成实况配对。机身启动、真实拍摄记录、热点访问与 iPhone 入库仍待验证。 |
| 新增原生 AirDrop | 复用 Nova 的发送端和 BLE 模块。模拟传图已通过，机身无线能力待实测。 |

按[现有兼容性记录](research/m3.md#vividgate-lite-版本复核)，Lite 针对 DC-S9 2.1。当前已验证 S5M2X 的 USB 串口只读通信，尚未验证 Lite 能在本机启动。保留机型与固件匹配检查，遵守第 0 节，允许程序在易失性内存中运行，HJ 诊断保持只读。不得将 S9 专用程序下发到本机。

### S5M2X 同机型项目索引

核对固件内容和 Linux 用户空间时，先查以下已有记录。区分社区解包报告、本地文件和本机实测。

- [Gordon-shin/lumix-s5m2x-research · docs/128-program结构与rootfs分析.md](https://github.com/Gordon-shin/lumix-s5m2x-research/blob/main/docs/128-program结构与rootfs分析.md) 涉及固件 program 结构、根文件系统和原厂模块清单。见[本地摘记](research/airdrop.md)和[证据索引](research/qca9377-awdl.md)。
- [doubleloves/lumix-s5m2x-research](https://github.com/doubleloves/lumix-s5m2x-research) 涉及同机型探针、CamTop、Lumix-Core 和 OpenHarmony。各自的机身实测及模拟验证范围见 [M3 记录](research/m3.md)。
- [1RHorizon/lumix-s5m2x-ai-af](https://github.com/1RHorizon/lumix-s5m2x-ai-af) 涉及对焦模型，参考范围见[本地记录](research/airdrop.md)。

## 1. 上下文断点还原：已完成 vs 中断位置

### 已完成并通过核验（Phase 1 · DONE）

| 模块 | 已交付产物 | 验证状态 |
|---|---|---|
| **无线与协议可行性调研** | `research/qca9377-awdl.md` | ✅ 已与 `m3/out/.config`、`stage1/kallsyms.txt`（72,706 符号）、4.19.124/6.6 源码交叉核验 |
| **只读机内环境检测工具** | `sender/cmd/nova-check/`、`dist/nova-check-{arm64,amd64}` | ✅ 静态 stripped AArch64 ELF64，`go test` + `qemu-aarch64` 通过 |
| **发送端 Linux 侧加固** | `sender/{main,progress,radio,radio_linux,radio_other,controls}.go`、`dist/nova-send-{arm64,amd64}` | ✅ `-quick` 优雅 SIGTERM、stderr 诊断保留、`Pdeathsig`、12s 退场宽限、`go test -race` + QEMU 4.19/6.1 通过 |
| **图层与按键模式原型** | `sender/overlay/`、`dist/nova-send-0.4-keys-linux-arm64.tar.gz` | ✅ 模拟器三插件注册、按键选片与进度联调通过 |
| **HJ Shell 只读诊断工具** | `stage1/hj.py`、`stage1/test_hj.py`、`stage1/wifi_watch.py` | ✅ 8/8 离线单测通过；已抓到无 Wi-Fi 状态真机 `status` 快照（14 模块、`wlan.ko`/`sdhci_milbeaut.ko` 未加载、BT 栈 `bt`/`btproperty`/`wcnssfilter` 在运行） |

### 最新交接状态（优先于下方历史审核记录）

- A2、B1–B3 和 C1 的实验结果见 [M3](research/m3.md)。Lite 当前完成回环验证，目录归属见 Phase E。
- [R1 工具](radio-gate/README.md)覆盖只读能力、驱动切换和回滚预演、被动统计与离线 pcap 复核。主动发射未实现，硬件应答需要独立复核。未在相机执行驱动切换。Gate 0b/1a/1b 没有完成实测，尚不能进入 Phase D 或判定 NO-GO。
- R2 文档已统一。R3 的分组提交与检查结果以本地 git log 和回归输出为准。第 4、5 节保留原审核时点及验收要求。

---

## 2. 总体阶段路线与决策门禁（Go / No-Go）

```text
Phase A（立即执行 · 仓库整理 + Wi-Fi 真机只读摸底）
   ├── T1: Git 工作区基线整理与测试回归
   └── T2: 实机 Wi-Fi 开启态只读快照（Gate 0a 前置情报）
          │
          ▼
Phase B（可并行研发 · 不依赖相机硬件写操作）
   ├── T3: /dev/ttyUSI0 原始 HCI BLE 唤醒模块（零 BlueZ/D-Bus，含 repulse + hold）
   ├── T4: owly ARM64 嵌入式补丁包（2 槽流式分块上传、慢链路容错、单会话证书钉扎）
   └── T5: sender/ 单会话集成、BLE/无线解耦接口与机身回放选片抽象层
          │
          ▼
Phase C（核心 Go / No-Go 门禁 · 决定 QCA9377 能否原生跑 AWDL）
   ├── T6: 编译 4.19.124 兼容的 backports ath10k_sdio（对齐 vermagic 与 CRC）
   ├── T7: 准备 Gate 0b / Gate 1a / Gate 1b 易失性实测工具包与外部抓包验证脚本
   └── [DECISION GATE]
         ├── PASS（四项射频全通：Monitor RX + Action TX + Data TX + HW ACK）
         │     └──► Phase D: M3 机内端到端联调（Gate 2：BLE + AWDL + 图层 + 退场恢复）
         └── FAIL（QCA9377 HL 固件静默丢包 / 无法注入 / 原厂 FW 也不支持）
               └──► Phase E（Route B 兜底实用化）：兼容 VividGate :8989 协议的机外/热点传图 + 24MP 实况封装服务
```

---

## 3. 详细任务拆解（可直接逐项派发给 Codex）

### Phase A：基线收口与真机 Wi-Fi 只读侦察（优先级 P0）

#### Task A1 · 工作区 Git 基线整理与全量回归自检
- **目标**：核对当前 git 脏工作区，确认所有 Phase 1 测试可复现通过，形成清晰的基线（不主动 `git push`）。
- **涉及范围**：全仓只读检查 + `git status` / `git diff` 梳理。
- **执行步骤**：
  1. 运行全部离线测试与校验：
     - `source ~/.cache/nova-build/env && make -C sender test`
     - `go test -race -count=1 ./...`（在 `sender/` 下）
     - `python3 -B -m unittest discover -s stage1 -p "test_*.py" -v`
     - `sha256sum -c dist/SHA256SUMS dist/nova-check.sha256`
  2. 检查 `git status`，将合理清理与 Phase 1 成果整理为清晰的本地 commit（或按用户要求先列出变更清单确认后再 commit）；确保 `.gitignore` 忽略 `.tmp/`、临时快照原始文件等。
- **验收标准**：上述 4 组校验全部 0 报错通过，工作区状态清晰可追踪。

#### Task A2 · 真机 Wi-Fi 开启态只读侦察（Gate 0a 核心情报）
- **目标**：在相机开启 Wi-Fi 后，通过只读 `stage1/wifi_watch.py` / `stage1/hj.py` 捕获 `wlan.ko`、`sdhci_milbeaut.ko`、`mmc0`/SDIO 及 `WLAN.TF` 固件加载日志，补齐 Gate 0a 实机证据。
- **前置条件**：`/dev/ttyACM0`（`04da:fffe`）在线，用户配合在相机端触发 Wi-Fi 开启（若服务模式下无法直接开 Wi-Fi，如实记录并区分）。
- **涉及范围**：`stage1/wifi_watch.py`、`stage1/wifi-recon-snapshot.json`、`research/m3.md`、`research/qca9377-awdl.md`。
- **执行步骤**：
  1. 检查 `/dev/ttyACM0` 存在且可被容器访问；先跑一次单次 `hj.py status --json /work/kallsyms.txt` 确认当前状态。
  2. 运行 `WATCH_TOTAL_S=180 python3 stage1/wifi_watch.py` 监听并生成脱敏后的 `stage1/wifi-recon-snapshot.json`。
  3. 从快照提取关键字段：
     - `wlan` / `sdhci_milbeaut` 模块是否加载及其 `core_size` / `text_size`；
     - `dmesg` 中的 `mmc0` / SDIO VID:PID / `WLAN.TF` 固件版本号 / `qca` / `hostapd` / `wpa_supplicant` 行；
     - 新增用户态进程（如 `hostapd` / `wpa_supplicant` / `udhcpd`）及 `bt`/`wcnssfilter` 变化。
  4. 将实测结论追加记录至 `research/m3.md` 与 `research/qca9377-awdl.md` 的 Gate 0a 栏位。
- **安全红线**：严格只读，只发 `version`/`dq`，绝不写 RAM/NAND；输出文件必须经过 `sanitize_obj` 脱敏。
- **验收标准**：产出脱敏的 `stage1/wifi-recon-snapshot.json`，并在 `research/m3.md` 明确记录“服务模式下开启 Wi-Fi 是否加载 `wlan.ko` 及观测到的确切固件/驱动版本”。

---

### Phase B：不依赖真机写操作的无线与协议栈核心研发（优先级 P1，可并行）

#### Task B1 · `/dev/ttyUSI0` 独立用户态 BLE Continuity `0x004C` 唤醒器
- **目标**：实现零 BlueZ、零 D-Bus、零内核改动的 ARM64 静态可执行工具/库，通过 UART H4（含极简 QCA IBS `0xFD`/`0xFC` 唤醒）直接向 QCA Rome 蓝牙控制器发送 Apple AirDrop `0x004C` TLV `0x05` 广播。
- **设计依据**：`research/qca9377-awdl.md` 第 (c) 节（避开 4.19.124 `hci_qca.c` NULL 解引用与 `btqca.c` 命名陷阱）。
- **涉及范围**：新建 `sender/ble/`（Go 包）及独立 CLI `sender/cmd/nova-ble-wake/`，构建 `dist/nova-ble-wake-{arm64,amd64}`。
- **功能要求**：
  1. **载荷编码**：支持 Apple Continuity `0x004C` TLV `0x05` **v3**（主选，含 3B 随机 tag）与 **v1**（兼容回退），总长 27 字节（≤ 31 B，兼容传统 BLE 广播）。
  2. **标准 HCI 序列**：`0x200A`（停广播）→ `0x2005`（设 6B NRPA 随机地址）→ `0x2006`（设参数：100 ms 间隔，`ADV_IND` 默认 + `ADV_NONCONN_IND` 可选）→ `0x2008`（写载荷）→ `0x200A`（启广播）。
  3. **QCA IBS 支持**：支持可选 `--ibs`（发 `0xFD` 等 `0xFC` 唤醒、收到 `0xFE` 睡眠指示时正确处理，避免帧失步）与可配置波特率/硬件流控（`CRTSCTS`，默认 3000000 / 115200 可选）。
  4. **共存状态机**：实现 `repulse`（8 s 未发现则 `0x200A [0x00]` 静默 2.5 s、轮换 NRPA 与 tag 后重新广播，最多 2 次）与 `hold`（收到暂停信号/指令后立即停广播，释放 2.4 GHz / 单天线给 Wi-Fi 上传）；退出/SIGTERM 时保证下发 `0x200A [0x00]` 关闭广播并恢复串口 termios。
- **验收标准**：
  - 完整单元测试覆盖 H4 帧编解码、IBS 字节过滤与唤醒超时、v3/v1 载荷逐字节核对、NRPA 高两位 `00` 校验、`repulse`/`hold` 状态机时序，以及伪终端（pty）模拟控制器端到端收发测试；
  - `go test -race ./...` 全部通过；
  - 构建静态 stripped AArch64 二进制 `dist/nova-ble-wake-arm64` 并在 `qemu-aarch64` 下验证 `--help` 与 `--dry-run`。

#### Task B2 · `owly` 嵌入式 ARM64 补丁集与交叉构建升级
- **目标**：在保留 `t4t5/owly`（MIT）为核心的基础上，以 MIT 洁净方式打补丁解决 S5M2X（160 MiB RAM + 单天线慢链路 + 无 D-Bus/Avahi）的 4 个硬伤，并升级 `sender/integration/build-arm.sh`。
- **设计依据**：`research/qca9377-awdl.md` 第 (d) 节与 `board.jsonl` #6 审计结论。
- **涉及范围**：`sender/integration/patches/`（按编号拆分 patch）、`sender/integration/build-arm.sh`、`dist/arm64/{owly,owlyd}`、`sender/README.md`。
- **补丁拆解（按优先级逐个提交与验证）**：
  1. **Patch 01 · 流式有界分块上传（最关键，防 160 MiB OOM）**：去掉 `/Ask` 前在 `/tmp` 生成整包 `tempfile()` 的实现，改为 2 槽位（每槽 128 KiB）流式 `cpio -> DVZip` + `Transfer-Encoding: chunked` + 真实 `TotalBytes`，写入 >80 ms 减半块长、连续 4 次 ≤10 ms 恢复。
  2. **Patch 02 · 慢链路与回执超时容错**：写缓冲提至 64 KiB，放宽单次写超时与 `AwaitingResult` 回执等待（动态 `max(30s, upload_elapsed / 5)` 上限 120 s），正确消费 `HTTP/1.1 100 Continue`，在 `/Ask` 阶段可选附带 ≤96 KiB JPEG `FileIcon`。
  3. **Patch 03 · 嵌入式独立 mDNS 与无 BlueZ 开关**：确保启用内嵌 `mdns`（大文件上传时查询降频至 2 s），暴露 `--no-ble` 以便由 Task B1 的 `/dev/ttyUSI0` 唤醒器接管，避免无 D-Bus 时报错或静默异常。
  4. **Patch 04 · 明确区分拒收与瞬时错误退出码**：区分 `401/403` 用户拒收 vs `408/504`/超时/EOF，输出结构化 JSON 错误原因给 `nova-send`。
- **验收标准**：
  - `bash sender/integration/build-arm.sh` 可无人工干预重现静态 musl ARM64 `owly`；
  - 在 QEMU 4.19 / 6.1 隔离虚拟机下（**将 QEMU 内存收紧至 160 MiB 模拟真实 S5M2X**），用 ≥20 MB 合成 JPEG 跑通 `vm.sh` / `vm419.sh` 且 `/tmp` 峰值占用 < 2 MiB，收发文件逐字节一致；
  - `decline.sh` 拒收测试与 `quick.sh` 均通过。

#### Task B3 · `sender/` 嵌入式适配：BLE 协同、单会话状态机与机身输入抽象
- **目标**：让 `nova-send` 适配嵌入式机内运行形态，打通 `nova-ble-wake`（Task B1）与增强版 `owly`（Task B2），并为未来机身按键/回放文件来源预留清晰接口。
- **涉及范围**：`sender/`（`main.go`、`controls.go`、`picker.go`、`radio.go`、`progress.go`、新增接口与单测）、`dist/nova-send-*`。
- **具体改动**：
  1. **BLE 唤醒协同**：新增 `-ble-mode=auto|bluez|uart|off` 与 `-ble-uart=/dev/ttyUSI0` 参数；在 `uart` 模式下调用 Task B1 模块，在搜索阶段触发 `repulse`，收到 `accepted` 进入传输后立刻发 `hold` 暂停 BLE 广播，会话结束时释放。
  2. **无线退场策略抽象**：把 `radio.go` 中的无线启停抽成 `RadioController` 接口（保留现有 `owly radio up` 实现用于桌面/NAS Linux，预留 `camera` 实现供 Phase C/D 接入）。
  3. **错误分类与诊断对齐**：对接 Task B2 的区分退出码/JSON 错误，避免把超时误报为“对方拒收”；在 `AwaitingResult` 阶段合理延展 idle timeout。
  4. **回放选片来源接口**：在 `picker.go` 中抽离 `PhotoSource` 接口（保留现有 `-dcim` 扫描实现，预留 `psm/cam.fcgi` 或单文件直接传入实现）。
- **验收标准**：
  - `make -C sender test build` 与 `go test -race -count=1 ./...` 全部通过；
  - `vm.sh`（含 `NOVA_OVERLAY=1`）在 QEMU ARM64 下通过，且原有 `-dcim` / `-keys` / `-quick` / `-status` 全部向后兼容。

---

### Phase C：QCA9377-3 SDIO AWDL 驱动构建与 Go/No-Go 门禁（优先级 P1，决定路线 A 生死）

#### Task C1 · 交叉编译 4.19.124 兼容的 `backports` `ath10k_sdio` 模块包
- **目标**：在不改动原厂内核镜像的前提下，针对松下 Linux `4.19.124`（`vermagic="4.19.124 SMP mod_unload modversions aarch64"`，保留 `CONFIG_NL80211_TESTMODE=y`）构建可易失加载到 `/tmp` 的现代 `ath10k_sdio` 模块栈。
- **前置参考**：本地松下内核树 `/home/iwly/.cache/nova-build/m3/linux-4.19.124`、解析配置 `/home/iwly/.cache/nova-build/m3/out/.config`、`stage1/kallsyms.txt`（含 `__kcrctab` 符号 CRC）。
- **涉及范围**：新建 `radio-kmod/`（构建脚本、Kconfig 补丁、版本锁定文件与说明，编译中间文件放 `.tmp/radio-kmod/`，不入 git）。
- **执行步骤**：
  1. 选定兼容 4.19 内核的 `backports` 版本（如 `backports-5.15.x` 或 `backports-6.1.x`），配置启用 `CFG80211`、`MAC80211`、`ATH_COMMON`、`ATH10K`、`ATH10K_SDIO`，并核对 `NL80211_TESTMODE` 与 `MODVERSIONS` 设置。
  2. 基于松下 4.19.124 源码树生成 `Module.symvers`，交叉编译产出 `compat.ko`、`cfg80211.ko`、`mac80211.ko`、`ath.ko`、`ath10k_core.ko`、`ath10k_sdio.ko`。
  3. 用 `modinfo` 和 `scripts/mod/modpost` 逐一核验每个 `.ko` 的 `vermagic` 为 `4.19.124 SMP mod_unload modversions aarch64`，且所有未定义符号均存在于原厂 `stage1/kallsyms.txt` + 模块间依赖中（0 悬空符号）。
  4. 整理候选 QCA9377 SDIO 固件清单（`firmware-sdio-5.bin` 含社区报告支持 rawmode/monitor 的版本 + `board-2.bin`）及其 SHA-256 校验脚本（放 `.tmp/` 下载，不把闭源固件提交到 git）。
- **验收标准**：
  - 6 个 `.ko` 全部编译通过，`modinfo` `vermagic` 100% 匹配，符号依赖闭环；
  - 提供一键打包到 `/tmp/nova-kmod.tar.gz` 的脚本及回滚脚本（卸载顺序 `ath10k_sdio -> ath10k_core -> ath -> mac80211 -> cfg80211 -> compat`，恢复原厂模块）。

#### Task C2 · Gate 0b / Gate 1a / Gate 1b 易失性射频验证套件
- **目标**：编写一套零写闪存、可直接在相机内存（或先在 NAS Linux 网卡自测）执行的 Gate 0b/1b 探测与外部空口抓包验证脚本，用客观抓包结果对 QCA9377-3 AWDL 做出 **GO / NO-GO** 裁决。
- **涉及范围**：新建 `radio-gate/`（`probe_nl80211.py` 或静态 ARM64 Go 工具、`rf_oracle_capture.sh`、`run_gate1.sh`、`README.md`）。
- **验证项（严格对齐 `research/qca9377-awdl.md` 四项准入）**：
  1. **Gate 0b（原厂 `wlan.ko`）**：只读 `iw phy` 能力枚举 + `NL80211_CMD_FRAME` 试发 `00:17:f2` PSF Action 帧与 `0x0088` QoS Data 帧（信道 6 / 44 / 149）。
  2. **Gate 1a（`ath10k_sdio` 内存装载）**：从 `/tmp` 加载 Task C1 产物（分别测 `rawmode=0` 与 `rawmode=1`），检查 `mmc0` 绑定、`wlan0` 创建、无 kernel oops，且卸载后能恢复原厂 `wlan.ko`。
  3. **Gate 1b（四项空口实测，需外部抓包机配合）**：
     - Monitor RX：能否捕获 iPhone 开 AirDrop 后的 `00:17:f2` PSF/MIF；
     - Action TX：注入 `00:17:f2` PSF，外部抓包机确认上空口；
     - Data TX：注入无关联 `0x0088` QoS Data，外部抓包机确认上空口；
     - HW ACK：IBSS（BSSID `00:25:00:ff:94:73`）或隐藏 AP 下，确认对端单播发往本机 AWDL MAC 收到网卡硬件 802.11 ACK。
- **Go / No-Go 裁决规则**：
  - **GO**：四项全部通过 → 进入 **Phase D**；
  - **NO-GO（`FALSE_GOAL`）**：若 `ath10k_sdio` 遍历候选 `firmware-sdio-5.bin` 仍静默 0 收包或无法注入，且原厂 `WLAN.TF` 亦拒绝原始帧 → **立即止损**，停止在 QCA9377 原生 AWDL 上继续投入，全面转入 **Phase E（Route B）**。

---

### Phase D：机内端到端联调（仅当 Phase C 为 GO 且取得 S5M2X 2.7 临时执行入口时启动）

#### Task D1 · 正常模式下回放当前 JPEG 文件名定位（只读）
- **前提**：已具备正常拍摄/回放模式下的只读内存/本地接口访问条件。
- **目标**：验证优先路径（查询机内 `psm` / `cam.fcgi` 的 `/media/gallery/info`、`/flow/playback/position`）或备选路径（`page_id == 0x3001` 下切图做只读 RAM diff），确定获取“当前回放画面对应 JPEG 绝对路径”的稳定方法。

#### Task D2 · Gate 2 真机端到端直发与退场验收
- **目标**：断开 USB，在相机回放选中真实 24MP JPEG（≥13 MB），通过 `/dev/ttyUSI0` BLE 唤醒 + `awdl0` + 增强版 `owly` + `nova-send` + `overlay` 图层，直发实体 iPhone 并入库「照片」，退出后相机拍照/回放/原厂 Wi-Fi 与 BT 完全恢复正常。

---

### Phase E：Route B 兜底实用化方案（若 Phase C 判定 NO-GO，或希望同步获得立即可用工具链）

#### Task E1 · 兼容 VividGate `:8989` 协议的 NAS / Linux 伴侣服务端 + 24MP 实况封装
- **目标**：在等待或放弃 QCA9377 原生 AWDL 时，基于现有 MIT 组件 `dist/vg/client.py` 与 `sender/`，在 NAS / 随身 Linux 设备实现零重编码 Apple Live Photo 封装与 `:8989` HTTP+SSE 传图服务，并可桥接现有已验证的 NAS → iPhone 原生 AirDrop（M1 链路）。
- **涉及范围**：[VividGate Lite 1.0 机内/回环适配实验版](sender/cmd/nova-lite/README.md)位于 `sender/cmd/nova-lite`，集成测试位于 `sender/integration/lite-*`。它与 `sender/` 主线 AirDrop 发送端共仓共用 Go 构建链。目前只监听回环地址。后续若开发独立机外 NAS 伴侣守护进程，再新建 `companion/`。
- **验收标准**：通过 `dist/vg/client.py`（或 HTTP+SSE 测试脚本）完成 24MP JPEG + 实况视频封装与传图端到端验证，附带单测与使用文档。

---

## 4. 建议交给 Codex 的分批派发顺序

为了避免单次任务上下文过大或偏航，按以下顺序逐批推进（状态截至 2026-12-31 02:55 审核）：

1. **第一批（Phase A）**：Task A2 ✅ 已完成并通过复核；**Task A1 ⚠️ 待收口**（测试已通过，但尚未做本地 Git 分组提交，见第 5 节 R3）。
2. **第二批（Phase B）**：Task B1 ✅、Task B2 ✅、Task B3 ✅ 全部完成并通过复测（含 160 MiB RAM / 1.5 MiB `/tmp` QEMU 4.19 & 6.1 压测）。
3. **第三批（Phase C）**：Task C1 ✅ 已完成并通过 8,028 导出符号 CRC + 818 导入版本校验；**Task C2 ❌ 仅完成离线汇总器，须补齐真实可执行探测/抓包/回滚脚本（见第 5 节 R1）**。
4. **用户补充（VividGate Lite 1.0 适配）**：`sender/cmd/nova-lite` 单图/双卡/SSE/合成实况配对与 160 MiB QEMU 自检 ✅ 已完成；须明确目录归属并同步文档（见第 5 节 R2）。
5. **当前立即执行批次**：先完成第 5 节 **R1 → R2 → R3** 收口，再推进真机入口核验与 Gate 1b 空口裁决（GO → Phase D；NO-GO → Phase E）。

---

## 5. 2026-12-31 02:55 审核结论与下一批收口任务（Codex 立即执行）

> 复核命令已全部实跑通过：`go test -race -count=1 ./...`（`sender` 全包）、`unittest discover`（`stage1` 9/9、`radio-gate` 2/2）、`dist` 全部 SHA-256、`python3 -B radio-kmod/audit.py`（8,028 导出 CRC + 6 模块 `vermagic` + 818 导入校验）。以下 3 项为本次审核识别出的缺口与收口项，请 Codex 按序补齐。

### Task R1 · 补完 Task C2 的真实 Gate 0b / 1a / 1b 可执行脚本（P0）
- **现状缺口**：当前 `radio-gate/` 仅有 35 行的离线计数汇总器 `evidence.py`，缺少真正可上机执行或供外部监听机使用的 Gate 0b/1a/1b 工具链。
- **涉及范围**：`radio-gate/`（保留并兼容现有 `evidence.py` 与 `test_evidence.py`）。
- **必须补齐的产物**：
  1. **`radio-gate/probe_nl80211.py`（或静态 ARM64 Go 工具）**：支持 `--mode list`（只读枚举 `iw phy`/nl80211 接口模式与信道限制，支持 `--dry-run`/离线样例单测）与 `--mode action|data --iface <if> --freqs 2437,5220,5745`（Gate 0b 试发 Apple `00:17:f2` PSF Action 与无关联 `0x0088` QoS Data，默认不自动发包，必须显式传 `--tx-confirm`）。
  2. **`radio-gate/run_gate1.sh`**：面向 `/tmp/nova-kmod.tar.gz` 的**易失性**加载、探测与一键回滚脚本：
     - 支持 `--dry-run`（在宿主机无硬件环境校验命令序列与模块装卸顺序）；
     - 显式固化卸载/恢复顺序（`ath10k_sdio -> ath10k_core -> ath -> mac80211 -> cfg80211 -> compat` 并恢复原厂模块），配备 `trap` 异常回滚保护，绝不写 `/lib/modules` 或任何持久分区；
     - 支持切换 `rawmode=0` / `rawmode=1` 并输出供 `evidence.py` 消费的脱敏 JSONL 模板。
  3. **`radio-gate/rf_oracle_capture.sh`**：外部抓包监听机（Linux `tcpdump`/`tshark` + monitor 接口）辅助脚本，按信道 6/44/149 过滤 `00:17:f2` Vendor Action、`00:25:00:ff:94:73` BSSID QoS Data 与单播 ACK，输出脱敏统计 JSONL（不包含真实 MAC 或载荷原文），支持从 `.pcap` 样本离线复测。
  4. **单测与文档**：更新 `radio-gate/README.md` 与 `radio-gate/test_evidence.py`（新增 `--dry-run`、帧构造与离线过滤单测）。
- **验收标准**：
  - `python3 -B -m unittest discover -s radio-gate -p "test_*.py" -v` 全通过；
  - `bash -n radio-gate/run_gate1.sh radio-gate/rf_oracle_capture.sh` 语法无误且 `--dry-run` 退出码为 0。

### Task R2 · 明确 `nova-lite` 目录归属与文档边界（P1）
- **现状问题**：`sender/cmd/nova-lite` 与 `sender/integration/lite-*.{py,sh}` 实现了用户补充的 VividGate Lite 1.0 S5M2X 适配，但文档中部分位置仍写 `companion/`，边界略显混乱。
- **执行要求**：
  1. **保留现有代码位置**（继续放在 `sender/cmd/nova-lite` 与 `sender/integration/lite-*`，避免无谓搬迁破坏现有 Makefile 与测试）；
  2. 在 `README.md`、`PLAN.md`（Route B 章节）及 `sender/README.md` 中统一说明：`sender/cmd/nova-lite` 对应「VividGate Lite 1.0 机内/回环适配实验版」，与 `sender/` 主线 AirDrop 发送端共仓共用构建链，后续若扩展独立机外 NAS 伴侣守护进程再新建 `companion/`。
- **验收标准**：`README.md`、`PLAN.md`、`sender/README.md` 对目录结构的描述一致，无失效相对链接。

### Task R3 · 完成 Task A1 的 Git 分组提交与临时目录清理（P0，最后执行）
- **现状问题**：工作区存在大量未提交改动（旧文件删除 + Phase 1/A/B/C + Lite 1.0 适配），且 `.tmp/` 下残留 `validate.*`、`verified-lite.*` 等一次性临时校验目录。
- **执行步骤**：
  1. 先清理 `.tmp/validate.*` 与 `.tmp/verified-lite.*` 等一次性校验输出目录（保留 `.tmp/radio-kmod/` 与 `.tmp/upstream/` 缓存，不触碰 `dist/` 和源码），确认 `.gitignore` 已忽略 `.tmp/`。
  2. 跑完最终全量回归：
     - `source ~/.cache/nova-build/env && (cd sender && go test -race -count=1 ./... && go vet ./...)`
     - `python3 -B -m unittest discover -s stage1 -p "test_*.py" -v`
     - `python3 -B -m unittest discover -s radio-gate -p "test_*.py" -v`
     - `(cd dist && sha256sum -c SHA256SUMS nova-check.sha256 nova-ble.sha256 delivery.sha256 nova-lite.sha256 nova-lite-dual.sha256)`
     - `python3 -B radio-kmod/audit.py`
  3. **按主题拆分为清晰的本地 commit（严禁 `git push`）**：
     - Commit 1：清理早期废弃原型文件与更新 `.gitignore`；
     - Commit 2：`stage1/` 只读诊断与 Gate 0a Wi-Fi 开启态快照 + `research/` 调研与 `PLAN.md`；
     - Commit 3：`sender/` AirDrop 主线（BLE 唤醒器、Owly 嵌入式补丁、`nova-check`、`nova-send`、`overlay`）与 `radio-kmod/`、`radio-gate/`；
     - Commit 4：`sender/cmd/nova-lite` VividGate Lite 1.0 双卡与实况配对实验版。
- **验收标准**：`git status` 干净（无未跟踪源码或遗留脏文件），`git log -n 5 --stat` 清晰可追溯，未执行 `git push`。
