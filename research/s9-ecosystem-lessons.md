# 同平台开源生态调研与可吸收工程经验（2026-12-31）

本文档记录对三个松下 LUMIX 社区开源仓库的只读调研结论，并对照 [PLAN.md](../PLAN.md) 与当前代码架构，从**工程架构、交互体验、配置管理、离线仿真测试**四个维度提炼可直接吸收到 `lumix-nova`（目标机型：国行 DC-S5M2X / `MC8223X` / 固件 `0274`）的工程实践。

> **安全与许可边界**：
> - 三个仓库均面向 **DC-S9（`MC8259` / FW `0210`）**，其核心载荷运行于 **Core 0–2 RTOS 裸机态**（其中 `latent-venus` 的 State 8 底座需一次性写 Flash，**与本项目严禁写 NAND/EEPROM/Flash/刷机的红线冲突，不采用**）。
> - `lumix-nova` 坚持 **纯 RAM / tmpfs 易失性运行**，且 AirDrop 发送栈运行在 **Core 3 Linux `4.19.124` 用户态**。
> - 本文仅做公开文档与工程思路参考，**未拷贝或链接**任何 GPLv3（`hesperus-emulator`）或 MITNC（`lumix-s9-hdr`）源码。

---

## 1. 三个目标仓库架构速览

