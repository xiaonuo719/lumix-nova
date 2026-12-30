# QCA9377-3 SDIO + UART 蓝牙在 DC-S5M2X 上运行原生 AirDrop（AWDL + BLE 唤醒）可行性调研

> 日期：2026-12-31 ｜ 目标机型：Panasonic DC-S5M2X（`MC8223X`，国行 FW V2.7 / `0274`，Linux `4.19.124` aarch64）
> 无线模组：Murata Type 1PJ（`VPYLBEE5ZZ1PJ` / `LBEE5ZZ1PJ`）— Qualcomm **QCA9377-3**（1×1 802.11ac SDIO Wi-Fi + QCA Rome UART BT 5.0）
> 证据范围：只读核查本地松下 GPL 内核树 `/home/iwly/.cache/nova-build/m3/linux-4.19.124`、解析配置 `/home/iwly/.cache/nova-build/m3/out/.config`、实机内存导出的 [`stage1/kallsyms.txt`](../stage1/kallsyms.txt)（72,706 条内建符号）、[`research/airdrop.md`](airdrop.md)、[`research/m3.md`](m3.md)，以及上游仓库 `Th0rgal/qualcomm-airdrop`、`t4t5/owly`、`zheznanohana/nekodrop`、`doubleloves/lumix-s5m2x-research`、`Gordon-shin/lumix-s5m2x-research` 与 Linux `v6.6` 主线 `ath10k` 源码。

---

## 执行摘要（结论先行）

| 维度 | 结论 | 核心依据与风险 |
|---|---|---|
| **(a) 4.19.124 内核基线** | 网络底座齐备，无线为模块态，蓝牙缺 `hci_qca` | `TUN=y`、`IPV6=y`、`PACKET=y`、`NETFILTER` 关闭；`CFG80211=m`、`MAC80211=m`、`NL80211_TESTMODE=y`、`ATH10K` 未启用；`BT=y` / `BT_LE=y` / `BT_HCIUART=y` / `BT_HCIUART_H4=y` 内建，但 `SERIAL_DEV_BUS` 未启用导致 `BT_HCIUART_QCA` 未编入；`MODVERSIONS=y` 且禁 `MODULE_FORCE_LOAD`、`MODULE_SIG` 未启用 |
| **(b) QCA9377-3 SDIO 跑 AWDL** | **未证实，中高风险，须靠真机 Gate 0/1 实测拍板** | ① 原厂 `wlan.ko`（~7.2 MB）为闭源 **`qcacld-2.0`**（`VOSS/WMA/WDI` + `WLAN.TF` HL SDIO），**无法直接套用** `Th0rgal/qualcomm-airdrop` 的 WCN7851 `qcacld-3.0` 补丁；<br>② 4.19.124 树内 `ath10k_sdio` 尚未完工（`sdio.c:2064` 明示不可用）；**须用 backports 5.10+/6.6 `ath10k_sdio`**（配 `firmware-sdio-5.bin`），但 QCA9377 HL 固件的监听收包与 `rawmode=1` 原始帧注入在社区屡现“静默丢包/固件不支持”，`owly` 设备表中尚无任何高通 `ath10k/11k/12k` 通过案例 |
| **(c) `/dev/ttyUSI0` BLE 唤醒** | **高可行，零改内核即可验证** | DTB `uart1: usio_uart@e700010` 已启用硬件流控 `uart-flow-enable`。实机 4.19.124 源码中 `hci_qca.c` 在非 serdev（`btattach`）路径存在 **`hu->serdev` 空指针解引用缺陷**，且 `btqca.c` 按 `qca/rampatch_%08x.bin` 寻址而非 `ar3k/rampatch_tlv_tf_1.1.tlv`。最稳路径为**用户态直接向 `/dev/ttyUSI0`（或关闭 IBS 后的内建 `HCI_UART_H4` + `HCI_CHANNEL_USER`）发标准 LE Advertising HCI 命令**广播 Apple `0x004C` TLV `0x05`，完全不依赖 BlueZ/D-Bus |
| **(d) `owly` vs `nekodrop-airdrop`** | **以 `owly`（MIT）为底座，定向移植 `nekodrop` 策略** | `owly` 含完整 Linux `owly-awdl` + `owly-radio` + ARM64 musl 静态产物；`nekodrop-airdrop`（GPL-2.0-only）无 Linux 无线/BLE 实现，但其**流式有界分块上传、慢链路退避与回执等待、BLE 2.5 s 静默重脉冲 + 传输期暂停（`hold`）、单会话 TLS 证书钉扎与 `FileIcon` 缩略图**非常切合 S5M2X（160 MiB Linux RAM + 1×1 单天线共体芯片） |

---

## (a) Panasonic Linux 4.19.124 无线与模块配置实证

对照 `/home/iwly/.cache/nova-build/m3/out/.config`（由 `pvc04v_MC8223X_defconfig` 解析生成，SHA-256 `9e74e1be...`）、内核源码树及实机内存导出的 [`stage1/kallsyms.txt`](../stage1/kallsyms.txt)（`stage1/hj.py:dump_kallsyms` 从 `LINUX_KERNEL_C0 = 0x103880000` 读取的静态 `vmlinux` 内建符号，共 72,706 条，不含动态加载 `.ko` 的符号）：

### 1. 关键内核选项与实机符号交叉核验

