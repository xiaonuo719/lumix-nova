# Lumix Nova · Panasonic DC-S5M2X 无线传图与 AirDrop 开源研发（社区求助版）

> **目标机型**：国行 **Panasonic LUMIX DC-S5M2X（MC8223X）**，固件 **V2.7（内部版本 `0274`）**，Linux `4.19.124` aarch64，无线模组 Murata Type 1PJ（Qualcomm **QCA9377-3** SDIO Wi-Fi + UART BT 5.0）  
> **当前状态**：主机端 / ARM64 发送栈、BLE 唤醒器、内核模块 ABI 对齐与 160 MiB 虚拟机压测均已跑通；**2026-12-31 在原厂 S5M2X 真机（`0274`）上以纯 RAM 方式验证了 `eq` 写入与执行权劫持（`dfs` 进程内 `uid=0` 命令执行，断电重启即恢复，未写 flash）**；但**尚未在机内拉起常驻应用，QCA9377-3 原生 AWDL 仍未实测，机内直发成功数为 0**。现公开全部源码与只读/易失性调研记录，**诚邀社区开发者一起攻克最后的无线电真机关卡**。

---

## 一、明确的能力边界（先讲清楚，绝不夸大）

为了不误导任何试用者，本项目严格区分 **「真机只读已证实」「主机/QEMU 已验证」「真机尚未打通」** 三类边界：

| 维度 | 当前真实状态 | 说明与边界 |
|---|---|---|
| **安全边界** | 2026-12-31 调整 | `stage1/`、`radio-gate/` 等既有工具仍坚持**只读或易失性（RAM / tmpfs）**；新增的 `sdfw/` 是**离线固件重打包工具链**（经机主明确授权）：只读写本地文件，**不包含任何连接相机写 flash 的代码**，也不携带固件/密钥；刷写动作由机主本人在相机上走官方 SD 卡更新流程完成，风险自担。 |
| **离线固件重打包 `sdfw/`** | ✅ 离线已验证，待真机 | 官方 V2.7 解析 58 组件/CRC 通过；无改动重打包与官方包**逐字节一致**；5 轮 AES-CBC 与上游实现互验；squashfs 注入 + `program` 描述符重排 + UPD 重加密/重算 SHA/CRC 全链路合成测试通过；aarch64 菜单宿主（含 Nova 第三插件）可复现构建。真机还需一步：服务模式只读 4 KiB 取 AES key，再出成品包刷写。 |
| **真机只读摸底** | ✅ 已在国行 S5M2X `0274` 实测 | 已通过 USB `04da:fffe`（`/dev/ttyACM0`）只读导出 72,706 条 `4.19.124` 内核符号（`stage1/kallsyms.txt`），抓取 Wi-Fi 关闭/开启两态模块与日志快照，实锤无线驱动为高通 `Host SW:4.5.25.63, FW:0.0.0.169, HW:QCA93x7_REV1_1`（`wlan.ko` 5.14 MB + `sdhci_milbeaut.ko` 24 KB）。 |
| **Linux 主机 → iPhone AirDrop** | ✅ 已在实体 iPhone 实测入库 | NAS Linux 使用 `owly` + BlueZ BLE 向实体 iPhone 投送测试图并成功弹窗入库（详见 [M1 记录](sender/integration/m1.md)）。 |
| **ARM64 发送栈 + 160 MiB 内存压测** | ✅ 已在 QEMU 4.19 / 6.1 验证 | 完成 `Nova Send 0.5`（Go）、`owly` 嵌入式 4 项补丁（2 槽流式分块上传、慢链路容错、内嵌 mDNS、错误分类）、独立 `/dev/ttyUSI0` BLE 唤醒器（H4 + QCA IBS）、Lumix-Core 进度图层与按键选片原型；在 **160 MiB RAM + 1.5 MiB `/tmp`** 的 ARM64 虚拟机中通过 21.9 MB 6720×4480 JPEG 逐字节比对。 |
| **VividGate Lite 1.0 兼容服务端** | ✅ 已在回环 / QEMU 160 MiB 验证 | 在 `sender/cmd/nova-lite` 实现了兼容 VividGate Lite `v1.0-rc1`（`:8989`）的单图/双卡相册、SSE 刷新与三种合成实况照片配对；目前仅监听 `127.0.0.1`，尚未接真机热点或真实拍摄事件。 |
| **`backports` `ath10k_sdio` 驱动包** | ✅ 已通过离线 ABI 100% 校验 | 基于松下 GPL `4.19.124` 源码与 `backports-6.1.145-1` 编出 6 个 ARM64 `.ko`，与真机导出的 **8,028 个内核导出符号及 CRC 100% 匹配**，`vermagic` 与 818 项导入版本检查全通过；但**尚未在真机加载实测**。 |
| **真机纯 RAM 注入（`eq` + 执行权劫持）** | ✅ 已在国行 S5M2X `0274` 实测（易失） | `stage1/` 通过 `04da:fffe` 串口：`ramwrite.py probe` 验证 CPU3 Linux DDR 上 `eq` 写入-回读-还原成功；将 `dfs` 的 `GOT[select]` 指向 text 尾部 332 B 零填充洞中的桩（保存寄存器 → 计数器 → `system@plt` → 跳回原 `select`），在 `dfs` 上下文中取得 `uid=0` shell 命令执行（内核日志见 `NOVA_OK`/`uid=0 gid=0`）。**仅写 RAM、不写 flash/eMMC/EEPROM**；详见 [真机注入记录](research/ram-inject-20261231.md)。尚无常驻载荷与文件传输通道。 |
| **机内实机启动 / QCA9377 AWDL 直发** | ❌ **未打通（当前核心卡点）** | 已能在 `dfs` 进程里执行单条 shell 命令，但尚未拉起常驻 ARM64 应用/发送栈，也尚未实测 QCA9377-3 SDIO（`sdd` 厂商驱动）是否支持原生 AWDL 监听与原始帧注入。 |

