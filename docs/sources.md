# 上游、构建材料和许可

[首页](../README.md) · [内核构建](kernel.md) · [实测记录](validation.md) · [v0.2.0-alpha.1 文件](https://github.com/Wzhhhh123/picasso-linux-desktop/releases/tag/v0.2.0-alpha.1)

## 每一层来自哪里

| 层次 | 版本和用途 |
| --- | --- |
| 引导与设备支持 | [minhtritt1996/picasso-linux 的 boot223](https://github.com/minhtritt1996/picasso-linux/releases/tag/v2026.11.21-boot223) 提供原始 `boot-linux-auto.img`，含 BootShim、UEFI、EFI 加载器、设备树和板级支持。设备补丁锁定到 [11fe23f](https://github.com/minhtritt1996/picasso-linux/tree/11fe23fde1c57903c0395a119b8d0b91ade51a96/patches/linux)，其中标注的 SM7250 参考移植是 [lazybrar/avicii-mainline 的 7194447](https://github.com/lazybrar/avicii-mainline/tree/71944476a1394d0e6faa6ee95fb157a29dce6943) |
| 内核 | [Linux 7.3.5](https://cdn.kernel.org/pub/linux/kernel/v7.x/linux-7.3.5.tar.xz)，40 个上游设备补丁及两个本地补丁。r3 配置、构建工具和校验清单随源码包提供，具体见[独立复现](kernel.md) |
| RAM 救援和早期挂载 | [Alpine 3.25.1 aarch64](https://alpinelinux.org/)、BusyBox、Dropbear、utmps、skalibs。配对电脑直接向上游下载。桌面运行阶段由 Ubuntu 的 systemd 管理 |
| Ubuntu 用户空间 | [Ubuntu Base 24.04.5 ARM64](https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/) 和 [Ubuntu Ports](https://ports.ubuntu.com/ubuntu-ports/) 的 Noble 软件包，包含 GNOME 46、Ubuntu Dock、Mesa、PipeWire、BlueZ、NetworkManager、OpenSSH 等。包与对应源码的精确版本列在 Release |
| 高通服务 | [qrtr](https://github.com/linux-msm/qrtr) 1.2、[pd-mapper](https://github.com/linux-msm/pd-mapper/tree/34ae9570a7ab70850c84ba65bcc6994a73eabc79)、[rmtfs](https://github.com/linux-msm/rmtfs) 1.3、[tqftpserv](https://github.com/linux-msm/tqftpserv) 1.3、[hexagonrpc](https://github.com/linux-msm/hexagonrpc) 0.4.0 |
| 传感器 | [libssc](https://codeberg.org/DylanVanAssche/libssc) 0.4.4 和 [iio-sensor-proxy](https://gitlab.freedesktop.org/hadess/iio-sensor-proxy) 3.9，带[在注册桌面总线前完成 SSC 探测的补丁](../support/iio-early-claim.patch) |
| 可选程序 | [OpenAI Codex](https://developers.openai.com/codex/app/) 和 [CC Switch](https://github.com/farion1231/cc-switch/releases/tag/v4.0.66) 从上游获取，另行安装。项目内的[随手拍](../extras/camera)使用现有的 GTK、V4L2、NumPy 和 Pillow |
| 电脑端 | Python 3.10+、OpenSSH、curl 和 [Google Platform‑Tools](https://developer.android.com/tools/releases/platform-tools)。版本、下载地址和 SHA‑256 见 [artifacts.py](../src/picasso/artifacts.py)、[noble.py](../src/picasso/noble.py)、[apps.py](../src/picasso/apps.py) 与[硬件源码清单](../ubuntu/sources.txt) |

## 镜像与数据的边界

[打包器](../src/picasso/boot.py)解析 Android boot v1 中的 gzip 负载、XNUP 和外层 DTB。保留上游前缀、`loader.efi`、引导容器版本和设备树布局。RAM 救援使用 boot223 原内核，正式 Ubuntu 镜像改用 r3，写入本机生成的 initrd 并重新计算其物理地址。负载不得越过预留的 RAM 日志区。内外层结构和散列在电脑上回读检查。

[存储检查](../installer/storage.sh)和[根挂载脚本](../ubuntu/mount-system.sh)约束机型、分区与根目录。Ubuntu 使用 `/dev/sda34` 上的 `/ubuntu-noble`。启动时先只读挂载并禁止日志重放，检查安装标识、根标识、授权公钥以及必须文件，再切换为读写根。失败时尝试留在 RAM 救援。绑定只能减少误操作。解锁的 Bootloader 没有本项目提供的可信启动链。

- [固件检查](../installer/check-firmware.sh)、[厂商文件提取](../installer/vendor.sh)和[逻辑分区解析](../overlay/sbin/picasso-lp)使用本机只读分区。保留 vendor、odm 和厂商 DSP、蓝牙、modem、persist 内容。GPU 等硬件取用本机文件，其他依赖按打包清单由上游启动归档提供。FW01 须来自对应面板的合法自有文件。
- 发行版压缩包由从未开机的离线构建目录生成。包内没有 K30 的专用原厂固件、手机分区副本、配对私钥、个人目录内容、Wi‑Fi 配置、蓝牙配对、应用安装包或已启用的在线代理。发行版自带的通用系统文件仍按各自许可保留。
- [准备阶段](../installer/noble-identity.sh)在新建 RAM 根内生成机器 ID 和两套 SSH 主机密钥，安装仅针对这一面板的[开机触控自检](../installer/noble-touch-start.py)。密码只在安装时由机主设置。旧 Alpine 迁移脚本属于开发资料，公版安装不运行它们。请勿把 `.local/`、真实安装日志、已启动系统的 tar 或专用镜像传至 GitHub。
- 根包保留构建时的[串口入口](../ubuntu/lib/picasso-serial)和[回环 SSH 服务](../ubuntu/units/picasso-loopback.service)。准备阶段核对两份文件的权限和散列，给 Dropbear 加上 `-K 8`，用[限速中继](../installer/noble-serial-bridge.py)接替原来的 nc，再核对三份文件。中继仅在 `/dev/ttyGS0` 与 `127.0.0.1:2224` 之间转发字节。[复制步骤](../installer/noble-transfer.sh)逐个比较目标文件，[真机检查](../installer/noble-verify.sh)核对程序散列、监听地址、运行参数和服务状态。直接解压根包会缺少这些修改、触控自检、固件和配对信息。

- 对于 USB 网卡，[辅助程序](../installer/noble-usb-pace.py)仅在 systemd 为新连接启动 Dropbear 之前，给绑定在 `usb0` 的 22 端口已连接 TCP 套接字设置 `SO_MAX_PACING_RATE`。目标速率为每连接 12 MiB/s。准备阶段校验原始 socket、服务文件、辅助程序与配置。若内核不支持这项限制，systemd 仍会启动原有 SSH 服务。该程序不读写 SSH 报文，也不参与认证。

## 获取对应源码

普通安装只需安装器和其自动下载的输入。核对开源组件、修改和重建时，可在**同一版本**的 Release 取以下额外文件。`SHA256SUMS` 记录每份附加资产的 SHA‑256，不包含自身或 GitHub 自动生成的源码快照。内容校验依赖受信的发行页和本地安装器版本，不提供额外的作者签名。

| 文件 | 用途 |
| --- | --- |
| `linux-7.3.5.tar.xz`、`picasso-r3-sources.tar.gz` | 原始 Linux 源码、两套配置、完整设备补丁序列、本地补丁、脚本、七个独立硬件项目的源代码和相关许可。内核产物详见[构建步骤](kernel.md) |
| `packages.tsv` | 1,257 条二进制包记录，无表头。四列依次为二进制包、版本、源码包、源码版本。`bootstrap.tar.gz` 的 GNU tar、zstd 和库也取自该系统 |
| `ubuntu-sources.tsv` | 703 个 Ubuntu 源码包、2,188 个文件的来源索引。包含源码版本、归档位置、组件、大小、SHA‑256 和相对路径 |
| `ubuntu-source-1-of-4.tar` | `aalib` 到 `gexiv2`，126 个源码包 |
| `ubuntu-source-2-of-4.tar` | `ghostscript` 到 `linux`，306 个源码包。Ubuntu 自身的 linux 源码包和手机实际启动的 r3 有不同用途 |
| `ubuntu-source-3-of-4.tar` | `llvm-toolchain-20` 到 `tracker`，184 个源码包 |
| `ubuntu-source-4-of-4.tar` | `tracker-miners` 到 `zvbi`，87 个源码包 |

四个 tar 各自独立，合计约 3.37 GiB，按源码包名排序，每个包的 `.dsc`、源码和 Debian 补丁等放在同一卷。原始文件没有重新压缩或改写。先在空目录核对摘要，再以普通用户解包。以下示例在包含项目源码、完整四卷、索引和校验文件的 Linux 目录运行。

```bash
sha256sum -c --ignore-missing SHA256SUMS
mkdir ubuntu-src
for i in 1 2 3 4
do
    tar --no-same-owner -xf "ubuntu-source-$i-of-4.tar" -C ubuntu-src || exit 1
done
python3 -B tools/ubuntu-source.py --index ubuntu-sources.tsv --out ubuntu-src --verify-local --all
```

也可以单独取某个包。工具将索引锁定到本版摘要。默认通过 HTTPS 查找 Ubuntu 归档、Ports 和 [Snapshot](https://snapshot.ubuntu.com/)。若有历史文件下架，直接使用上面的完整归档。仅输出 URL 和校验值时加 `--urls`。`--verify-local` 必须指定本地索引，全程不访问网络。

```bash
python3 -B tools/ubuntu-source.py --index ubuntu-sources.tsv --urls tar glibc
python3 -B tools/ubuntu-source.py --index ubuntu-sources.tsv --out ubuntu-src tar glibc
python3 -B tools/ubuntu-source.py --index ubuntu-sources.tsv --out ubuntu-src --verify-local tar glibc
```

生成索引时先核对 Ubuntu 的 InRelease 签名及其中记录的 Sources.xz，再按实际安装包的源码名和源码版本查询 `Checksums-Sha256`。历史 fwupd 对应 `20260601T000000Z` 的索引。发布前逐项核对了所有 2,188 个文件。需要修改某个包时，安装 `dpkg-dev`，用 `dpkg-source -x` 解开对应 `.dsc`。按该包的 `debian/control` 和 `debian/rules` 在独立的 Noble ARM64 构建环境中满足构建依赖，并用 `dpkg-buildpackage -b -us -uc` 构建。系统更新之后的版本以本机新的 `dpkg-query` 为准。

## 构建 Ubuntu 的流程

以下是构建机上的步骤和输入约定。普通使用者直接运行安装器即可。根文件系统包含编译缓存和安装时间等可变内容，目前没有承诺对整个 tar 做逐字节复现。

1. 在一次性 Linux 虚拟机中建立独立的 ARM64 构建根。用 [Ubuntu Base 24.04.5 ARM64](https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/ubuntu-base-24.04.5-base-arm64.tar.gz) 起步，SHA‑256 为 `a91d5a93010193712d346d761372b7c9db6dfcf093893161c64ca107f05914f2`。用发行版签名索引获取 [packages.txt](../ubuntu/packages.txt) 的依赖，按 `packages.tsv` 对齐具体版本。旧基线的增量输入见[桌面支持包](../ubuntu/desktop-support.txt)和[基础更新](../ubuntu/base-updates.txt)。使用独立的 proc、dev、run、tmp 等挂载和禁止服务自启的 `policy-rc.d`。禁止把实际手机或宿主系统作为构建根。
2. 为硬件工具准备可写的独立 ARM64 sysroot，包含相应的 glib、libqmi、udev、EGL、GLES、protobuf 等开发依赖。把源码包 `hardware/` 里的七个归档和[清单](../ubuntu/sources.txt)中的 Meson wheel 放到同一缓存。普通用户在 x86‑64 Linux 上运行 `bash ubuntu/build-hardware.sh SYSROOT CACHE NEW_OUTPUT`。脚本校验每份输入，使用交叉 GCC、Meson、Ninja、pkg-config 及 patchelf，输出 11 个 ARM64 程序和库到 `NEW_OUTPUT/hw`。它会向构建用 sysroot 安装库。
3. r3 的 `qcom-wdt.ko` 和两份 `modules.builtin*` 由[内核流程](kernel.md)生成。为保留旧 boot223 的驱动，另在独立 ARM64 构建环境的 `/build` 放好原配置 `running.config`、Linux 归档、[固定的上游补丁归档](../src/picasso/artifacts.py)和空的 `out/`。以普通用户依次运行 [support/modules.sh](../support/modules.sh) 和 [ubuntu/build-modules.sh](../ubuntu/build-modules.sh)。旧模块仅供旧内核，不要在 r3 下强制加载。
4. 在未启动的 ARM64 构建根的 `/setup/` 中放入项目的 `ubuntu/`、`overlay/`、`hw/`、旧模块和符号清单 `modules/`、新内核产物 `r3/` 以及标记 `picasso-offline-build`。在隔离的 chroot 内设置 `SYSTEMD_OFFLINE=1` 后运行 [configure.sh](../ubuntu/configure.sh)。完成后检查用户、服务、dpkg、模块、语言、权限和 apt 依赖。不要带入宿主机的 SSH 密钥、网络、DNS 文件或设备标识。
5. 撤销构建挂载和 `/setup`，移除构建用策略、机器 ID 内容、主机密钥和运行状态。用 [pack.sh](../ubuntu/pack.sh) 与 [pack-bootstrap.sh](../ubuntu/pack-bootstrap.sh) 分别生成根包和独立解压工具包，参数依次为离线根的绝对路径与尚不存在的输出文件。核对归档清单、权限、设备文件、capabilities、各硬件 ELF、所有用户目录及系统密钥。当前安装器只接受本版核对过的文件。

## 许可和品牌

本仓库原创程序按 [GNU GPL v3 或更新版本](../LICENSE)提供。内核补丁按 [GPL‑2.0‑only](../tools/COPYING.kernel)提供。上游代码、图标和发行版各包各自保留原有授权。Ubuntu 对应版权和许可见系统内的 `/usr/share/doc/<包名>/copyright` 及各源码归档。第三方固件、应用、服务、商标和截图中的界面不因本项目开源而重新授权。请遵守相应许可并仅使用自己有权使用的文件。这里提供的是社区移植，未经厂商或 Ubuntu 官方认证。
