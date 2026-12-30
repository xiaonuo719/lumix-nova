# Gate 0b / 1a / 1b 无线验证

当前已做离线测试。没有真机驱动切换或独立空口实测。程序默认不发射无线测试帧，不改变信道。以下预演不需要设备。

```sh
python3 -B radio-gate/probe_nl80211.py --mode list --dry-run
sh radio-gate/run_gate1.sh --dry-run --rawmode 1 | python3 -B radio-gate/evidence.py
sh radio-gate/rf_oracle_capture.sh --dry-run
python3 -B -m unittest discover -s radio-gate -p 'test_*.py' -v
```

## 本地能力

`probe_nl80211.py --mode list` 只调用本机 iw，选项 `--iface wlan0` 限定对应的 phy，`--sample 文件` 读取已脱敏的 iw phy 文本。只输出模式白名单和 2437、5220、5745 MHz 的限制。缺少信道或未显示限制均不能推断允许发射。

`--mode action` / `--mode data` 构造 Apple `00:17:f2` AWDL PSF Action 帧（`fc=0x00d0`）与无关联 `0x0088` QoS Data 帧，经 `NL80211_CMD_FRAME` 发送（`--iface` 必填，频率仅允许 2437、5220、5745，`--count` 限 1–100）。没有 `--tx-confirm` 一律拒绝；`--dry-run --tx-confirm` 只输出帧长等计划信息（不含 MAC），不触碰设备。实际发送前必须确认本机接口非原厂无线业务占用，只看计数器不能判定 GO/NO-GO。帧布局与 nl80211 流程参考 [Th0rgal/qualcomm-airdrop](https://github.com/Th0rgal/qualcomm-airdrop) 的 `scripts/gate0/nl80211_safe_probe.py`（MIT，Copyright (c) 2026 Thomas Marchand），已改为固定信道白名单、强制确认与脱敏输出。

## 临时模块验证

[run_gate1.sh](run_gate1.sh) 默认预演，显式 --dry-run 始终优先。--simulate-failure ath 可预演中途失败。脚本把 --rawmode 0 映射至实际模块参数 frame_mode=1（native Wi-Fi），把 --rawmode 1 映射至 frame_mode=0（raw）。脚本只在已获支持的本地实验环境运行，不提供机身启动入口。

--apply 会中断原厂无线栈，禁止在 NAS 上运行。必须有独立本地控制台、已确认的国行 0274 机身、已停用的无线业务和已核实使用默认参数的原厂模块。NOVA_CONFIRMED_BUILD 与 NOVA_STOCK_DEFAULTS_VERIFIED 分别是现场确认的版本和默认参数声明。脚本还核对主板、内核、SDIO ID、接口状态、tmpfs、原厂模块文件及校验和。当前未核实这些前提。脚本要求 /tmp/nova-kmod.tar.gz 与本次已审计的归档哈希相同，重新构建后须重新审计。固件须预先可读且匹配包内 firmware.sha256，脚本不安装固件，不改动 /lib/modules。机上需有 Python 3、iw、kmod 及脚本中的常用系统工具。

预检完成后在 /tmp 暂存原厂模块，退出时逆序卸载试验模块，按 cfg80211、mac80211、wlan 恢复原厂模块。--seconds 为加载后等待时间，默认 10 秒。EXIT、HUP、INT、TERM 触发清理，掉电、内核故障或 SIGKILL 无法触发。退出码 3 表示回滚异常，保留临时文件及锁并停止重试。模块恢复后仍需独立核对拍摄、回放、无线服务与退出状态。标准输出仅为零值 JSONL 模板，必须同时核对退出码。

## 脱敏观察

[rf_oracle_capture.sh](rf_oracle_capture.sh) 只统计已知实验设备。通过环境变量 NOVA_CAMERA 和 NOVA_PEER 提供两台实验设备各自的当前单播地址。不要把实值写入仓库或日志。--pcap 文件读取带 radiotap 信道字段的经典 pcap，不支持 pcapng。--iface 指定已配好的独立 Linux monitor 接口，依赖 tcpdump 和 timeout，默认 15 秒。脚本经管道读取截短帧，不保存抓包。仅在自有隔离实验链路使用。--source camera 仅用于机身接收端实际记录，默认 observer 用于独立观察端。一次仅核对同一机身、固件、驱动和实验窗口。

- camera 的 monitor_rx 统计来自指定对端的 PSF/MIF。
- observer 的 action_tx 统计来自目标的 PSF，data_tx 限定实验 BSSID 及目标到指定对端的 QoS Data。
- 对端发往目标后 2 ms 内紧邻的同信道 ACK 只在标准错误报告候选数量。控制帧没有发送地址，不能自动判定由目标硬件发出。独立复核后才可填写 hw_ack。
- 不支持的频率、缺少频率的记录及标记为坏 FCS 的帧不计入。计数可能包含重传。零值不足以判定 NO-GO。

[evidence.py](evidence.py) 每行接受一个 JSON 对象，例如合成输入 `{"channel":6,"source":"camera","kind":"monitor_rx","count":1}`。分别保存同次实验的脱敏统计，在主机使用 `cat camera.jsonl observer.jsonl reviewed.jsonl | python3 -B radio-gate/evidence.py`。只有同一信道四项均有记录才提示复核，不自动判定 GO。