| 仓库 | 许可与语言 | 核心机制与工程亮点 | 对 `lumix-nova` 的定位 |
|---|---|---|---|
| **[latteye/lumix-s9-hdr](https://github.com/latteye/lumix-s9-hdr)** | MITNC-1.0 / C11 + Zig freestanding | SD 卡三文件分离（`S9AUTO.BIN` 引导 + `S9HDR.DAT` 载荷 + `S9HDR.CFG` 纯文本配置，另自动输出 `S9HDR.TXT` 诊断日志）；6 处固件指令锚点预检 + `FNV-1a32` 校验 + 热升级先解挂再重载；`删除+Q` 组合键唤醒 + 半按快门退出；`s9_hdr_osd_render_hud_only` 脏矩形局部刷新（约 130× 降帧缓冲流量）；基于 Unicorn Engine 的 ARM64 硬件写陷阱离线测试。 | **高参考价值**：配置分离、诊断日志、交互安全默认值、OSD 局部刷新、Unicorn 离线门禁可直接吸收。 |
| **[wlxz-v/latent-venus](https://github.com/wlxz-v/latent-venus)** | 见原仓 / Python + AArch64 ASM | State 8 持久化底座 + SD 卡自启包规范（`S9AUTO.BIN` 体限 `≤2016 B`、热重启零 I/O 守卫、DMA `dc civac` + I-cache 维护）；5 栏 OSD 与按键吞键契约（`91_OSD与按键接口契约.md`）；**属性全量存档 → 修改 → 收尾逐字节复原核对**；冷启轮转黑匣子日志（`S9LOG.BIN` / `S9LOG_PREV.BIN`）；共享位点互斥 `fail-closed`。 | **高参考价值**：启动锚点/幂等/Cache 维护纪律、退出全量复原核对、黑匣子日志与打包规范可吸收；**不采用 Flash 底座**。 |
| **[hesperus-project/hesperus-emulator](https://github.com/hesperus-project/hesperus-emulator)** | GPL-3.0-or-later / Rust | 4 核硬件级 DC-S9 仿真器（Core 0–2 RTOS + Core 3 U-Boot/Linux 4.19 + GC355 OpenVG + DISP1 LCD + SD FAT32 镜像 + 按键/拨轮/电源杆 + `--save-state/--load-state` 快照）。目前 Phase 4 完成 / Phase 5 起步，**Wi-Fi / 蓝牙 / USB 属于未实现的 Phase 6**。 | **仅作只读架构参考**：不建模 S5M2X `0274` 且无无线外设，不替代本项目现有的 QEMU 4.19 + `mac80211_hwsim` 路线；其 `docs/hardware.md` 可作同代 Venus Engine 资料参考。 |

---

## 2. 四维度可吸收改进方案

### 2.1 工程架构（启动安全、幂等与退场恢复）

对照 [ram-inject-20261231.md](ram-inject-20261231.md) 已跑通的 CPU3 `dfs` 进程 `GOT[select]` 注入与 [PLAN.md](../PLAN.md) 中“独立运行、正常退出、原厂功能恢复”的首要缺口：

1. **多锚点预检 + 零写入中止 + 载荷校验**（借鉴 `lumix-s9-hdr` `build_sd_pack.py` & `latent-venus` `S9AUTO` v3）
   - 写入 `GOT[select]` 前，除校验 `dfs` 进程身份与版本外，同步核验多处只读指令锚点及 `GOT[select]` 合法地址区间；任一不符立即 0 字节写入中止。
   - 下发至 `/tmp` tmpfs 的二进制（`nova-send`、`owly` 等）启动前做 `SHA-256` / `FNV-1a32` 校验，不符即清理并还原 `GOT[select]`。
2. **一次性触发 / 热重入幂等守卫**（借鉴 `warm_upgrade_unhook` & `S9AUTO` v3 热重启零 I/O 守卫）
   - 实机观察到 `dfs` 空闲时每 1–3 分钟会连续触发 5–9 次 `select`。RAM 桩应引入状态槽（如 `0=未触发 → 1=已派发 → 2=已还原`），首次派发后立即将 `GOT[select]` 还原为原 libc 地址并完成 `dc cvau / ic ivau / dsb ish / isb` 维护，防止反复拉起子进程。
3. **“全量存档 → 修改 → 退出逐项复原核对”退场纪律**（借鉴 `latent-venus` `91_OSD与按键接口契约.md` §2.4）
   - 接管无线/蓝牙/串口（`-radio`、`wlan`、`btproperty`、UART termios）前记录完整初始状态快照；正常退出或异常中断时按逆序恢复并回读核验，确认拍照、回放、原厂 Wi-Fi 与蓝牙均回到基线。
4. **脱 USB 黑匣子诊断日志**（借鉴 `S9LOG.BIN / S9LOG_PREV.BIN` & `S9HDR.TXT`）
   - 断 USB 脱离串口后，在 `/tmp/nova/`（已核验的 tmpfs）保留当前会话与上一会话的脱敏结构化日志，记录状态机迁移（`search → select → request → accepted → complete/error`）、分段耗时与退场核验结果，严禁记录 MAC、SSID、序列号或照片路径。

### 2.2 交互体验（防误触、组合键唤醒与局部刷新）

对照 [sender/controls.go](../sender/controls.go) 与 [sender/overlay/nova.c](../sender/overlay/nova.c)：

1. **组合键唤醒 + 半按快门无条件取消**（借鉴 `lumix-s9-hdr` `删除+Q` / `latent-venus` `BACK+Q`）
   - 回放态触发 AirDrop 避免占用单键，优先采用组合键触发且支持配置切换；在搜索、选机、确认界面中将**半按快门**映射为无条件 `back`（默认安全取消）。
2. **OSD 脏矩形局部刷新与自动退场**（借鉴 `s9_hdr_osd_render_hud_only`）
   - 传输进度仅刷新小范围 HUD 脏区而非整屏 `960×640` 帧缓冲，大幅降低内存带宽与 Cache 刷新开销；传输终态展示数秒后自动关闭叠加层并归还原厂图层。
3. **精细化终态区分与冲突场景 `fail-closed`**（借鉴 `S9_HDR_CLEAN_WARN` & Profile 互斥预检）
   - 区分“文件已发送但无线恢复异常（需提醒检查 Wi-Fi）”与普通失败；在录像中、USB Tether 联机（已证实与 Wi-Fi/BT 互斥）或正在写卡时 `fail-closed` 拒绝启动传输。

### 2.3 配置管理（纯文本可读配置与统一构建清单）

1. **纯文本 `KEY=VALUE` 配置 + 保守默认 + 自检模式开关**（借鉴 `S9HDR.CFG`）
   - 在运行目录（`/tmp/nova/nova.cfg`）支持极简只读文本配置：通过 `MODE=CHECK | SEND` 统一只读自检（`nova-check`）与发送入口；集中管理 `BLE_MODE`、`DISCOVER_SEC`、`TIMEOUT_SEC`、`QUICK`、`WAKE_KEY`，保持确认页默认取消且升级不覆盖用户偏好。
2. **统一 `build_manifest.json`**（借鉴 `lumix-s9-hdr` & `latent-venus`）
   - 将 `dist/` 下分散的校验文件收口为统一清单，记录目标机型/固件（`DC-S5M2X 0274`）、各组件字节数与上限、`SHA-256`、`FNV-1a32` 及加载边界，便于加载器启动前自动化核验。

### 2.4 离线仿真测试（Unicorn 指令级安全门禁 vs Hesperus 边界）

1. **明确 `hesperus-emulator` 边界**：因机型为 DC-S9、无线/BT/USB（Phase 6）尚未实现且需自备 S9 Flash dump 与密钥，不将其纳入 S5M2X `0274` 主验收路径；无线与发送端仍沿用现有 QEMU 4.19 + `mac80211_hwsim` 路线。
2. **引入 Unicorn ARM64 注入桩安全门禁**（借鉴 `lumix-s9-hdr` `tests/test_unicorn_aarch64.py`）
   - 在 `stage1/` 补充基于 Unicorn Engine 的离线指令级测试，直接执行 `ramwrite.py` 生成的 AArch64 机器码桩并挂接 `UC_HOOK_MEM_WRITE` 硬件陷阱：
     - **白名单写保护**：仅允许写栈、指定 RAM 洞与目标 `GOT` 槽，越界即 FAIL；
     - **寄存器守恒**：核验 `x0–x4` 参数寄存器与 `x19–x29 / sp / lr` 经过桩后零破坏；
     - **负例与幂等**：覆盖锚点不匹配 0 写入中止、I-cache 行边界检查与首次触发后自动还原 `GOT[select]`。

---

## 3. 优先级落地清单

| 优先级 | 事项 | 落点 | 关联里程碑 |
| :---: |---|---|---|
| **P0** | 为 RAM 注入桩补充 Unicorn ARM64 指令级安全测试（白名单写陷阱 + 寄存器守恒 + 自动还原 `GOT[select]`） | `stage1/` | [PLAN.md §3.1 机内运行](../PLAN.md) |
| **P0** | 实现无线/蓝牙“接管前存档 → 退出逆序复原核验”与 `/tmp/nova/` 循环脱敏黑盒日志 | `sender/`、`stage1/` | [PLAN.md §3.1 / §4](../PLAN.md) |
| **P1** | 引入 `nova.cfg`（`MODE=CHECK\|SEND`）与统一 `dist/build_manifest.json` | `sender/`、`dist/` | 机内首测与发布规范 |
| **P1** | 交互层预留组合键唤醒、半按快门取消、脏矩形 HUD 刷新与 Tether/录像态 `fail-closed` | `sender/controls.go`、`sender/overlay/nova.c` | [PLAN.md §3.3 回放选片](../PLAN.md) |
| **P2** | 保留 `hesperus-emulator` 为同代 Venus Engine 架构只读参考，不投入 S5M2X 适配成本 | `research/` | 架构调研归档 |
