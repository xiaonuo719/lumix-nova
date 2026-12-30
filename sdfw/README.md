# sdfw · S5M2X V2.7 固件重打包：把 Lumix-Core / Nova 插件放进相机 rootfs

目标：生成一个 **V2.7.5 官方格式 UPD**，写进相机后正常开机，`/etc/init.d` 自启动带
Nova 第三插件（「监看辅助 → Nova 传输进度」）的菜单宿主。放 SD 卡、走相机自己的
更新器刷入，**不需要连接电脑刷机、不需要动 U-Boot / loader1 / kernel / compress_pr / EEPROM**。

## 改了什么、没改什么

| 对象 | 是否改动 | 说明 |
|---|---|---|
| `program` 内 rootfs0（slram0，3.33 MiB） | ✅ 改 | 加 `/etc/init.d/S99lumix-core`（或追加到 `rc.local`），开机自启 |
| `program` 内 rootfs1（slram1，挂 `/mnt/rfs2`） | ✅ 改 | 加 `/bin/lumix-core`（aarch64 静态 ELF，含 Nova 插件；约 421 KiB） |
| `program` 内 RTOS / U-Boot / kernel / DTB | ❌ 字节不变 | 描述符允许时只移动 rootfs1 起点，内容原样 |
| `loader1` / `compress_pr` / 其余 56 个组件 | ❌ 字节不变 | 直接沿用原密文 |
| UPD 版本字段（0x1C/0x1E/0x2BC/0x2BE） | ✅ 0x0274 → 0x0275 | 更新器要求升版本 |
| 组件 SHA-256 / 整包 CRC32 | ✅ 重算 | 明文哈希写在目录里，可任意重算 |
| ECDSA 签名（0x220） | ❌ 原样保留 | 目录变了所以签名已失效；**依赖 `eep_fix+0x1801A` policy=1 跳过验签** |

为什么不是"SD 卡启动引导"：上游 262 已实测，S5M2X 的 SD 启动（路径 A）只换
`KERNEL.BIN`/`DTB.BI`，rootfs 仍由 loader1 从 NAND 预载，插件进不了系统；要改
U-Boot（`program` 内 309 KiB）且真机 SD 时钟未验证。改 rootfs 更短、改动面更小。

## 已验证（离线，无需相机）

- 官方 `S5m2XV27.bin`：58 条记录、CRC32 正确、与文档 SHA-256 `58603257…474a` 一致。
- 无改动重打包：输出与官方包**逐字节相同**（`Upd.finalize()` 往返）。
- 5 轮 AES-128-CBC：NIST AES-128 向量通过；与上游 `blindkey/lumix_aes5.py` 多尺寸逐字节一致。
- `program` 描述符解析 / 子镜像替换 / 根盘增长时后续子镜像自动前移，合成测试通过。
- squashfs 解包 → 注入宿主 → 重压 → 再解包，合成测试通过。
- 合成固件端到端（加密 `program` → 改两处 rootfs → 重加密 → 重算 SHA/CRC → 重读校验）通过。
- `dist/lumix-core-nova-arm64.elf` 可复现构建（两次构建 SHA-256 相同，421,096 B）。

## 还没验证（必须真机）

1. 服务模式只读 4 KiB 取 AES key（`blindkey fetch`，约 8 秒，只读）。
2. 相机更新器是否接受 policy=1 + 失效签名 + 版本 0x0275 的自制包 → 用"只改版本"的
   测试包先问（见下，零内容风险）。
3. rootfs 自启动后菜单与相机 UI 的显示/按键共存（上游只在模拟器里跑过）。

## 三步操作

### 0. 前置

- 相机：DC-S5M2X，固件 **V2.7（0x0274）**，满电，一张格式化的 SD 卡。
- **确认 policy=1**：服务模式 `ROM BACKUP` 导出 F 区 TXT，`Hc00` 行第 14 个值是 `0001`
  （即 `eep_fix+0x1801A == 1`）。注意：**每次装完包 policy 可能被复位为 0，下一次装包前要重新置 1**。
- 工具：`python3`、`squashfs-tools`（`unsquashfs`/`mksquashfs`）；重编宿主才需要
  `pip install ziglang==0.14.1` 和 Noto Sans CJK SC 字体。

### 1. 取 AES key（只读，服务模式）