| 类别 | `.config` 解析值 | `stage1/kallsyms.txt` 实机内建符号 | 对原生 AirDrop 的工程含义 |
|---|---|---|---|
| **Wi-Fi 协议栈** | `CONFIG_CFG80211=m`<br>`CONFIG_MAC80211=m`<br>`CONFIG_NL80211_TESTMODE=y`<br>`CONFIG_CFG80211_WEXT=y`<br>`CONFIG_CFG80211_CRDA_SUPPORT=y`<br>`# CONFIG_CFG80211_REQUIRE_SIGNED_REGDB is not set`<br>`# CONFIG_CFG80211_DEBUGFS is not set`<br>`# CONFIG_MAC80211_DEBUGFS is not set`<br>`# CONFIG_MAC80211_RC_MINSTREL is not set`<br>`CONFIG_MAC80211_RC_DEFAULT=""` | `cfg80211`: **0**<br>`ieee80211`: **0**<br>`nl80211`: **0** | 证实 `cfg80211.ko`/`mac80211.ko` 为外置模块（`defconfig` L135/141 先设 `=y`，L505/506 覆写为 `=m`；开机由 `/etc/init.d/wlan_setting` `modprobe`）。<br>1. **`NL80211_TESTMODE=y` 为关键 ABI 红线**：改动它会改变 `struct cfg80211_ops` 大小与偏移。<br>2. **`MAC80211_RC_DEFAULT=""`**：`net/mac80211/rate.c:962-966` 对声明 `IEEE80211_HW_HAS_RATE_CONTROL` 的硬 MAC 驱动（如 `ath10k/mac.c:8404`）跳过软件速率控制；纯软 MAC 驱动无法直接挂原厂 `mac80211.ko` |
| **Atheros `ath10k`** | `CONFIG_WLAN_VENDOR_ATH=y`<br>`# CONFIG_ATH10K is not set` | `ath10k`: **0** | 原厂未编译 `ath10k_core` / `ath10k_sdio` |
| **蓝牙核心与 UART** | `CONFIG_BT=y`、`CONFIG_BT_BREDR=y`<br>`CONFIG_BT_HS=y`、`CONFIG_BT_LE=y`<br>`CONFIG_BT_DEBUGFS=y`<br>`CONFIG_BT_HCIUART=y`<br>`CONFIG_BT_HCIUART_H4=y`<br>`# CONFIG_SERIAL_DEV_BUS is not set`（导致 `BT_HCIUART_SERDEV`、`BT_HCIUART_QCA`、`BT_QCA` 均未启用） | `hci_*`: **248**（`hci_uart_tty_open` `0xffffff800859ef2c`、`hci_uart_register_proto` `0xffffff800859f034`、`hci_register_dev` `0xffffff8008707ad4`）<br>`h4_*`: **10**（`h4_recv_buf` `0xffffff800859f740`）<br>`l2cap_*`: **160**、`mgmt_*`: **70**<br>`btqca` / `qca_` / `serdev_*`: **0** | 1. 蓝牙核心、`hci_uart` 线路规程（`N_HCI`）及 `H4` 已编进 `vmlinux`，**原厂内核上不能再 `insmod hci_uart.ko`**。<br>2. 因 `drivers/bluetooth/Kconfig:212-217` 要求 `BT_HCIUART_QCA depends on BT_HCIUART_SERDEV`，原厂内核**无 `hci_qca` / `btqca`**；原厂实机靠用户态 Qualcomm 蓝牙栈（`wcnssfilter`/`bt`/`btproperty`）直连 `/dev/ttyUSI0` |
| **虚拟网卡与网络** | `CONFIG_TUN=y`、`CONFIG_PACKET=y`<br>`CONFIG_IPV6=y`、`CONFIG_RFKILL=y`<br>`# CONFIG_NETFILTER is not set`<br>`CONFIG_DEVTMPFS=y`<br>`# CONFIG_DEVTMPFS_MOUNT is not set` | `tun_*`: **76**（`tun_chr_open` `0xffffff80084dc830`）<br>`rfkill_*`: **83** | `owly-radio` 所需的 TAP（`awdl0`）、`AF_PACKET` 原始套接字与 IPv6 链路本地地址均内建就绪；且无 Netfilter/iptables 拦截 TCP 8771。仍须在实机确认 `/dev/net/tun` 节点是否存在及权限 |
| **SDIO 与 UART 硬件** | `CONFIG_MMC=y`、`CONFIG_MMC_SDHCI=y`<br>`CONFIG_MMC_SDHCI_PLTFM=y`<br>`CONFIG_MMC_SDHCI_MILBEAUT=m`<br>`CONFIG_PVC_SELECT_SDIO_SPEED=y`<br>`CONFIG_SERIAL_MILBEAUT_USIO=y`（4 端口） | `sdio_*`: **60**（`sdio_register_driver` `0xffffff80085afa74`）<br>`mmc_*`: **389**<br>`mlb_usio_*`: **38**（`mlb_usio_set_termios` `0xffffff800845423c`） | DTS（`pvc04v-MC8223X.dts`）：<br>• Wi-Fi 挂 `sd0: mmc0@19830000`（SPI 186，4-bit，`sd-uhs-sdr25` L203，`max-clock-with-jitter` ≈ 44.425 MHz / ~178 Mbps；`sdhci-milbeaut.c:821-836` 受 `CONFIG_PVC_SELECT_SDIO_SPEED` 屏蔽 SDR50/104，`.dtsi:671` `cap-sdio-irq` 注释）。<br>• BT 挂 `uart1: usio_uart@e700010`（`index = <0>` L226、`uart-flow-enable` L227、SPI 306 RX / 315 TX），对应 `/dev/ttyUSI0`。<br>• Linux 内存仅 `0xA000000`（**160 MiB**，`memory@4,03700000`） |
| **模块加载与 ABI** | `CONFIG_MODULES=y`、`CONFIG_MODULE_UNLOAD=y`<br>`CONFIG_MODVERSIONS=y`<br>`CONFIG_MODULE_SRCVERSION_ALL=y`<br>`CONFIG_STRICT_MODULE_RWX=y`<br>`# CONFIG_MODULE_SIG is not set`<br>`# CONFIG_MODULE_FORCE_LOAD is not set`<br>`CONFIG_SMP=y`、`CONFIG_PREEMPT_NONE=y`<br>`CONFIG_LOCALVERSION=""` | `load_module` `0xffffff8008121ed8`<br>`check_version.isra.14` `0xffffff80081200f0`<br>`vermagic` `0xffffff800877998f`<br>`linux_banner` `0xffffff80087700bc`<br>`modules` `0xffffff8008cf1e80`<br>`__start___kcrctab`..`__stop___kcrctab_gpl`（`0xffffff8008a80db0`..`0x08a88b20`，8,028 个 `__ksymtab*`） | **无模块签名拦截**，允许易失性 `insmod /tmp/*.ko`；但开启了 `MODVERSIONS=y` 且关闭 `MODULE_FORCE_LOAD`，任何外部 `.ko` 必须精确匹配 `vermagic`（由 `include/linux/vermagic.h` 确定为 **`4.19.124 SMP mod_unload modversions aarch64`**，已由 `doubleloves` 阶段 1 加载验证）和 `__versions` 符号 CRC |

