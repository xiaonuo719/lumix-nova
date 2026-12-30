# Lumix Nova · Panasonic DC-S5M2X 无线传图研发计划

> 目标设备：国行 **Panasonic LUMIX DC-S5M2X（MC8223X）**，固件 **V2.7（内部版本 `0274`）**\
> 更新日期：2026-12-31

---

## 一、项目目标与验收标准

基础项目为 VividGate Lite 1.0。沿用其操作流程与传图功能，用已有 S5M2X 项目的成果逐项替换 S9 专用实现，再集成 Nova 原生 AirDrop。详见 [S5M2X 适配清单](PLAN.md)。

- **主目标（Route A · 机内原生 AirDrop）**：断开 USB，不依赖电脑、NAS、路由器、手机端 App 或网页取片码，在相机回放选中 JPEG，直接发往附近 iPhone 的系统隔空投送（AirDrop），在 iPhone「照片」中验收原图、分辨率与方向。
- **并行兼容路线（Route B · VividGate 伴侣协议 / 实况封装）**：复用 [VividGate](https://github.com/xiaosuhuai/vividgate) 的 MIT 开源组件（iPhone `a-Shell mini` 客户端 `dist/vg/client.py` 与零重编码 Apple Live Photo 封装器），在独立 Linux / NAS 侧提供 `:8989` HTTP+SSE 传图与 24MP 实况照片封装能力，作为机外可落地工具链。

---

## 二、技术路线（四层解耦）

| 层级 | 模块 | 技术选型与验证边界 |
|---|---|---|
| **L1 硬件与内核基线** | 机身平台、无线芯片、内核符号 | 核实国行 S5M2X `0274` 主板（MC8223X）、Linux `4.19.124` 内存布局、符号表与无线芯片驱动，仅只读摸底，不写闪存/EEPROM |
| **L2 无线与传输协议栈** | BLE 唤醒 + AWDL + AirDrop 发送 | Go 前端（`sender/`）+ 静态 ARM64 `owly` CLI；独立验证 Linux 主机到 iPhone 实机互通，以及 QCA9377 SDIO + `qcacld-new` (`wlan.ko`) 的 AWDL 能力 |
| **L3 机内交互与图层** | 回放选片、进度提示、退出恢复 | 复用 `sender/overlay/` 图层接口（对齐 `lumix-s5m2x-research` 的 Lumix-Core 插件结构），独立于底层传输实现 |
| **L4 机内运行载体** | 机内应用启动与生命周期 | 等待或评估适用于 S5M2X `0274` 的可用应用宿主接口；验收须严格区分「模拟器运行」「电脑临时加载」与「拔线后机身独立运行」 |

---

## 三、当前进度总览

2026-12-31 更新见 [M3 复核](research/m3.md)。[0.5 ARM64 实验包](sender/README.md)已通过 160 MiB 双内核模拟传图。[无线模块包](radio-kmod/README.md)仅供离线核验，机身原生 AWDL 仍待实测。dist 为本地生成目录。

| 阶段 | 状态 | 已确认事实与产出 |
|---|---|---|
| **Stage 1 · 真机只读摸底** | ✅ 已完成 | 1. NAS Linux 通过原生 `cdc_acm` 免驱接入相机 `04da:fffe`（`/dev/ttyACM0`），实机确认 `DC-S5M2X` / `MC8223X` / `Version 0274` / HJ Shell v0.02（185 条命令）。<br>2. 只读确认 Linux `4.19.124` 内核基址 `0x103880000`，完整导出 **72,706 条内核符号**至 `stage1/kallsyms.txt` 并读取 926 行实时 `dmesg`。<br>3. 实锤国行无线硬件与北美/S9 一致：高通 **QCA9377**（进程含 `wcnssfilter`/`bt`/`btproperty`，内核模块含 `cfg80211`/`mac80211` + 外置 `wlan.ko`）。 |
| **OSS 内核与板级对照** | ✅ 已完成 | 对比松下官方开源包 MC8223X（S5M2X）与 MC8259（S9），4,436 行内核配置仅 USB 缓冲区两项不同，确认均启用 ARM64、IPv6、TUN、BT/BLE、CFG80211、MAC80211（详见 `research/m3.md`、`research/airdrop.md`）。 |
| **M1 · 机外端到端发图** | ✅ 已完成 | NAS Linux 使用 Owly + BlueZ BLE 广播向实体 iPhone 投送测试图 `Nova-Red.jpg`，用户确认 iPhone 系统隔空投送弹窗并成功入库（详见 `sender/integration/m1.md`）。 |
| **ARM64 发送端 & 图层联调** | ✅ 已完成（虚拟环境） | `Nova Send 0.5`（Go）+ 静态 musl ARM64 `owly` 在 QEMU Debian 4.19 / 6.1 虚拟网络通过 17 MB 6000×4000 双图逐字节比对与拒收测试；`sender/overlay/` 图层插件已在模拟器完成三插件注册与进度联调。 |
| **按键选片与发送确认** | 已通过 ARM64 虚拟机测试 | [按键模式](sender/README.md) 支持双卡 JPEG 勾选、按名称和 ID 选择设备、默认取消、显式确认发送。2026-12-31 在 QEMU 6.1 上通过双图比对和进度图层联调。输入来自标准输入，尚未接入机身按键、回放画面或屏幕。 |
| **VividGate 兼容性核查** | ✅ 已完成 | 核实 `xiaosuhuai/vividgate` 仅支持 **DC-S9 FW `0210`**；其仓库开源了 `s9_live_app.py`（iPhone 客户端）、`s9_livephoto_pack.py` 与 S9 WebSerial 脚本，但相机端核心模块（`s9_osd_menu` / `s9_fs_worker` / `s9_httpd`）为硬编码绑定 S9 地址的预编译二进制，无对应 C 源码，无法直接部署到 S5M2X `0274`。 |
| **M3 · 机内实机运行与直发** | ⏸ 未完成（阻塞） | 尚未在 S5M2X 真机运行发送端或菜单，当前机内成功发图数 **0**。 |

---

## 四、当前核心阻塞点与下一步

1. **QCA9377 SDIO 无线驱动兼容性未验证**：相机使用高通 QCA9377 SDIO + 松下闭源 `wlan.ko`（`qcacld-new`），开源 `owly` / `nekodrop` 目前均缺乏该驱动栈跑通 AWDL 主动监听的实测案例。
2. **S5M2X `0274` 机内应用运行入口缺失**：原厂未提供第三方机内应用加载接口；跨机型复用社区方案需等待明确支持 S5M2X 2.7 的开源宿主与无线后端证据。
3. **近期可推进方向**：
   - **路线 A（跟进上游）**：持续跟踪 `doubleloves/lumix-s5m2x-research` 及开源社区对 S5M2X 2.7 应用宿主和 QCA9377 AWDL 驱动的进展；
   - **路线 B（机外实用化）**：在 NAS / Linux 侧基于 `dist/vg/client.py` 与 `sender/` 实现兼容 VividGate `:8989` 协议的读卡/USB 自动传图与 24MP 实况照片打包服务。

---

## 五、核心目录结构

[VividGate Lite 1.0 机内/回环适配实验版](sender/cmd/nova-lite/README.md)位于 `sender/cmd/nova-lite`，集成测试位于 `sender/integration/lite-*`。它与 `sender/` 主线 AirDrop 发送端共仓共用 Go 构建链。目前只监听回环地址。后续若开发独立机外 NAS 伴侣守护进程，再新建 `companion/`。

[无线验证工具](radio-gate/README.md)已完成预演和离线测试。机身射频门禁未实测。

```text
lumix-nova/
├── README.md                  # 本文件：技术路线、进度与目录说明
├── stage1/                    # 真机只读摸底工具与实机符号表
│   ├── hj.py                  # DC-S5M2X FW 2.7 (0274) 只读 HJ Shell 客户端
│   └── kallsyms.txt           # 实机导出的 Linux 4.19.124 完整符号表（72,706 条）
├── research/                  # 硬件、OSS 内核配置与社区方案对照证据
│   ├── airdrop.md             # 硬件模组（VPYLBEE5ZZ1PJ / QCA9377-3）与可行性记录
│   ├── m3.md                  # 内核配置对照、M3 运行条件与实机联机记录
│   ├── compare_boards.py      # S5M2X vs S9 公开内核配置比对脚本
│   └── kernel-options.sh      # 内核 Kconfig 生成与核对脚本
├── radio-gate/                # 无线能力、回滚预演与脱敏统计
├── radio-kmod/                # 离线模块构建及 ABI 审计
├── sender/                    # Nova Send 0.5（Go）发送端、图层原型与集成测试
│   ├── README.md              # 发送端构建与 QEMU 复测文档
│   ├── main.go / controls.go / picker.go / progress.go / radio.go / events.go
│   ├── cmd/nova-lite/         # Lite 双卡相册和实况配对实验版
│   ├── cmd/nova-check/        # 只读 Linux 环境与板级检测工具
│   ├── overlay/               # Lumix-Core 进度图层插件原型
│   └── integration/           # NAS M1 实测记录与 ARM64 QEMU 测试脚本
└── dist/                      # 有效构建产物与客户端参考
    ├── arm64/                 # 静态 musl ARM64 owly / owlyd
    ├── nova-send-0.5-lab-linux-arm64.tar.gz
    ├── nova-send-arm64 / nova-send-amd64 / SHA256SUMS
    └── vg/client.py           # VividGate iPhone a-Shell mini 客户端源码（MIT）
```
