# DC-S5M2X 0274 无线模块离线核验包

目标为 4.19.124 SMP mod_unload modversions aarch64。仅供离线核验。没有机身加载入口、自动装载或持久安装步骤。不要在 NAS 加载这些模块。ABI 匹配无法证明板级供电、固件、射频或卸载恢复可用。

在项目根目录运行 bash radio-kmod/build.sh。需要已有的 ~/.cache/nova-build/m3 内核源码、配置、bison、flex 和 m4。工具包按 sources.sha256 提取到项目 .tmp/radio-kmod。机身 ABI 表缺失时脚本停止打包。bash radio-kmod/read-crc.sh 仅在核对 USB ID、机型、固件、内核和表边界后，用只读 Docker 会话复读模块 CRC。python3 -B radio-kmod/audit.py 复核导出和版本依赖。修改内核源码或配置后应完整重建。

候选固件来自 Debian firmware-atheros 20230210-5 的 ath10k/QCA9377/hw1.0。firmware-sdio-5.bin 标识为 WLAN.TF.1.1.1-00061-QCATFSWPZ-1w。该标识仅属于候选文件。board-2.bin 与固件均留在 .tmp，未打入包。尚未确定板级数据、原厂固件构建串或实际 SDIO ID。