---

## (b) QCA9377-3 SDIO 运行 AWDL：改造 `qcacld` vs 树外 `ath10k_sdio` 与准入门禁

AWDL 的最小底层硬件能力要求（参见 `t4t5/owly` `docs/SPEC.md` §3 及 `Th0rgal/qualcomm-airdrop` `docs/AWDL-SPEC.md`）：
1. **发送 Apple `00:17:f2` Vendor Action 帧**（`FC=0x00D0`，BSSID `00:25:00:ff:94:73`，PSF/MIF 同步帧）于社交信道 6（2437 MHz）、44（5220 MHz）或 149（5745 MHz）；
2. **发送无关联 QoS Data 帧**（`FC=0x0088`，BSSID `00:25:00:ff:94:73`，LLC/SNAP `aa:aa:03:00:17:f2:08:00`）承载 IPv6 流量；
3. **接收对端 iPhone 的上述 Action 与无关联 QoS Data 帧**（通常经 `ARPHRD_IEEE80211_RADIOTAP` 监听接口）；
4. **硬件级 802.11 ACK**：对端单播发往本机 AWDL MAC 的数据帧必须由网卡硬件及时回复 802.11 ACK（否则 TCP/TLS 无法建立）。Owly 靠以下三种方式之一实现 ACK：已关联 STA（Shared）、IBSS/隐藏 AP（Exclusive）或 Active Monitor；`Th0rgal` 在高通 `qcacld-3.0` 上靠 `WMI_VDEV_ADD_MAC_ADDR_TO_RX_FILTER_CMDID` + NDI vdev 实现。

> 相机端场景利好：DC-S5M2X 发图时**无需同时连外部路由器上网**，只需 **Exclusive（独占模式）**，不必强求 WCN7851 的 DBS 并发。

### 路线 1：修补 `qcacld`（替换原厂 `wlan.ko`）

- **原厂驱动定位**：社区解包证据（`Gordon-shin` `docs/128` 与 `doubleloves` `OpenHarmony/05`、`qcom_cfg.ini_TUNED`）显示原厂 `rootfs1/lib/modules/4.19.124/extra/wlan.ko`（约 7.2 MB / 6.9 MiB）配置文件使用 `vosTraceEnableHDD/WDA/WDI/SME/PE/WMA/VOSS`、`gEnableBmps`、`gEnableImps`、`gEnableNanSupport=0`、`gReorderOffloadSupported=0`。这是 **Qualcomm `qcacld-2.0`（`qcacld-new` / Rome-Tufello `WLAN.TF` HL SDIO 分支）**，而非 `Th0rgal/qualcomm-airdrop` 所改的 **`qcacld-3.0` + `qca-wifi-host-cmn`**（Snapdragon 8 Elite / WCN7851 `peach_v2`）。
- **为什么 `Th0rgal` 补丁不能直接套用**：
  1. **源码缺失**：松下 GPL 源码包未包含 `wlan.ko` 源码；即使从 CodeLinaro/CAF 找同代 `qcacld-2.0` SDIO 开源树，也必须精准对齐机内 `WLAN.TF` 固件的 WMI-TLV/HTT/HIF-SDIO ABI，并精确对齐 4.19.124 `cfg80211.ko` 符号 CRC（保留 `CONFIG_NL80211_TESTMODE=y`）。
  2. **架构代差**：`Th0rgal/patches/0001` 与 `0002` 依赖 `WMI_VDEV_TYPE_NDI`（NAN 数据接口）、`WMI_VDEV_ADD_MAC_ADDR_TO_RX_FILTER_CMDID`（硬件 ACK 过滤）、`WMI_MGMT_TX_SEND_CMDID`（`tx_params_valid=true`, `frame_type=WMA_TX_SEND_DATA_TYPE`）以及 `dp_mon_filter.c` 并发监听 RXDMA。QCA9377-3 为 1×1 单射频芯片（无 DBS），原厂配置 `gEnableNanSupport=0`，固件大概率未开放 NDI 与 WMI 原始数据帧旁路；且 `qcacld-2.0` 常规监听依赖独占 `con_mode=4`（仅收包、不支持标准 `nl80211` `NEW_INTERFACE` 监听注入）。
- **评估结论**：**仅当 Gate 0 实证原厂 `WLAN.TF` 固件接受 `00:17:f2` Action 与 `0x0088` QoS Data 发送（或支持 `WMI_VDEV_ADD_MAC_ADDR_TO_RX_FILTER_CMDID`）且 `ath10k_sdio` 路不通时，才值得投入匹配 CAF `qcacld-2.0` 源码。**

### 路线 2：树外编译 `ath10k_sdio`（对接 `owly-radio`）