相机：关机 → P 档 → 单拍 → 按住 `PLAY + AF-ON` 拨电源 → 出现 `04DA:2370`。

```bash
cd <doubleloves 仓库>/杂项/tools/blindkey
python3 -m pip install -r requirements.txt
python3 blindkey.py probe
python3 blindkey.py fetch --window window.bin --window-len 4096
python3 blindkey.py scan --window window.bin --pkg /path/S5m2XV27.bin --key-out aes.key
# 期望：fingerprint 1948cf9f9517602f / all 58 components verified
```

`aes.key`（`key=<32 hex>`）留在本地，**不要提交、不要发群**。

### 2. 先刷"只改版本"测试包（零内容风险，证明刷机链）

官方 V2.7 与测试包只差 **8 个字节**（4 处版本 + CRC32），组件内容全部一致：

```bash
cd lumix-nova
python3 -B -m sdfw.build bump --fw /path/S5m2XV27.bin \
    --out dist/S5m2XV27.bin --version 2.7.5
```

把 `dist/S5m2XV27.bin` 放 SD 根目录 → 相机菜单：设置 → 版本显示 → 固件更新。
- 被拒绝/无反应：什么都没写，回来查包结构。
- 接受并重启：版本显示 `2.7.5` → 说明更新器接受自制包、签名被跳过、写入链正常。
  之后再装官方 V2.7 可回滚（或直接用成品包覆盖）。

### 3. 生成并刷入成品包

```bash
cd lumix-nova
python3 -B -m sdfw.build build \
    --fw /path/S5m2XV27.bin --key-file /path/aes.key \
    --host dist/lumix-core-nova-arm64.elf \
    --out dist/S5m2XV27.bin --version 2.7.5
```

脚本会打印 `program` 7 个子镜像、两次 squashfs 尺寸、`program` 新 SHA-256，
并重新解析输出包逐组件校验（58/58）。把 `dist/S5m2XV27.bin` 放 SD 根目录，
走和上一步相同的菜单更新。重启后：
- 正常开机、UI 正常 → 打开菜单 →「监看辅助」应有 6 项，最后一项 **Nova 传输进度**；
- 黑屏/无 UI 但 RTOS 取景仍在 → Linux/rootfs 有问题：用原版 V2.7 包重刷（更新器仍在
  `compress_pr` 里，未被改动），或走 RTOS 紧急 `.upd` 通道（见下）。

## 风险与回滚（直说）

- **唯一不可逆的是写 `program` 时断电**（46.9 MiB，几十秒到几分钟）。满电、不拔卡、不操作。
- 这次只改了 rootfs 两个 squashfs；`loader1`、`compress_pr`、RTOS、U-Boot、kernel 字节不变。
  Linux 起不来时 RTOS 仍在、官方更新器仍在 `compress_pr` 里 → 正常情况可用官方 V2.7
  包装回；更极端情况有 RTOS 早期 `.upd` 全分区通道（拨盘第 6 档 + `Playback` + 半按快门
  开机，扫 SD 根目录 `MC8223X.upd` / `MC8223Xe.upd`，版本门槛清零；QEMU 验证过，真机未验）。
- 写坏 `compress_pr` / `loader1` 才是无软件恢复；本方案不碰它们。
- 自启动的菜单宿主若与相机 UI 抢显示：它是后台进程，异常退出不影响相机；重启或重刷官方包即可撤销。

## 文件

| 文件 | 作用 |
|---|---|
| `aes5.py` | 松下 5 轮 AES-128-CBC（nr=5，末轮无 MixColumns），纯 Python |
| `upd.py` | UPD 容器解析 / 解密 / 重打包 / 校验 |
| `program.py` | `program` 16×32B 描述符表、子镜像读写、自动重排 |
| `rootfs.py` | squashfs 解包、注入 `/bin/lumix-core`、自启动、重压（LZO 128K `-noI`） |
| `build.py` | CLI：`info` / `extract` / `bump` / `build` |
| `host/build_host.sh` | 可复现构建 aarch64 菜单宿主（上游 `lumix-core` + `sender/overlay/lumix-menu.patch`） |
| `tests/test_sdfw.py` | 离线单测 9 项 |

```bash
python3 -B -m unittest discover -s sdfw/tests -p "test_*.py" -v
LUMIX_CORE=<lumix-core> NOVA_FONTS=<fonts> ZIG=<zig> bash sdfw/host/build_host.sh
```