> **提示**：本仓库中 `dist/` 属于本地构建产物目录（已被 `.gitignore` 忽略），需要从源码按各目录 `README.md` 自行构建。

---

## 二、向社区求助的 3 个核心卡点（欢迎 Issue / PR / 讨论）

我们已经把所有能在主机和 160 MiB ARM64 虚拟机里提前完成的软件、协议栈、BLE 驱动、内核模块与验证脚手架全部准备就绪，目前卡在最后 3 个需要真机/社区合力的关键问题：

1. **【求助 1】国行 DC-S5M2X V2.7（`0274`）的安全、受支持机内运行载体**
   - 经只读核查，S5M2X `0274` 的 CPU3 Linux 4.19.124 内核基址与 DC-S9 `0210` 一致，但用户态 `/usr/pvc/bin/dfs` 布局完全不同，原版 VividGate Lite（针对 S9 `0210`）无法直接兼容；而社区 `04da:2380` 调试串口依赖刷入自定义 UPD 固件（存在写 NAND 变砖风险）。
   - **求助方向**：如果社区已有面向原厂 S5M2X 2.7、**无需写 NAND / 无需刷机**、且支持正常退出恢复的合法应用宿主或运行方案，欢迎提供思路、接口规范或联动适配。（我们已用纯 RAM 注入在 `dfs` 内取得 root 命令执行，见 [ram-inject-20261231.md](research/ram-inject-20261231.md)；但常驻载荷、稳定通信通道与正式宿主仍未解决。）
2. **【求助 2】QCA9377-3 SDIO 的 AWDL 空口四项真机实测（Gate 1b Go/No-Go）**
   - 详见 [QCA9377-3 AWDL 可行性调研](research/qca9377-awdl.md)。无论是原厂闭源 `wlan.ko`（`qcacld-2.0`）还是树外 `backports` `ath10k_sdio` + `firmware-sdio-5.bin`，目前都缺乏真机实测证据证明其能否同时满足 **Monitor RX + `00:17:f2` Action TX + 无关联 `0x0088` QoS Data TX + 硬件 802.11 ACK**。
   - **求助方向**：若你有已具备 Linux shell 的 QCA9377-3 SDIO 设备（或 S5M2X 测试机），欢迎使用 `radio-kmod/` 与 `radio-gate/` 的工具帮跑 Gate 0b/1b 实测，确认原生 AWDL 路线是 **GO** 还是 **NO-GO**（若 NO-GO，项目将果断转向热点 HTTP/SSE + 伴侣路线）。
3. **【求助 3】正常回放模式下的当前 JPEG 路径与实况事件源**
   - 已有社区资料确认回放态 `page_id == 0x3001` 与按键位图地址，但尚缺从机内 `psm` / `cam.fcgi`（如 `/media/gallery/info`、`/flow/playback/position`）或只读状态稳定获取“当前回放画面对应 JPEG 文件路径”的实机验证，欢迎有经验的朋友补充。

---

## 三、重点致谢与借鉴项目清单

本项目站在多个优秀开源与社区研究项目的肩膀上，特此明确列出各借鉴来源、用途与许可边界：