- **4.19.124 树内自带版不可用（已代码证实）**：
  - `drivers/net/wireless/ath/ath10k/Kconfig` 标注 `ATH10K_SDIO` 为 `(EXPERIMENTAL)`（*"Currently work in progress and will not fully work"*）；
  - `drivers/net/wireless/ath/ath10k/sdio.c:2056` 硬编码 `chip_id = 0`（TODO 未读 SDIO chip_id），第 `2064` 行直接打印 `"WARNING: ath10k SDIO support is incomplete, don't expect anything to work!"`；
  - 本地 4.19.124 `ath10k` 树中**完全没有** `ATH10K_DEV_TYPE_HL` 与 `ath10k_htt_tx_hl`（0 处命中），无法收发数据帧。
- **现代主线 / `backports`（Linux 5.10 / 6.6 `ath10k_sdio`）的真实能力与风险**：
  - 核查 `torvalds/linux` `v6.6` 源码：QCA9377 SDIO 已完整接入（`core.c:616-634` `"qca9377 hw1.1 sdio"`、`sdio.c:2612` `ATH10K_DEV_TYPE_HL`、`sdio.c:2657` `SDIO_DEVICE_ID_ATHEROS_QCA9377`、`core.c:2168-2173` 请求 `ath10k/QCA9377/hw1.0/firmware-sdio-5.bin`）。
  - 驱动层具备 `NL80211_IFTYPE_MONITOR`（`mac.c:10034` `WANT_MONITOR_VIF`）、`NL80211_IFTYPE_ADHOC`（`WMI_OP_VERSION_TLV` 分支，`mac.c:10194`）、`NL80211_IFTYPE_AP` 和 `HAS_RATE_CONTROL`（`v6.6` `mac.c:10028`，4.19.124 `mac.c:8404`），且 `htt_tx.c:1272-1308` 的 `ath10k_htt_tx_hl()` 确实编码了 `ATH10K_HW_TXRX_RAW` 分支（`mac.c:3726-3727` 将 `MONITOR` 接口帧路由到 `ATH10K_HW_TXRX_RAW`）。
  - **但存在 4 个必须实机验穿的硬风险**：
    1. **无 Active Monitor**：`ath10k/mac.c`（4.19 与 6.6 均如此）**不声明** `WIPHY_FLAG_SUPPORTS_ACTIVE_MONITOR`。Owly 只能尝试 **Exclusive 模式**（IBSS cell 绑定 BSSID `00:25:00:ff:94:73`，或 `hostapd` 隐藏 AP + 并行 monitor 接口注入）。
    2. **QCA9377 HL 固件的 `rawmode` / 监听黑洞风险**：`v6.6` `core.c:2628-2634`（`ath10k_frame_mode == ATH10K_HW_TXRX_RAW`；对应 4.19.124 `core.c:2039-2045` `rawmode=1`）明确要求固件元数据置位 `ATH10K_FW_FEATURE_RAW_MODE_SUPPORT`。在 Linux 无线社区中，QCA9377（`WLAN.TF` / `firmware-5/6`）的监听模式与帧注入素以**静默丢包（0 包捕获）或拒绝注入**著称，只有部分早期 2017 年代 `WLAN.TF.1.0` `firmware-5` 具备部分监听能力；且 `t4t5/owly` `crates/owly-radio/drivers.toml` 中高通现代驱动无一通过（`ath11k_pci` 因无法建 monitor 标 `broken`，`ath12k_wifi7_pci` 因听不到手机标 `broken`）。
    3. **需整套 `backports` + 独立固件**：在原厂 4.19.124 上加载现代 `ath10k_sdio` 需交叉编译 `backports`（`compat.ko` + 新 `cfg80211.ko` + `mac80211.ko` + `ath.ko` + `ath10k_core.ko` + `ath10k_sdio.ko`，按原厂 `vermagic`/CRC 编译），运行时卸载原厂 `wlan.ko`/`mac80211.ko`/`cfg80211.ko`，并在 `/tmp` 挂载 `ath10k/QCA9377/hw1.0/firmware-sdio-5.bin` 与 `board-2.bin`（原厂 rootfs 只有 `wlan_org` 固件，不含 `ath10k` 固件）。
    4. **社区验证边界**：`doubleloves` `OpenHarmony/drivers-and-kernel/README.md` 中的 6.6 `ath10k_sdio` 仅在 QEMU 验证了驱动注册，**未经物理 QCA9377-3 硅片与真实射频验证**；替换内核镜像亦受限于无编程器不写 NAND 的安全红线。

> 注：SDIO 速率（原厂 SDR25 ≈ 44.4 MHz / ~178 Mbps）**不是** AWDL 能否跑通的门禁（AirDrop 实测 1–10 MB/s 远低于 178 Mbps），SDR50/104 仅属后期提速优化项。

### 决定 Go / No-Go 的精确硬件与驱动门禁测试（Gate 0 → Gate 2）

**Gate 0a 部分实测（2026-12-31）**　[服务模式记录](m3.md)及[脱敏快照](../stage1/wifi-recon-snapshot.json)确认 Wi-Fi 开启态的 `wlan`、`sdhci_milbeaut` 均为 LIVE，`hostapd` 在运行。mmc0 枚举 SDR25 SDIO 卡，驱动 4.5.25.63，FW 0.0.0.169，HW QCA93x7_REV1_1。SDIO VID:PID、完整 WLAN.TF 构建串、vermagic 和 iw phy 能力仍待核验。表中的 0271:0701 为预期值。


所有门禁均须**严格易失运行（只读或 `/tmp` 内存加载，绝不写 NAND / EEPROM）**，并配一台独立射频抓包监听机（如支持监听的 Linux 网卡或 MacBook，参照 `Th0rgal/scripts/gate0/m2air_rf_oracle.sh`）：

