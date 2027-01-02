# 构建和验证 7.3.5-picasso-r3

[首页](../README.md) · [实测记录](validation.md) · [源码与许可](sources.md) · [发布文件](https://github.com/Wzhhhh123/picasso-linux-desktop/releases/tag/v0.2.0-alpha.1)

`prepare --ubuntu` 会下载已校验的内核。下面面向需要复核源码的开发者，均在 **x86‑64 Linux 构建机**上操作，不需要连接手机。生成的 `Image` 不能单独刷入 boot。实际的手机启动文件还需要引导前缀、EFI、内外设备树、对应的 initramfs、密钥和本机存储绑定。

## r3 为什么修改触控和 CPU 配置

旧内核曾出现一个 CPU 的计时不再推进、RCU 等待和网络锁阻塞。另一次 Ubuntu 试启动中，触摸控制器的 GENI SPI 传输超时，随后整机重启。它们可能有不同原因。r3 同时改动了内核和稳定性策略，不能用一次长时间运行推断故障的唯一根因。

- 从 [boot223 的配置和 40 个设备补丁](https://github.com/minhtritt1996/picasso-linux/tree/11fe23fde1c57903c0395a119b8d0b91ade51a96/patches/linux)出发，基于 Linux 7.3.5。启动容器沿用 boot223 的板级 DTB，只重算 initrd 的起止地址。源码编译得到的 `board.dtb` 用于比对。
- [Novatek 补丁](../tools/nvt-fifo.patch)保留经过 SRAM 读回验证的 64 字节固件写入。r2 尝试缩短写块时固件校验失败。触摸报告只读取实际解析的 10 × 6 字节，加上命令和占位共 62 字节，放入 GENI 的 16 字 FIFO。一次读取完整触点，串行化诊断读取，取消原始触点转储。
- [Kryo 补丁](../tools/kryo-silver.patch)将参考机上观察到的 Silver 核心修订版加入重复 TLBI 同步的匹配范围。启用 `ARM64_ERRATUM_1286807` 和 `ARM64_ERRATUM_2441007`。这是实验性的规避措施，没有证实某个勘误就是卡死原因。
- 8 核、250 Hz、动态抢占，默认 `PREEMPT_LAZY`。内建 UHID、HIDP、FUSE、uinput，使用单独构建的 `qcom-wdt.ko`。启动后由[硬件看门狗服务](../ubuntu/lib/picasso-watchdog)和[系统监测](../ubuntu/lib/picasso-health)协作尝试恢复，行为及局限见[故障处理](recovery.md)。

## 推荐的离线复现方法

参考环境为 Ubuntu 24.04、交叉 GCC 13.3、binutils 2.42。准备至少 8 GiB 磁盘，选普通用户独占、路径不带空格的目录。联网时装好依赖。只有安装软件包需要管理员权限。

```bash
sudo apt update
sudo apt install build-essential gcc-aarch64-linux-gnu binutils-aarch64-linux-gnu libc6-dev-arm64-cross \
  flex bison bc libssl-dev libelf-dev libncurses-dev dwarves python3 curl \
  patch xz-utils gzip cpio device-tree-compiler qemu-system-arm qemu-user
```

从本版 Release 取 `linux-7.3.5.tar.xz`、`picasso-r3-sources.tar.gz` 和 `SHA256SUMS`，放到同一个新目录。在发布页独立核对摘要。以下命令只使用本地文件，请保持 `build-r3` 尚不存在。

```bash
sha256sum -c --ignore-missing SHA256SUMS
tar -xzf picasso-r3-sources.tar.gz
(cd picasso-r3-sources && sha256sum -c INPUTS.sha256)
JOBS=4 bash picasso-r3-sources/tools/rebuild-r3.sh picasso-r3-sources linux-7.3.5.tar.xz build-r3
python3 -IB picasso-r3-sources/tools/test-nvt.py --tree build-r3/linux-7.3.5 --arm64
```

[脚本](../tools/rebuild-r3.sh)会检查 Linux 归档、补丁顺序和配置，核对应用补丁后的 NVT 文件，先运行本地触点测试，再编译并比对下列六项产物。`JOBS` 可以调低。不同工具链会改变配置或二进制输出。校验不符时保留差异，不要替换安装器的校验值或混用模块。

本版发布前在空的构建目录中，只用这两个归档离线重建了六项产物，逐项比较 SHA‑256 均一致。用重建源码里的触点函数再次执行 ARM64 测试也已通过。

```text
f51ea78b70778cf8ce2f66778f262b88c86aaff2ab9297265ef794544f30cb10  Image
e6656b74d321616b45d9598af482f4704c358d84fa8a3d413cf61085ada87b4d  picasso.config
ab4c3c55116bc55344bf46029bf12db34158108a782d1e11bf1568fada010117  board.dtb
77dbabbc2996a2d7b8bc963d0084a3607c429fb852fbeda505e5213f057a5b80  qcom-wdt.ko
1bccf3544e7796c8d303a0288547199e4f41ba433e07cae8b3c9985b563c1985  modules.builtin
d279cd33708b0970f4105898acda21c3946c240014f7c4bbf2ef78d8a2ac7daa  modules.builtin.modinfo
```

## 从 boot223 重新推导配置和运行虚拟机

另一条路径从[锁定的上游输入](../src/picasso/artifacts.py)下载 boot223、Linux 和设备补丁，提取 IKCONFIG，重建 `.config`，保留 `changes.diff`。在全新项目源码目录执行。两个历史脚本的默认值仍是实验版 r1，务必指定 `r3`。

```bash
JOBS=4 bash tools/build-r1.sh r3
bash tools/test-r1.sh r3
python3 -IB tools/test-nvt.py --arm64
```

[虚拟机测试](../tools/test-r1.sh)只使用无磁盘、无外网的 QEMU virt、8 个 Cortex‑A76 核心和临时 RAM 系统。模拟板预留了上游日志区，并跳过两处真机引脚寄存器初始化。**不要把这些模拟参数带到手机。** 预期结果包括以下内容。

```text
UHID OK: 32 mouse/keyboard cycles, 1024 input reports verified on evdev
R3 OK: FUSE, uinput, watchdog module load and unload (no hardware)
PASS: ARM64, 8 CPUs, UHID, HIDP, IPv6, loopback Dropbear, gzip, RCU
```

[触点测试](../tools/test-nvt.py)从实际驱动提取报告解析函数，把模拟的按下、移动、重复和抬起交给它处理。虚拟 UHID 测试检查相对位移及非文字 F13 事件。两者都不能证明实际触屏电气时序或蓝牙射频连接稳定。单独验证模拟板上的模块装卸也不能证明真机会在所有卡死下自动复位。

## 从 boot 重启时的触控初始化

参考机从 fastboot 临时启动时 FW01 正常扫描。写入同一个镜像后，有些普通重启会让 G7A 的 DCS 电源状态停在 `0x0c`，控制器上传后报告 `CRC flags 0x21`、ILM 读回不符和 `0xa0`。即使已经存在输入节点，也可能还没有触点。单纯再次上传没有恢复。用 Mutter 关闭再开启显示后，面板状态变成 `0x9c`，下一次固件校验及扫描恢复。这个现象和原先 GENI SPI 传输超时分开记录。

[开机检查](../installer/noble-touch-start.py)和[服务单元](../installer/picasso-touch-start.service)由 `stage --ubuntu` 装入新根。只在启动前 105 秒内检查指定机型、内核、面板日志、固件身份和失配状态。它要求 SPI、RCU 和 ext4 计数正常，GNOME 已空闲、亮屏，且没有 IRQ 或触点。仅在固件上传之间的窗口通过普通用户会话请求一次 DPMS 关屏和亮屏。发生异常时尝试恢复亮屏。不会直接写面板寄存器，也不会为此重启手机。没有安全窗口时会跳过，[排查方法](recovery.md)中列出了相应日志。

## 电量和充电限制

在上述重建目录的 `drivers/power/supply/qcom_pm7250b_charger.c` 中，`pm7250b_bat_get_property` 将电池存在、健康、额定容量和满充容量按固定值报告。`capacity` 依据充放电电流补偿后的电压和 25 °C 曲线估算。负载突变时显示值会跳变，不能据此推算电池损耗、续航或实际充满时间。该接口没有提供电芯温度，`aoss0` 是芯片侧传感器。

文件开头的注释没有反映后续的充电调整代码。`pm7250b_chg_tune_fast_charge` 在初始化和约 20 秒一次的工作函数中调用，会请求启用自动协商。在识别为 QC、DCP 或 CDP 的电源上，它可能尝试把低于目标的输入和电池充电电流限制分别提高到 3 A 和 3.5 A。寄存器目标值无法证明真实电流或协议已经协商成功。没有在这些电源上验证相应行为和保护机制。只记录了[电脑 USB 供电下的电池端实测](validation.md)，未对快充、过温保护或电池安全作出认证。请勿自行提高限值。

几个容易误解的读数如下。

- 估算的开路电压达到 4.382 V 或充电状态为 `Full` 时，驱动都可以给出 100%。`Full` 对应硬件的 `TERMINATE` 或 `INHIBIT` 状态。`charge_type=Fast` 同时包含 `FULLON` 和 `TAPER` 两个阶段，不能据此判断 QC 协议或 USB 输入功率。
- 参考机的 PM7250B 充电器设备树节点没有 `power-supplies` 属性。驱动仅在该属性存在并获取电量计引用后才执行软件阈值判断。即便系统展示了 `charge_control_start_threshold` 和 `charge_control_end_threshold`，也不能依赖这两个数值自动停止充电。此次检查只读取了状态和设备树，没有修改充电配置。

内核修改按 [GPL‑2.0‑only](../tools/COPYING.kernel)提供，各上游文件保留原有许可。
