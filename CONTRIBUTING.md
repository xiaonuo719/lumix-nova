# 参与 Lumix Nova · Contributing

项目只接受以相机原生 AirDrop 为目标的功能。请先对照 [研发计划](PLAN.md) 与 [当前证据](README.md)，区分主机、虚拟机和相机结果。

Our focus is direct camera-to-iPhone AirDrop. The following briefs describe open research questions. Please check for an existing discussion before opening an issue.

- [原厂系统临时运行 · Stock firmware runtime](docs/issues/runtime.md)
- [无线兼容性 · AWDL compatibility](docs/issues/wireless.md)
- [回放选片 · Playback selection](docs/issues/playback.md)

## 报告结果 · Evidence

请注明机型、固件、提交版本、测试环境、预期与实际结果、退出后状态。区分发现设备、用户接受、发送完成、照片入库和原图一致性。失败和未测也请分别记录。

Include model, firmware, commit, environment, expected and observed behavior, and post-test recovery. Report discovery, acceptance, transfer, receipt in Photos and byte comparison separately. Distinguish failures from untested steps.

## 隐私与安全 · Privacy and safety

只做只读诊断或经核验的易失性运行。禁止刷机、写入 NAND、EEPROM、Flash 或存储卡。只提供脱敏摘要和合成样例。

Use read-only diagnostics or verified volatile execution. Avoid persistent writes, including memory cards. Omit serial numbers, MAC addresses, credentials, private photos, firmware binaries, raw captures and unfiltered logs.

## 代码贡献 · Pull requests

请从仓库根目录运行[离线测试](README.md#无需相机的本地测试)，说明改动范围、结果和未覆盖项。补丁请注明上游版本和授权来源。

Run the [offline tests](README_EN.md#offline-tests). Describe scope, results and untested cases. Cite upstream revisions and license terms for third-party material. Keep [Owly](sender/integration/OWLY-LICENSE) and [Lumix-Core](sender/overlay/LUMIX-CORE-LICENSE) notices intact. A repository-wide license for original work has not yet been selected.

## 范围与历史 · Scope and history

提交请说明改动验证了哪一步机内直发流程。保留必要的依赖版本、许可和可复现测试。历史调研、旁支实验和完整来源说明见[精简前的快照](https://github.com/xiaonuo719/lumix-nova/tree/2f2049790231cc8132784b8093916ccc7d4b0080)。请勿提交原始抓取、固件、符号表或第三方源码镜像。