| 门禁 | 执行条件与测试命令/动作 | 通过判据（GO） | 否决判据（NO-GO / `FALSE_GOAL`） |
|---|---|---|---|
| **Gate 0a（只读摸底）** | 零改驱动：运行 `nova-check-arm64`、`hj.py status`、`iw phy`、`nl80211_safe_probe.py --mode list`；查 `dmesg`、`/proc/config.gz`、`/sys/bus/sdio/devices/*` | 确认 SDIO VID:PID（预期 `0271:0701`）、原厂 `wlan.ko` 确切版本与 FW 版本、`vermagic`、`iw phy` 支持的模式（`IBSS`/`AP`/`monitor`）、接口组合、及 5 GHz 信道 `44`/`149` 是否无 `No IR` | 无可用机内执行入口，或国行实机非 QCA9377（已由 Stage 1 进程 `wcnssfilter` 排除非高通可能，待确认精确 SDIO ID） |
| **Gate 0b（原厂固件帧能力）** | 不改内核，调用 `nl80211_safe_probe.py --iface wlan0 --mode action/data --freqs 5220,5745,2437`（参照 `Th0rgal`）；同时在外部抓包机捕获空口 802.11 帧 | 外部抓包机实际收到相机空口发出的 `00:17:f2` PSF Action 帧与/或 `0x0088` 无关联 QoS Data 帧（证明原厂 `WLAN.TF` 固件未在底层硬丢弃） | 若 `NL80211_CMD_FRAME` 返回 `-EOPNOTSUPP`/`-EINVAL`（可能是主机 `hdd` 拦截，尚不代表固件拦截），直接进入 Gate 1 测 `ath10k_sdio` |
| **Gate 1a（`backports` `ath10k_sdio` 内存装载）** | **不刷机**：卸载原厂 `wlan/mac80211/cfg80211`，从 `/tmp` 装载按原厂 `vermagic` 编译的 backports `ath10k_sdio`（测 `rawmode=0` 与 `rawmode=1` + 候选 `firmware-sdio-5.bin`） | 正常绑定 `mmc0`、创建 `wlan0` 且不引发 SDIO 超时/内核 oops；退出卸载后能恢复原厂 `wlan.ko`（重启必还原） | `ath10k_sdio` 无法在原厂 `sdhci-milbeaut`（无 `cap-sdio-irq`、SDR25）稳定初始化或崩溃，且无法通过简单模块参数规避 |
| **Gate 1b（核心射频四项验收）** | 在 Gate 1a 的 `ath10k_sdio`（或若 0b 通过则在适配 `qcacld-2.0`）上依次测：<br>1. **Monitor RX**：监听 iPhone 开启 AirDrop 后的 `00:17:f2` PSF/MIF；<br>2. **Action TX**：注入 `00:17:f2` PSF，外部抓包机确认上空口；<br>3. **Data TX**：注入无关联 `0x0088` QoS Data，外部抓包机确认上空口；<br>4. **HW ACK**：启动 IBSS（BSSID `00:25:00:ff:94:73`）或隐藏 AP（或 WMI RX MAC filter），确认 iPhone 发往本机 AWDL MAC 的单播帧收到硬件 802.11 ACK | **四项全部为真**（可进入 Gate 2 联调 `owly` + BLE） | **硬性 NO-GO**：若 `ath10k_sdio`（遍历可用 `WLAN.TF` `firmware-sdio-5.bin` 版本）出现“静默监听 0 收包”或无 `RAW_MODE_SUPPORT`/注入全丢，**且**原厂 `WLAN.TF` 固件无法经 WMI 发送 `00:17:f2` + `0x0088` 原始帧 → **立即判定 QCA9377-3 SDIO 不支持原生 AWDL**，全面转入 Route B（机内热点 + HTTP/SSE 或外置中继） |
| **Gate 2（端到端收发与退场）** | 拉起 `awdl0` TAP + `/dev/ttyUSI0` BLE `0x004C` 唤醒，对实体 iPhone 完成 `ping6` → `/Discover` → `/Ask` → 传输 ≥13 MB 真实 24MP JPEG → 退出恢复原厂 `link`/`nwa`/`bt` | iPhone 系统弹窗入库、字节一致、退出后相机拍照/回放/原厂无线正常恢复 | 任一环节导致 RTOS 成像卡死、Wi-Fi/BT 无法恢复或传输持续超时中断 |

---

## (c) `/dev/ttyUSI0` 上 Apple Continuity `0x004C` BLE 唤醒的 HCI 需求

### 1. 硬件总线与原厂内核现状

- **串口硬件**：`pvc04v-MC8223X.dts:224-228` 定义 `uart1: usio_uart@e700010`（`index = <0>`、`aliases { serial0 = &uart1; }`、`uart-flow-enable;`），驱动 `drivers/tty/serial/milbeaut_usio.c` 暴露设备节点 `/dev/ttyUSI0`。`milbeaut_usio.c:501-502,563-569` 在存在 `uart-flow-enable` 或 `CRTSCTS` 时强制开启硬件流控位 `MLB_USIO_ESCR_FLWEN`，波特率分频为 `quot = port->uartclk / baud - 1`（`uartclk` 来自 `M20V_HCLK_PERI_MAIN_ID`，支持高速 UART 如 3 Mbps）。
- **芯片与固件**：QCA9377-3 内置 QCA Rome 蓝牙 5.0 控制器；原厂根文件系统在 `/lib/firmware/ar3k/rampatch_tlv_tf_1.1.tlv`（及配套 NVM）存放蓝牙补丁，运行时由松下用户态进程 `wcnssfilter` / `bt` / `btproperty` 接管 `/dev/ttyUSI0`（采用 Android Fluoride/Bluedroid + QCA In-Band Sleep 协议）。

### 2. 本地 4.19.124 源码核查发现的两个 `hci_qca` 陷阱

