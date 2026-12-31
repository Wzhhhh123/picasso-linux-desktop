# 独立构建和检查实验内核 r1

[项目首页](../README.md) · [实测范围和已知问题](validation.md) · [源码与许可](sources.md)

这是一项用于排查整机卡死的内核实验。**正常安装继续使用上游 boot223。** 用本页命令只会在开发电脑上下载校验过的材料、交叉编译并启动一个无磁盘的 QEMU 虚拟机。无需连接手机，产物不含手机的触控固件、EFI 引导链、配对密钥、用户文件系统或可直接刷入的 Android boot 镜像。

## 实验动机

参考机不同启动中出现过 CPU 的本地计时器不再推进、RCU 等待、GPU hangcheck 和跨设备带宽请求等待。仅看这些记录无法确定最先出错的部件。这一版把几项备选条件组合起来，适合先筛选是否值得进一步做单变量实验。

- 采用 Linux 7.3.5、[boot223 对应的补丁序列](https://github.com/minhtritt1996/picasso-linux/tree/11fe23fde1c57903c0395a119b8d0b91ade51a96/patches/linux)。从经过 SHA-256 核对的 boot223 ARM64 `Image` 中提取 `IKCONFIG`，核对解压结果与参考内核 `/proc/config.gz` 解压内容相同。
- 启用 `ARM64_ERRATUM_1286807` 和 `ARM64_ERRATUM_2441007`。对参考机的 Kryo 4xx Silver 修订版尝试沿用重复 TLB 失效同步。修改位置见 [kryo-silver.patch](../tools/kryo-silver.patch)。Linux 的 `arch/arm64/Kconfig` 解释了两个 ARM 勘误。Kryo 型号匹配是实验假设，尚无证据证明参考机卡死由该勘误造成。
- 配置为 8 核、250 Hz、动态抢占，默认 `PREEMPT_LAZY`。保留高通平台和 ARM 虚拟机支持，将 HIDP、UHID 编入内核。具体差异见本地生成的 `changes.diff`。这些改动可能影响延迟、吞吐量和耗电。

## 在 Linux 上构建

验证环境为 x86-64 Ubuntu 24.04、交叉 GCC 13.3 和 binutils 2.42。建议留至少 8 GiB 磁盘，选普通用户独占且路径不含空格的目录。可直接解压项目源码。用 Ubuntu 的包管理器安装依赖后回到普通用户执行脚本。

```bash
sudo apt update
sudo apt install build-essential gcc-aarch64-linux-gnu binutils-aarch64-linux-gnu libc6-dev-arm64-cross \
  flex bison bc libssl-dev libelf-dev libncurses-dev dwarves python3 curl \
  patch xz-utils gzip cpio device-tree-compiler qemu-system-arm
```

在项目根目录执行下面两步。`JOBS` 可按内存和 CPU 数量减小，默认值是 4。脚本不接受 root 账号。如果已有 `.local/research/r1/linux-7.3.5`，先把原实验目录另存到安全位置再构建，不要删除配对目录。

```bash
JOBS=7 bash tools/build-r1.sh
bash tools/test-r1.sh
```

[构建脚本](../tools/build-r1.sh) 和 [校验工具](../tools/kernel-inputs.py) 先检查下载文件，再依次应用补丁。首次虚拟机测试还需从网络补齐 RAM 环境所需的固定文件。主机缓存位于 `.local/cache/`。输出位于 `.local/research/r1/`。

| 文件 | 用途 |
| --- | --- |
| `boot223.config` | 原始内核配置，内容散列 `7054fc24b589d69e402d67f67b2e2af015fbab7eb1add36306ccb38834e1f287` |
| `picasso.config`、`changes.diff` | 最终配置及相对原配置的变化 |
| `Image`、`board.dtb`、`SHA256SUMS` | ARM64 裸内核、由源码构建的设备树及本地校验文件 |
| `vm/serial.log` | 无盘测试串口记录，仅保存在本机 |

## 参考构建结果

在上述工具链中，首次工程构建和从独立目录重新应用补丁的构建得到了相同的裸内核。以下散列用于比较本次构建。编译器、链接器或工具版本不同可能改变结果。

```text
15863f10e9ea1805492794945936d7ffda08ba423f267b17527f1778dcd128f6  Image
981a98f60dabd113c2fb7a7a1deb07bb385fe8509c5f7e1d82d8b3e98ee2ecef  picasso.config
ab4c3c55116bc55344bf46029bf12db34158108a782d1e11bf1568fada010117  board.dtb
```

## 虚拟机验证什么

[测试脚本](../tools/test-r1.sh) 检查新生成的文件，在 `virt` 板上启动 8 个 Cortex-A76 CPU，分配 3072 MiB 内存，禁用网络适配器和磁盘，使用临时随机公钥。只在虚拟机的回环接口启动 Dropbear。另将 [UHID 回归测试](../tools/uhid-check.c) 静态交叉编译后装入一次性 RAM 环境，反复创建和移除虚拟鼠标与键盘，核对 evdev 收到的相对位移和非文字 F13 键事件。测试程序检查虚拟机型号、启动参数和无磁盘环境，不应在手机上直接运行。完成以下检查后应自动关机。

```text
UHID OK: 32 mouse/keyboard cycles, 1024 input reports verified on evdev
PASS: ARM64, 8 CPUs, UHID, HIDP, IPv6, loopback Dropbear, gzip, RCU
```

上游引导代码在固定物理地址记录 RAM 日志，因此 QEMU 设备树在 `0xf3f00000` 预留 1 MiB。虚拟板没有 SM7250 的引脚寄存器，仅为 QEMU 跳过 `picasso_pinmux_init` 和 `tlmm_probe_addr`。**不得把这两个跳过项传到手机。** 虚拟键鼠测试等候匹配设备的内核 `bind` 通知后才检查输入。单独出现 evdev 节点或 `UHID_OPEN` 时，驱动初始化可能仍未返回。早期测试曾在快速启动时首个报告超时。本次修正不涉及实机蓝牙配置，也不能解释整机卡死。

这个测试没有加载 `board.dtb`，也无法覆盖实际 EFI 链、触摸、GPU、蓝牙、Wi-Fi、电源及真机勘误行为。

实验内核尚未在本项目的手机上试启动。请勿把 `Image` 或 `board.dtb` 单独交给 fastboot，也不要将原内核模块混装到新内核。公开安装器没有启用这个候选的选项。

内核修改来自 Linux 7.3.5 对应文件，沿用 [GPL-2.0-only](../tools/COPYING.kernel)。上游补丁及下载内容各自的许可保持不变。
