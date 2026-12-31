# Lumix Nova · 机内 AirDrop

在 LUMIX DC-S5M2X 回放时选中一张 JPEG，按键选择附近的 iPhone，对方接受 AirDrop 后，原图进入「照片」。发送时拔掉 USB，无需电脑、路由器、互联网或手机伴侣应用。

**研发中，暂无可安装版本。相机直发成功 0 次。** 首台验收设备为国行 DC-S5M2X，原厂固件 2.7（0274）。

## 离真机直发还有多远

| 环节 | 已有结果 | 真机还要验证 |
|---|---|---|
| 机内运行 | 0274 上观察到命令执行 | 断开 USB 后独立运行 Nova，退出并恢复原厂功能 |
| 无线直连 | [模拟网卡](sender/integration/hwsim/README.md)已完成 AWDL 发现和 JPEG 字节比对 | 机身 QCA9377-3 能否与 iPhone 建立直连 |
| 回放选片 | [发送端](sender/README.md)已模拟双卡同名选片 | 屏幕所选照片与卡槽、文件准确对应 |
| 接收原图 | [Linux 主机调用 Owly](sender/integration/m1.md)已向实体 iPhone 发送测试图 | 机身发出原图，验证入库与文件完整性 |

下一步先验证[机内独立运行和无线直连](PLAN.md)，再联调选片、发送和取消。只做只读诊断或经核验的易失性运行。禁止刷机和持久写入。

## 无需相机的本地测试

Linux 下需 Go 1.22+、支持竞态检测的 C 工具链、Python 3、Bash 和 POSIX shell。

```bash
(cd sender && go test -race -count=1 ./... && go vet ./...)
python3 -B -m unittest discover -s radio-gate
```

[English](README_EN.md) · [真机验收](PLAN.md) · [参与贡献](CONTRIBUTING.md) · [Owly 许可](sender/integration/OWLY-LICENSE) · [Lumix-Core 许可](sender/overlay/LUMIX-CORE-LICENSE)