在评估 `doubleloves` 阶段 1 方案（重编 `hci_uart.ko` + `btattach -B /dev/ttyUSI0 -P qca -S 3000000`）时，直接审查本地 4.19.124 源码发现两个必须规避的缺陷：
1. **非 serdev 路径的空指针解引用 Bug**：`drivers/bluetooth/hci_qca.c:504`（`qca_open`）与 `614`（`qca_close`）检查了 `if (hu->serdev)`，但 **`qca_set_baudrate()`（L972）、`qca_check_speeds()`（L1066）与 `qca_setup()`（L1151）均无保护直接调用 `qcadev = serdev_device_get_drvdata(hu->serdev)` 并访问 `qcadev->btsoc_type`**。在无 DTB serdev 子节点、靠 `btattach`（TTY ldisc，`hu->serdev == NULL`）挂载时，**必然触发内核 NULL 解引用 Oops**！若走 `hci_qca`，必须先修补这三处的 `hu->serdev` 判空（或改用 DTB serdev 子节点）。
2. **固件路径与命名不匹配**：本地 `drivers/bluetooth/btqca.c:357,376` 对 Rome 芯片硬编码加载 `qca/rampatch_%08x.bin` 与 `qca/nvm_%08x.bin`（按 `soc_ver` 格式化，如 `qca/rampatch_00130302.bin`），**不会**加载 `qca/rampatch_tlv_tf_1.1.tlv`（简单软链为同名 `.tlv` 无法被 `btqca.c` 匹配）。
3. **原厂内核无法直接 `insmod hci_uart.ko`**：原厂 `vmlinux` 已将 `CONFIG_BT=y`、`CONFIG_BT_HCIUART=y`、`CONFIG_BT_HCIUART_H4=y` 静态编入，除非重编内核或单独编译极简协议模块调用内核导出的 `hci_uart_register_proto`（`0xffffff800859f034`）。

### 3. 在原厂 4.19.124 上最简可行的 BLE HCI 接入路径（零 BlueZ、零 D-Bus）

AirDrop 发送端只需**发送单向 BLE 广播**（无需 GATT、配对、连接或 BlueZ 守护进程）：

| 方案 | 原理与前提 | 优缺点 |
|---|---|---|
| **路径 C1（推荐，零内核改动）：用户态直驱 `/dev/ttyUSI0`（H4 + 极简 QCA IBS）** | 暂停/接管 `bt`/`btproperty`/`wcnssfilter`，打开 `/dev/ttyUSI0`（8N1、`CRTSCTS`、先探实机当前运行波特率如 3000000 或 115200）。若控制器已被原厂初始化过，发单字节 `0xFD`（`HCI_IBS_WAKE_IND`）等待 `0xFC`（`HCI_IBS_WAKE_ACK`）唤醒后直接发标准 H4 命令（`0x01` 开头）；若芯片冷启动则按 Rome EDL 协议下发原厂 `ar3k/rampatch_tlv_tf_1.1.tlv` + NVM | **完全不依赖重编内核、不依赖 `hci_qca.ko`、不依赖 BlueZ/D-Bus**，代码量仅 ~300 行 Go/Rust；需在退出时关广播、关闭串口并拉回原厂 `bt`/`btproperty`（注意避开 `nwa` 休眠杀 `bt` 竞态） |
| **路径 C2（次选）：利用原厂内建 `HCI_UART_H4` + `AF_BLUETOOTH` `HCI_CHANNEL_USER`** | 前提是 NVM 中未启用 QCA IBS（一旦芯片发出 `0xFE`/`0xFD`/`0xFC` 睡眠字节，内建 `h4_recv_buf` 会因未知 H4 包类型失步）。若无 IBS，用 `TIOCSETD(N_HCI)` + `HCIUARTSETPROTO(HCI_UART_H4)` 挂起 `hci0`，再开 `HCI_CHANNEL_USER` 原始套接字 | 复用内建 `hci_uart`/`h4`，但对 QCA IBS 不容忍，须先用只读嗅探确认 `/dev/ttyUSI0` 是否有 `0xFE/0xFD/0xFC` |
| **路径 C3（仅换内核时）**：修补版 `hci_qca` | 补齐 `hci_qca.c:972/1066/1151` 的 `hu->serdev` 判空并按 `soc_ver` 软链 `qca/rampatch_%08x.bin` / `nvm_%08x.bin` | 仅适用于未来自编内核阶段 |

### 4. Apple Continuity `0x004C` 唤醒广播的精确 HCI 命令序列与载荷

综合 `t4t5/owly`（`docs/SPEC.md` BLE-1..5、`crates/owly-airdrop/src/proto/ble.rs`、`crates/owly-cli/src/bluez.rs`）、`Th0rgal/qualcomm-airdrop`（`AirDropBleWake.kt`）与 `zheznanohana/nekodrop`（`beacon.rs`、`looking.rs`）：

1. **先停广播**：`HCI_LE_Set_Advertise_Enable`（Opcode `0x200A`）：`[0x00]`。
2. **设随机地址**：`HCI_LE_Set_Random_Address`（Opcode `0x2005`）：6 字节 NRPA（高 2 位 `00`），每次重新搜索/重脉冲或超过 14 分钟前轮换（`nekodrop` `beacon.rs:19`）。
3. **设广播参数**：`HCI_LE_Set_Advertising_Parameters`（Opcode `0x2006`）：
   - `Adv_Interval_Min = 0x00A0`、`Adv_Interval_Max = 0x00A0`（`160 × 0.625 ms = 100 ms`，对应 `owly` `BLE-5` `INTERVAL_MS = 100`）；
   - `Adv_Type = 0x00`（`ADV_IND` 可连接非定向，优先采用 `owly` `BLE-5`/`bluez.rs` 与 Apple 原生一致的行为，尽管不接受连接；保留 `0x03` `ADV_NONCONN_IND` 如 `Th0rgal` 做法作回退选项）；
   - `Own_Address_Type = 0x01`（Random）、`Adv_Channel_Map = 0x07`（37/38/39 全信道）、`Adv_Filter_Policy = 0x00`。
