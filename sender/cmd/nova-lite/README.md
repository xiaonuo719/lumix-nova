# Nova Lite · 历史回环实验

此实验已停止扩展。原生 AirDrop 主线见 [Nova Send](../../README.md)。复测原版客户端时需另备未随仓库分发的 `dist/vg/client.py`，版本记录见 [M3](../../../research/m3.md)。

本程序用于验证 VividGate Lite v1.0-rc1 手机端接口，运行环境为 Linux amd64 或 ARM64。包中没有 S9 安装程序、机身固件或照片。服务仅监听 127.0.0.1，两分钟后退出，也可以用 Ctrl+C 结束。此限制下 iPhone 无法从热点直接访问。

在解压目录核对校验和并运行合成图自检。

```sh
sha256sum -c SHA256SUMS
./nova-lite-arm64 -self-test
```

在测试机上可将程序名替换为 nova-lite-amd64。仅向程序提供用于测试的目录。示例路径为占位符。

```sh
./nova-lite-amd64 -dcim /test/card1/DCIM /test/card2/DCIM
```

程序仅读取明确选择的一个或两个 DCIM 目录及其直接子目录。最多 8192 个 JPEG、MOV 或 MP4 文件。默认每秒扫描，两次扫描文件身份、大小、修改时间一致后发布。文件系统变化触发 SSE 刷新。扫描失败返回 HTTP 503。客户端通过 /api/ping、/api/list、/api/thumb、/api/file 和 /api/events 交互。文件名使用别名，原图和视频保留原有内容及元数据。仅生成 JPEG 缩略图，限制 26 MP 和 64 MiB。两次扫描一致无法保证拍摄已经结束。

## 实况配对

默认只显示独立文件。-pair-stems 开启同卡同目录同名 JPEG 和单个视频的拍后配对。该模式根据文件名推测，仅用于已经确认配对的测试素材。

使用 -ledger 时，程序从标准输入读取一份 JSON 数组，读取结束后启动服务。照片和片段均需位于同一卡的同一子目录，路径相对 DCIM。card 按命令行目录顺序从 1 开始。提供 past 表示快门前，future 表示快门后，同时提供表示居中。数组最多 32 条、64 KiB，配对视频最大 400000000 字节。每个文件仅可参与一组。-ledger 和 -pair-stems 互斥。

```sh
./nova-lite-amd64 -dcim -ledger /test/card1/DCIM <<'JSON'
[{"card":1,"photo":"100TEST/P1000002.JPG","past":"100TEST/P1000001.MOV","future":"100TEST/P1000003.MOV"}]
JSON
```

记录仅覆盖启动时已存在的文件。机身真实拍摄事件与回放位置尚未接入。客户端负责实况封装，合成测试在调用 PhotoKit 前停止。桌面端拼接使用 ffmpeg，iOS 端无外部 ffmpeg 时原版客户端可能只取前段，须另行实测。

## 仓库复测

在项目根目录执行以下命令。客户端脚本使用本地 dist/vg/client.py 和合成素材。设置 QEMU 为 qemu-aarch64 路径可复测 ARM64 服务。完整虚拟机需要配置 ARM_ROOT 和 QEMU_ARM，可通过 KERNEL 指定另一个内核。

```sh
make -C sender test lite-build
(cd sender && go test -race -count=1 ./...)
python3 -B sender/integration/lite-client.py
python3 -B sender/integration/lite-gallery.py
bash sender/integration/lite-vm.sh
```
