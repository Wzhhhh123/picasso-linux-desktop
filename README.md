# Redmi K30 5G 原生 Linux 桌面

[下载安装器](https://github.com/Wzhhhh123/picasso-linux-desktop/releases) · [安装步骤](docs/install.md) · [故障与恢复](docs/recovery.md) · [Codex 和 CC Switch](docs/apps.md) · [实测记录](docs/validation.md) · [内核构建](docs/kernel.md) · [English](docs/english.md)

![Redmi K30 5G 原生 Linux 桌面，Alpine Linux、GNOME 与 Wayland](docs/img/cover.png)

我把一台解锁的 **Redmi K30 5G（picasso，骁龙 765G，8 + 128 GB）** 做成了可以独立启动的 ARM64 Linux 小电脑。Linux 直接从手机的 boot 分区启动，GNOME 桌面和项目文件留在机身 UFS 上。接上 USB 可以用 SSH 维护，拔线后仍可使用触屏、Wi-Fi 和本地终端。

我在这台手机上实际用过 **OpenAI Codex 桌面版、Codex CLI 和 CC Switch 的 ARM64 版本**。图形应用按需安装，使用 Ubuntu 24.04 ARM64 用户空间提供 glibc 和依赖。底层系统是 Alpine，主桌面由 GNOME 和 Wayland 提供。

> [!WARNING]
> **实验版，反复整机卡死的问题仍在排查。** 有过触屏、蓝牙鼠标、USB 和 SSH 一起停止响应，最后只能长按电源的情况。强制重启可能损坏文件。请用有完整备份、能进 fastboot 的备用机测试，勿作唯一工作设备。
>
> `install` **会清空整个 userdata**，包括照片、下载、应用及原系统个人数据。`flash-boot` 会另行覆盖 boot。只备份 boot 无法恢复这些数据。公开流程已在隔离模拟盘测试，尚未在另一台空白真机从头安装验收。

## 先判断是否适合你

| 项目 | 当前状态 |
| --- | --- |
| 设备范围 | 仅标准 Redmi K30 5G，`fastboot getvar product` 为 `picasso`，8 + 128 GB，原厂分区布局。其他容量、极速版、4G、Pro、K30i 均不支持 |
| 启动和存储 | 参考机已验证断开电脑独立启动，`userdata` 为 ext4，约 107 GiB，持久保存。不开双系统 |
| 图形 | GNOME Shell 51.2、GDM、Wayland、底部 Dock、中文界面、Firefox ESR、文件管理器、终端。Mesa Freedreno 识别 Adreno 620 / FD620，OpenGL ES 3.2 渲染与像素核对通过 |
| 触控与旋转 | Novatek FW01 多点触控，Wayland 原生触屏，屏幕键盘，BMI26x 四方向映射。传统 X11 应用和部分网页仍有鼠标式交互 |
| 网络 | Wi-Fi 可连接，实测存在掉线重连。USB NCM 上的 SSH 独立于 Wi-Fi。可单独开启限定客户端的 Wi-Fi SSH |
| 蓝牙 | WCN3991 可上电、配对，键鼠出现过断连和停滞。已改用 BlueZ 用户空间 HID，仍需实体外设长测 |
| 电源 | 短按电源键切换背光。自动登录，**没有安全锁屏，也没有磁盘加密**。深度待机未完成，续航与发热要留意 |
| 其他 | 通话、短信、蜂窝数据、音频、相机、指纹、NFC、GPS、硬件视频编解码均未作为可用功能交付 |

## 真机界面

下图来自这台手机运行的 ARM64 程序。为避免曝光个人文件和账号，截图使用隔离的临时用户目录、虚拟显示器和软件渲染。桌面和应用列表由 GNOME 绘制，横屏应用使用独立的 Wayland 会话。截图呈现程序界面，联网服务和 GPU 加速另行验证。

| Codex 桌面版，登录前 | CC Switch 4.0.66，空白配置 |
| --- | --- |
| [![Codex ARM64 登录页](docs/img/codex.png)](docs/img/codex.png) | [![CC Switch ARM64 的 Codex 配置页](docs/img/cc-switch.png)](docs/img/cc-switch.png) |

[![真机终端中查询架构、内核、GNOME、Codex 版本和 CC Switch ELF 类型](docs/img/terminal.png)](docs/img/terminal.png)

[桌面原图](docs/img/desktop.png) · [应用列表原图](docs/img/apps.png) · [应用安装和登录说明](docs/apps.md)

## 如何开始

从 [Releases](https://github.com/Wzhhhh123/picasso-linux-desktop/releases) 下载带校验文件的源码安装包，或克隆此仓库。安装器用 Python 标准库，Windows 11 或 Linux 电脑可运行。需要 Python 3.10+、OpenSSH、curl、Google SDK Platform-Tools 和一条能传数据的 USB 线。

先在解压后的项目目录运行这条命令。它只展示流程，不读手机，也不联网。

```console
python picasso.py plan
```

1. 阅读 [完整安装步骤和前置条件](docs/install.md)。建议先只做 `prepare --ram-only`、`trial`、`inspect`，验证临时启动、USB 与原 boot 备份。RAM 试启动是命令行救援环境，屏幕可能保持黑色。
2. `stage` 在手机内存里组装桌面，先检查固件、分区、温度和电量。**到这里可以停止，尚未格式化。**
3. 确认有完整备份后，才考虑 `install`。安装成功后先用 `test-boot` 试启动桌面，测试实际触屏、Wi-Fi、键鼠和稳定性。若卡死，停在这里看 [恢复文档](docs/recovery.md)。
4. 运行 `python picasso.py health --samples 60` 可在电脑上观察约十分钟的桌面响应和内核异常计数。这项检查不会改动设置。通过 `verify` 后，仍需单独确认才允许 `flash-boot`。自动重启后再次 `verify`，核对实际写入的 boot 内容。

每台手机在自己的电脑上生成密钥、启动镜像和安装记录。仓库不附带通用 root 密码、已经配对的可刷镜像、厂商固件、应用安装包或任何人的系统备份。**保管好 `.local/`，丢失或泄露会影响 root 救援权限。**

## 代码和来源

| 位置 | 内容 |
| --- | --- |
| [src/picasso](src/picasso) | 下载与校验、Android v1 / XNUP 打包、USB 配对、安装状态和命令行 |
| [installer](installer) | RAM 启动、只读检查、桌面组装、授权写入、开机验证、应用可选安装 |
| [overlay](overlay) | 设备服务、GNOME、旋转、蓝牙、频率管理、SSH 和应用启动器 |
| [support](support) | GPU 测试、iio-sensor-proxy 修正、模块构建和备用桌面 |
| [tools](tools) | [从源码构建和模拟试启实验内核 r1](docs/kernel.md)，与正常安装完全分开 |
| [tests](tests) | 不需要手机、无需管理员权限的离线测试 |

感谢 [minhtritt1996/picasso-linux](https://github.com/minhtritt1996/picasso-linux) 的 boot223、设备树、内核补丁和硬件适配工作。我们以此为基础组织可重复的安装过程、桌面配置和维护工具。具体版本、下载校验、许可证与贡献说明见 [来源清单](docs/sources.md)。

这是个人移植项目，与小米、Alpine、Ubuntu、GNOME、OpenAI 和 CC Switch 上游团队没有官方合作关系。提交问题前请先读 [隐私和故障记录说明](docs/validation.md)。