4. **设广播载荷**：`HCI_LE_Set_Advertising_Data`（Opcode `0x2008`，1 字节有效长度 + 31 字节补零；总长 27 字节 ≤ 31 字节，无需 BLE 5.0 Extended Advertising）：
   - AD Flags：`02 01 06`（3 B，或 `02 01 1A`）
   - Manufacturer Specific Data 头：`17 FF 4C 00`（4 B：总长 23 B、类型 `0xFF`、Apple Company ID `0x004C` 小端）
   - **AirDrop Continuity TLV（20 B，推荐 v3，兼容回退 v1）**：
     - **Version 3**（`owly` `BLE-2/BLE-5`，iOS 18/26 实测验证）：`05 12 40 <tag:3B随机> 00 00 00 00 03 <8B 联系人哈希前缀，匿名"所有人"模式全 00> 00`
     - **Version 1**（`Th0rgal` / `nekodrop` 使用）：`05 12 00 00 00 00 00 00 00 00 01 <8B 全 00 或随机> 00`
5. **启停与共存节拍（对 QCA9377-3 1×1 共体芯片尤为关键）**：
   - 启动广播：`0x200A [0x01]`；
   - **上升沿重脉冲（`repulse`）**：若 8 秒内未发现 iPhone（`nekodrop` `looking.rs:37-38`），发 `0x200A [0x00]` 静默 **2.5 秒**（`beacon.rs:22`）再换随机地址/tag 重新 `0x200A [0x01]`（最多重试 2 次），给 iOS `sharingd` 制造新的唤醒上升沿；
   - **传输期暂停（`hold`）**：`/Ask` 通过进入 `/Upload` 后立即 `0x200A [0x00]` 关闭 BLE 广播（`beacon.rs:10`），避免 2.4 GHz / 单天线 PTA 仲裁抢占 Wi-Fi 空口；传输结束或退出时清理关闭。

---

## (d) `nekodrop-airdrop` vs `owly` 在 ARM64 Linux 上的选型与借鉴清单

### 1. 架构与许可证对比

| 维度 | `t4t5/owly`（已验证基线） | `zheznanohana/nekodrop`（`nekodrop-airdrop`） |
|---|---|---|
| **开源许可** | **MIT**（商业/嵌入/二次分发友好） | **GPL-2.0-only**（整 crate 直接链接具强传染性；其 `proof.rs` 亦改自 `owly` MIT） |
| **Linux AWDL / 无线层** | ✅ 完整自带：`owly-awdl`（sans-IO、`no_std` 友好）+ `owly-radio`（Linux `nl80211`/`AF_PACKET`/`awdl0` TAP） | ❌ **无 Linux 无线后端**（`qcaradio`/`mtkradio`/`iwxradio`/`rtw89radio` 均为 Windows C++ WinUSB/NDIS 插件，其中 `qcaradio` 面向 PCIe WCN7850 `qwz_awdl_cell`） |
| **BLE 唤醒实现** | `owly-cli/src/bluez.rs` 强依赖桌面 BlueZ D-Bus；但 `proto/ble.rs` 纯 Rust v3/v1 编码可直接复用 | `beacon.rs` 仅实现 WinRT（`#[cfg(not(windows))]` 直接返回 `"Bluetooth advertising needs Windows"`）；但状态机设计（`repulse` / `hold` / NRPA 轮换）极佳 |
| **上传内存与流控** | `driver/sender.rs` 在 `/Ask` **前**把整批文件压缩写入 `tempfile()`（`/tmp`），16 KiB 缓冲、固定 30 s `WRITE_TIMEOUT`、`TotalBytes: 0` | `sender/pipeline.rs` **双槽位有界内存流式 chunked `cpio -> DVZip` 上传**，真实 `TotalBytes`，写入 >80 ms 减半块长、连续 4 次 ≤10 ms 恢复，动态回执等待（上限 120 s） |
| **构建耦合度** | 纯 Rust、`owly-airdrop`/`owly-awdl` 可独立裁剪，已编出 `dist/arm64/` musl 静态二进制 | `Cargo.toml` 强依赖工作区 `nekodrop-transfer` 与 `nekodrop-appleid-tpm`，整 crate 移植到 ARM64 Linux 需剥离 Windows/TPM 耦合 |

### 2. ARM64 Linux（S5M2X 160 MiB RAM）具体采纳策略

**总原则：保留 `t4t5/owly`（MIT）作为 ARM64 Linux 的核心运行时（`owly-awdl` + `owly-radio` + `owly-airdrop`），不整包替换为 GPL-2.0-only 的 `nekodrop-airdrop`，而是按 MIT 洁净方式吸收 `nekodrop` 与 `Th0rgal` 补丁的 5 项关键改进：**

