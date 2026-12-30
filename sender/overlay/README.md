# Nova 与 Lumix-Core 图层联调

采用 [Lumix-Core 源码快照](https://github.com/doubleloves/lumix-s5m2x-research/tree/853d3fb17f59bae5e9c07b6ad1b9eb3d5002f364/lumix-core)。构建脚本核对外部 core.c 和 lumix.h 的哈希。早期图层测试未改动上游代码。新增的菜单预览在临时副本应用文末所列改动。适配器只依赖 LX_API 1 的图层和录像状态能力。上游没有提供当前回放文件、按键输入、无线服务或应用启动接口。

## 数据流

Nova Send 增加可选的 -status。标准错误保留交互提示，标准输出仅写入一行一个事件，不包含路径、设备 ID 或接收端名称。默认模式不变。使用管道时应保持消费端运行，不能依靠图层接收事件作为文件已送达的证据。

- search、select、request 分别表示开始搜索、等待用户选择、调用发送命令。request 不保证手机已经弹窗。
- accepted 来源是 Owly 的接收确认。progress 1 至 progress 100 只表示字节进度。蓝色条走满后，仍需发送进程成功退出产生 complete 才会变绿。
- cancel 表示用户取消选择或确认，error 表示命令未完成。终态后拒绝新事件。流提前中断时测试宿主退出非零。
- 宿主在渲染线程两帧间调用 nova_update，下一次会话前调用 nova_reset。一次仅跟踪一笔传输，支持一笔多图。录像中、录像状态未知或画面过小时不生成矩形。测试仅校验绘制指令，尚未接入屏幕。

## 复测

以 sender 为工作目录。LUMIX_CORE 指向含上游两个文件的目录。使用 C11 编译器、Zig 0.14.1 和已有的 [ARM64 虚拟机环境](../README.md)，需设置 ARM_ROOT、QEMU_ARM、ARM_OWLY。使用当前源码构建的 nova-send，不使用旧版 BUNDLE。

```sh
make test build
bash overlay/build.sh
NOVA_OVERLAY=1 bash integration/vm.sh
```

宿主测试覆盖异常状态顺序、错误、取消、百分比越界和倒退、100% 后缺少完成事件。虚拟机使用 QEMU virt、Cortex-A53、无外置网卡，内部 veth 接收端自动接受合成样图。标准输入提供模拟选片和确认，命名管道传递事件。960×640 帧由测试宿主提供。NOVA_OVERLAY_PASS 只表示图层测试通过，ARM64_NOVA_PASS 还要求两张 JPEG 逐字节比对一致。禁止将测试自动接收逻辑用于真实设备。

## 按同机型菜单注册第三个插件

2026-12-30。固定 doubleloves/lumix-s5m2x-research 的 853d3fb17f59bae5e9c07b6ad1b9eb3d5002f364 版本。上游 [设备端构建清单](https://github.com/doubleloves/lumix-s5m2x-research/blob/853d3fb17f59bae5e9c07b6ad1b9eb3d5002f364/lumix-core/device/Makefile#L8)把 thirds 和 rec_border 编入程序。[菜单源码](https://github.com/doubleloves/lumix-s5m2x-research/blob/853d3fb17f59bae5e9c07b6ad1b9eb3d5002f364/lumix-core/device/src/lxmenu.c#L264-L272)初始化时注册，逐帧根据开关启用图层。运行中的宿主负责提供帧和键盘输入。作者的设备端菜单验证环境见[原项目说明](https://github.com/doubleloves/lumix-s5m2x-research/tree/853d3fb17f59bae5e9c07b6ad1b9eb3d5002f364/lumix-core#readme)。

[菜单改动](lumix-menu.patch)只应用到构建目录的副本。在「监看辅助」增加默认关闭的 Nova 传输进度，打开时喂入到 50% 的测试事件，关闭后重置。录像时仅隐藏 Nova，保留原有录制红框和三分线。这个菜单预览没有连接发送进程、按键硬件或相机 USB。上游代码声明见 [LUMIX-CORE-LICENSE](LUMIX-CORE-LICENSE)。

在项目根目录运行。LUMIX_CORE 需指向该版本的完整 lumix-core 源码，另外需要 Python 3 和 Pillow、C 编译器、GNU make、patch、nm、Zig 0.14.1、qemu-aarch64 与 ffmpeg。NOVA_FONTS 所在目录应提供 NotoSansSC_400Regular.ttf、NotoSansSC_700Bold.ttf。本次使用 [Noto Sans SC](https://github.com/notofonts/noto-cjk/tree/main/Sans/SubsetOTF/SC) 的 Regular 与 Bold OTF，按上游固定输入名提供，只生成默认主题的字体和菜单数据。不打包上游的可选角色素材。

```sh
LUMIX_CORE=/path/to/lumix-core NOVA_FONTS=/path/to/fonts bash sender/overlay/menu.sh
python3 -B console/build.py
```

- 构建时核对菜单、内核接口、资源生成器和两个示例插件的哈希。nova.c 的测试主函数和标准库头仅在 NOVA_LAB 启用。dist/nova-lx-arm64.o 是供静态链接的目标文件，未定义符号应为空。不能用作机身安装程序。
- test-menu.sh 驱动实际 lxhost 的菜单按键，检查启用后 3 条绘制指令，录像时 0 条，恢复后 3 条。关闭后的菜单与初始画面逐字节相等。全屏录像中 Nova 开关不改变画面。
- ARM64 用户态模拟运行和本机 lxhost 的开启、关闭、录像三张 960×640 帧逐字节相等，输出 NOVA_ARM_MENU_PASS。网页 #plugin 展示由这些帧生成的 PNG。以上结果没有证明原厂系统可以启动该宿主。
