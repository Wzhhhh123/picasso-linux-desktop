# 架构、上游来源和许可

[首页](../README.md) · [安装](install.md) · [验证](validation.md)

## 设备启动链

传统 Android boot v1 内包含 gzip 压缩的装载前缀、XNUP 和外层 DTB。XNUP 的顺序是 `loader.efi`、ARM64 `Image`、`initrd`、设备树、`kernel.ver`。安装器保留上游引导前缀、EFI 和内核，生成每台设备专用的 CPIO，校验内层 DTB 中的 initrd 地址，限制负载在预留的 RAM log 窗口之前。Android v1 头部 ID 按格式填写，来源和最终文件的内容校验使用 SHA-256。

试启动镜像不含桌面或任何原始分区。UFS 镜像指向本机 userdata 的 PARTUUID 和新 ext4 UUID。引导时先用 `ro,noload` 核对根标识、安装标识、SSH 授权和必需文件，再切换读写根。设备检测失败时不自动修复或格式化。这里的绑定防止操作失误，无法为解锁的 Bootloader 提供安全启动保证。

仓库新增的脚本在内存中按设备校验、构建工具与模块、准备根目录和复制系统。内核与设备树来自下列上游。系统是轻量 BusyBox init 编排的 Alpine 桌面，Ubuntu Base 只提供部分桌面应用的运行环境。

## 获取与校验

固定输入的准确 URL、提交、版本和 SHA-256 以 [artifacts.py](../src/picasso/artifacts.py) 与 [apps.py](../src/picasso/apps.py) 为准。通过 HTTPS 获取。固定内容散列变化时终止。Alpine v3.25 的运行时依赖和 Ubuntu noble 的 apt 包由对应发行版签名索引验证，随分支维护更新，**并非所有包逐字节永久锁定**。软件来源下架、证书或镜像变化可能妨碍重建。请保留已验证的私人缓存，不要公开转发个人镜像。

| 项目 | 使用方式 |
| --- | --- |
| [minhtritt1996/picasso-linux](https://github.com/minhtritt1996/picasso-linux) | [boot223 发布](https://github.com/minhtritt1996/picasso-linux/releases/tag/v2026.11.21-boot223) 的 `boot-linux-auto.img` 和 [11fe23f](https://github.com/minhtritt1996/picasso-linux/tree/11fe23fde1c57903c0395a119b8d0b91ade51a96) 设备补丁、板级资料。感谢其打通 SM7250、显示、触控和协处理器。参考其引导布局与固件挂载策略，未将整个上游源码或二进制拷入本仓库 |
| [Linux](https://www.kernel.org/) | 7.3.5，使用上游补丁序列和运行内核的 `/proc/config.gz` 构建蓝牙输入模块，检查 vermagic 和符号。Linux 内核按 GPL-2.0-only 等相应条款授权 |
| [Alpine](https://alpinelinux.org/) 与 [APK](https://wiki.alpinelinux.org/wiki/Alpine_Package_Keeper) | 3.25.1 aarch64 minirootfs、BusyBox、Dropbear、OpenSSH、Mesa、BlueZ、NetworkManager、GNOME 等。应用和发行版组件按各自许可提供 |
| [linux-msm/pd-mapper](https://github.com/linux-msm/pd-mapper/tree/34ae9570a7ab70850c84ba65bcc6994a73eabc79) | 按固定源码提交构建高通 PD 映射服务 |
| [iio-sensor-proxy](https://gitlab.freedesktop.org/hadess/iio-sensor-proxy) | 3.9，附 [小型补丁](../support/iio-early-claim.patch)，在取得 D-Bus 名称前完成 SSC 发现，保留上游许可 |
| [GNOME](https://www.gnome.org/) 与 [Dash to Dock](https://extensions.gnome.org/extension/307/dash-to-dock/) | GNOME Wayland 会话与底部 Dock，扩展 v111 |
| [Ubuntu Base](https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/) | 可选 Ubuntu 24.04.5 ARM64 应用环境和 Ubuntu Ports 签名软件源 |
| [OpenAI Codex](https://developers.openai.com/codex/app/) 与 [CC Switch](https://github.com/farion1231/cc-switch) | 可选独立安装。遵守各自软件和服务条款，源码包不附带 DEB、AppImage、账号或密钥 |
| [Google Platform-Tools](https://developer.android.com/tools/releases/platform-tools) | 电脑端用户另行安装，使用 fastboot 设备查询、试启动和经确认的 boot 写入 |

[独立实验内核 r1](kernel.md) 使用同一份上游源码、设备补丁和从 boot223 读取的配置。附带的 [Kryo 修订版匹配补丁](../tools/kryo-silver.patch) 只修改 Linux 内核源文件，适用 [GPL-2.0-only](../tools/COPYING.kernel)。安装器仍使用原版内核。

## 固件与数据边界

[安装前检查](../installer/check-firmware.sh) 核对传感器、蓝牙、DSP 和 modem 依赖。[LP 解析器](../overlay/sbin/picasso-lp) 只接受匹配的线性分区，核对主备元数据和校验和。目标机从自己的只读 vendor 分区提取并校验 GPU 固件，从自己的原厂 boot 读取 FW01。另有少量依赖来自用户下载的上游 boot223 归档。modem、DSP 与蓝牙分区按只读方式使用，运行时需要的校准副本和临时 modem 文件放入 tmpfs。

请仅使用自己有权使用的原厂文件，勿把私有固件、数据分区、校准文件、机身专用启动镜像或第三方软件包公开再分发。安装器不会解密、上传或恢复旧 userdata。

## 许可

本仓库原创代码采用 [GNU GPL v3 或更新版本](../LICENSE)，另有明确说明的文件与上游补丁片段遵循各自原有许可。组件之间通过各自工具和系统接口组合。下载的内核、模块、固件、桌面扩展、应用及其商标不因本仓库的许可而重新授权。截图只用于说明在实际设备上的运行效果，其中商标和软件界面归相应权利人所有。项目按现状提供，不保证可启动、数据安全或持续稳定。