1. **必须吸收（高收益、解决机内硬伤）**：
   - **流式有界分块上传（源自 `nekodrop` `sender/pipeline.rs`）**：去掉 `owly` `/Ask` 前在 `/tmp` 生成整包临时文件的做法——S5M2X Linux 只有 160 MiB 总内存且 `/tmp` 为 tmpfs，批量发 24MP JPEG（15–25 MB/张）或 RAW 极易 OOM/爆盘；改为 2 槽位（每槽 128 KiB）流式 `cpio -> DVZip` + `Transfer-Encoding: chunked` + 真实 `TotalBytes`，并带写入 >80 ms 自动缩块退避。
   - **慢链路与长时隙空档容错（源自 `nekodrop` `sender.rs`/`control.rs` + `Th0rgal` 补丁 `0006`）**：写缓冲从 16 KiB 提到 64 KiB，放宽单次写超时与回执等待（动态 `max(基准, upload_elapsed / 5)` 上限 120 s），并妥善消费 `HTTP/1.1 100 Continue` 过渡响应（`nekodrop` `http.rs`），避免 AWDL 信道 6 / 44 慢链路误判超时。
   - **BLE 唤醒 `repulse` + `hold` 状态机（源自 `nekodrop` `beacon.rs` + `looking.rs`）**：以本报告 (c) 节的 `/dev/ttyUSI0` 原始 HCI 取代桌面 BlueZ D-Bus，保留 `owly` `BLE-5` v3 载荷（配 v1 回退），叠加“8 s 无应答则 2.5 s 静默重脉冲”和“进入 `/Upload` 后暂停 BLE 广播”的共存控制。
   - **单进程发现→发送耦合 + 证书钉扎 + `/Ask` 缩略图（源自 `nekodrop` `looking.rs` + `sender.rs`）**：把 Nova 当前拆成两进程的 `owly browse` / `owly send` 合并为单会话状态机，规避发现与点击确认之间 iOS 随机 MAC 轮换掉线，重连时校验对端 TLS 叶子证书一致，区分 `401/403` 拒收与 `408/504`/瞬时 EOF（12 s 内预 `/Ask` 重试），并在 `/Ask` plist 中携带 ≤96 KiB JPEG `FileIcon` 预览图。
   - **无 D-Bus / 无 Avahi 独立 mDNS（`owly` `mdns` feature + `Th0rgal` 补丁 `0004`/`0005` + `nekodrop` `mdns.rs` 节流）**：机内无系统级 Avahi/NetworkManager，直接使用内嵌 mDNS（500 ms 常规查询，进入大文件上传时降频 4 倍至 2 s，新对端出现立即触发重宣告）。
2. **明确保留自 `owly`**：
   - `owly-awdl`、`owly-radio`（含 `drivers.toml` 外部配置热重载机制）、`owly-airdrop` `proto/ble.rs` v3 编码、`--json` 行协议及 `Th0rgal` 补丁 `0003`（`renameat2` 回退，仅在接收落盘 exFAT/FUSE 时需要）。
3. **明确不采纳（来自 `nekodrop`）**：
   - Windows 无线插件（`qcaradio`/`mtkradio`/`iwxradio`/`rtw89radio`/`aicradio`）、WinRT BLE、`iphlpapi`、`nekodrop-appleid-tpm`、桌面 UI 及多品牌协议栈（OPPO/小米/QuickShare/华为）；
   - `application/zip`（仅单文件 ≥8 GiB 时需绕过 CPIO `odc` 大小上限，相机单张 JPEG/RAW 暂不需要，视频直发阶段再按需补齐）；
   - Contacts-Only Apple ID 身份链路（`identity.rs`/`proof.rs`）：机内 MVP 先走“所有人 10 分钟”免账号模式，避免在相机上托管 Apple ID 私钥。

---

## 参考证据索引

- **本地内核与配置**：
  - `/home/iwly/.cache/nova-build/m3/out/.config`（SHA-256 `9e74e1bede201a75d96fdb0e46d415b1d6c9c1eb15461d9fcf654e0083d46adc`）
  - `/home/iwly/.cache/nova-build/m3/linux-4.19.124/`：`arch/arm64/configs/pvc04v_MC8223X_defconfig`、`arch/arm64/boot/dts/socionext/pvc04v-MC8223X.dts{,i}`、`drivers/net/wireless/ath/ath10k/{Kconfig,core.c,mac.c,sdio.c}`、`drivers/bluetooth/{Kconfig,btqca.c,hci_qca.c,hci_ldisc.c}`、`drivers/mmc/host/sdhci-milbeaut.c`、`drivers/tty/serial/milbeaut_usio.c`、`net/mac80211/rate.c`、`include/linux/vermagic.h`
  - 项目实机导出与记录：[`stage1/kallsyms.txt`](../stage1/kallsyms.txt)、[`stage1/hj.py`](../stage1/hj.py)、[`research/airdrop.md`](airdrop.md)、[`research/m3.md`](m3.md)、[`sender/integration/m1.md`](../sender/integration/m1.md)
- **上游仓库**：
  - `Th0rgal/qualcomm-airdrop`：`README.md`、`docs/AWDL-SPEC.md`、`docs/NOTES.md`、`patches/0001`–`0006`、`scripts/gate0/nl80211_safe_probe.py`、`AirDropBleWake.kt`
  - `t4t5/owly`：`README.md`、`docs/SPEC.md`、`crates/owly-radio/drivers.toml`、`crates/owly-radio/src/native.rs`、`crates/owly-airdrop/src/{proto/ble.rs,driver/sender.rs}`、`crates/owly-cli/src/bluez.rs`、`LICENSE`
  - `zheznanohana/nekodrop`：`rust/crates/nekodrop-airdrop/{Cargo.toml,src/{beacon.rs,sender.rs,sender/pipeline.rs,looking.rs,mdns.rs,http.rs,zip.rs,proof.rs,netif.rs}}`、`qcaradio/src/qca_awdl.h`、`LICENSE`
  - `doubleloves/lumix-s5m2x-research`：`OpenHarmony/05-内核升级与无线驱动重写工程清单.md`、`OpenHarmony/drivers-and-kernel/{README.md,phase1-4.19-wireless/*}`、`OpenHarmony/01-架构与协议调研/{394,422}-*.md`、`etc_init.d_wlan_setting`
  - `Gordon-shin/lumix-s5m2x-research`：`docs/128-program结构与rootfs分析.md`
  - `torvalds/linux`（tag `v6.6`）：`drivers/net/wireless/ath/ath10k/{core.c,sdio.c,mac.c,htt_tx.c}`