| 项目 | 许可协议 | 本项目借鉴与参考内容 |
|---|---|---|
| **[t4t5/owly](https://github.com/t4t5/owly)** | MIT | 本项目 ARM64 Linux 原生 AirDrop 发送栈（`owly-awdl` / `owly-radio` / `owly-airdrop`）的核心底座与 CLI 协议；`sender/integration/patches/` 基于其源码以 MIT 方式打嵌入式流式补丁。 |
| **[zheznanohana/nekodrop](https://github.com/zheznanohana/nekodrop)** | GPL-2.0-only | 仅参考其工程架构与协议容错设计思路（2 槽有界流式 chunked 上传、慢链路自适应块长退避、BLE 2.5s 上升沿重脉冲 `repulse` 与传输期暂停 `hold`、单会话状态机与错误分类）；**本项目未直接链接或拷贝其 GPL 源码**。 |
| **[Th0rgal/qualcomm-airdrop](https://github.com/Th0rgal/qualcomm-airdrop)** | 见原仓 | 参考高通芯片 AWDL 能力验证的 Gate 0 思路（`nl80211` 帧测试与外部射频抓包对照）及慢链路/嵌入式 mDNS 调优经验。 |
| **[doubleloves/lumix-s5m2x-research](https://github.com/doubleloves/lumix-s5m2x-research)** | MIT / CC BY-NC 4.0 | 参考 DC-S5M2X V2.7（`0274`）硬件平台、RTOS/Linux 内存布局、按键/回放态资料以及 **Lumix-Core** 图层插件接口（`sender/overlay/` 严格固定提交哈希并保留 `LUMIX-CORE-LICENSE`）。 |
| **[Gordon-shin/lumix-s5m2x-research](https://github.com/Gordon-shin/lumix-s5m2x-research)** | 见原仓 | 参考 DC-S5M2X 服务模式 USB 枚举观察与 rootfs/模块结构分析。 |
| **[xiaosuhuai/vividgate](https://github.com/xiaosuhuai/vividgate)** | MIT（公开源码快照） | 参考 VividGate Lite 1.0 的用户工作流、机型/固件强校验理念、`:8989` HTTP+SSE 传图协议与 iPhone 端实况照片封装逻辑（`sender/cmd/nova-lite/` 为面向 S5M2X 的独立 Go 重写与适配实验）。 |
| **[1RHorizon/lumix-s5m2x-ai-af](https://github.com/1RHorizon/lumix-s5m2x-ai-af)** | 见原仓 | 参考同机型（DC-S5M2X）研究背景与硬件对照。 |
| **Panasonic OSS（[DC-S5M2X](https://ospo.panasonic.com/oss/dsc/DC-S5M2X.html) / [DC-S9](https://ospo.panasonic.com/oss/dsc/DC-S9.html)）** | GPL-2.0 | 官方公开 Linux `4.19.124` 内核源码与板级配置（`MC8223X` / `MC8259`），用于内核配置对照与 `radio-kmod/` 的 `backports` ABI 核验。 |

---

## 四、仓库结构与快速复测

```text
lumix-nova/
├── README.md                  # 项目总览、能力边界、社区求助与致谢
├── PLAN.md                    # 完整分阶段研发计划与任务验收记录
├── sdfw/                      # 离线固件重打包：UPD 容器 / 5 轮 AES-CBC / program 子镜像 / squashfs rootfs 注入
│   ├── aes5.py                # Panasonic 5 轮 AES-128-CBC（纯 Python，与上游互验）
│   ├── upd.py                 # UPD 解析 / 解密 / 重打包（SHA-256、CRC32、版本字段）
│   ├── program.py             # program 描述符表解析、子镜像替换与自动重排
│   ├── rootfs.py              # rootfs squashfs 解包 / 注入 /bin/lumix-core / 自启动 / 重压
│   ├── build.py               # CLI：info / extract / bump（无密钥测试包）/ build（含宿主）
│   ├── host/build_host.sh     # 可复现构建 aarch64 菜单宿主（含 Nova 插件）
│   ├── tests/test_sdfw.py     # 离线单测（含合成固件端到端）
│   └── README.md              # 路线、三步操作、风险与回滚
├── stage1/                    # 真机只读摸底工具 + 显式围栏的 RAM-only 写入/注入原型与实机符号表
│   ├── hj.py                  # DC-S5M2X 0274 只读 HJ Shell 客户端（identity/modules/procs/status/dmesg）
│   ├── ramwrite.py            # 显式 --allow-ram-write 的 CPU3 Linux DDR 围栏 eq 写入/回读校验/raw 上传
│   ├── dump_dfs.py            # 只读导出运行中进程（默认 dfs）ELF 并扫描可执行段零填充代码空洞
│   ├── web/nova-ram-loader.html # WebSerial 网页：指纹校验 + raw 写入 CPU3 DDR（仅写入，不含跳转）
│   ├── wifi_watch.py          # 只读 Wi-Fi 开启态轮询与脱敏快照工具
│   ├── wifi-recon-snapshot.json # 脱敏后的真机 Wi-Fi 开启态模块/日志快照
│   └── kallsyms.txt           # 实机导出的 Linux 4.19.124 内建符号表（72,706 条）
├── captures/                  # 2026-12-31 真机抓取：status/dmesg 文本、dfs 与 nwa 的只读 ELF dump
├── research/                  # 硬件、OSS 内核配置与无线可行性调研报告
│   ├── qca9377-awdl.md        # QCA9377-3 SDIO AWDL + /dev/ttyUSI0 BLE + owly/nekodrop 调研
│   ├── m3.md                  # M3 机内运行条件核对与历次实测/模拟复核日志
│   ├── ram-inject-20261231.md # S5M2X 0274 真机纯 RAM 注入（eq + GOT[select] 桩）实测记录
│   ├── airdrop.md             # 无线模组对照与可行性记录
│   └── kernel-options.sh      # 松下 GPL 内核 Kconfig 核对脚本
├── sender/                    # Nova Send 0.5（Go）发送端、BLE 唤醒、Lite 适配与图层原型
│   ├── ble/                   # 零 BlueZ/D-Bus 的 /dev/ttyUSI0 UART H4 + QCA IBS BLE 唤醒库
│   ├── cmd/nova-ble-wake/     # 独立 ARM64/AMD64 BLE Continuity 0x004C 唤醒 CLI
│   ├── cmd/nova-check/        # 只读 Linux 环境、板级与 Gate 0 无线就绪检测工具
│   ├── cmd/nova-lite/         # VividGate Lite 1.0 兼容服务端（单图/双卡相册/SSE/实况配对）
│   ├── overlay/               # Lumix-Core 进度图层与三插件菜单模拟器联调原型
│   └── integration/           # owly 嵌入式 4 项补丁、QEMU 4.19/6.1 160 MiB 压测与 M1 实测脚本
├── radio-kmod/                # 针对 4.19.124 的 backports ath10k_sdio 构建与 8,028 CRC 审计脚本
└── radio-gate/                # Gate 0b/1a/1b 射频能力探测、易失装卸回滚预演与脱敏证据统计
```

### 本地离线测试（无需相机硬件）

```bash
# 1. Go 全包单测（含竞态检测：sender、ble、nova-check、nova-lite）
(cd sender && go test -race -count=1 ./... && go vet ./...)

# 2. stage1 只读诊断、串口恢复、围栏 RAM 写入（伪终端 HJ Shell）与 dfs dump 单测
python3 -B -m unittest discover -s stage1 -p "test_*.py" -v

# 3. radio-gate 探测/回滚预演与证据汇总单测
python3 -B -m unittest discover -s radio-gate -p "test_*.py" -v

# 4. sdfw 固件重打包单测（合成 UPD/program/squashfs 端到端）
python3 -B -m unittest discover -s sdfw/tests -p "test_*.py" -v
```

### Windows 下的 stage1 串口工具

`stage1/hj.py`、`stage1/ramwrite.py`、`stage1/dump_dfs.py` 在 Windows 上也可直接使用：`stage1/serial_win.py` 用 `ctypes` 调 Win32 COM API（无额外依赖），与 POSIX 分支共用同一套只读命令校验和 `>` 提示符分帧。

```powershell
python stage1\hj.py status            # 自动挑选唯一的 USB CDC-ACM 串口（04DA:FFFE）
python stage1\hj.py status --dev COM5 # 或显式指定 COM 口
python stage1\dump_dfs.py --out dfs-s5m2x.bin
```

- 未传 `--dev`（默认值 `/dev/ttyACM0`）时，从 `HKLM\HARDWARE\DEVICEMAP\SERIALCOMM` 里只挑 `\Device\USBSER*` 的端口；蓝牙 `BthModem` 串口不会被误选；没有或有多个 USB 串口时报错并提示显式 `--dev`。
- 端口固定 115200 8N1 原始模式；`stage1/test_serial_win.py` 覆盖了 COM 口选择与分帧逻辑。
- Windows 上依赖 `pty` / `termios` 的用例会自动跳过（`stage1/passive_serial.py` 仍是 POSIX-only）；真实相机上的握手与 `>` 提示符时序仍需接机验证。

---

## 五、安全与免责声明

- 本项目仅供个人自有设备的技术研究、学习与开源社区交流，**不提供任何担保**。
- `stage1/`、`radio-gate/` 的实验产物不得写入相机 NAND/EEPROM；`sdfw/` 生成的固件包仅供机主在自有设备上自担风险使用（写入 `program` 属不可逆操作，中断可能导致设备无法启动），作者不承担任何责任。
- 本仓库不包含任何相机原厂闭源固件、密钥、设备序列号、个人照片或未脱敏的网络凭据。
