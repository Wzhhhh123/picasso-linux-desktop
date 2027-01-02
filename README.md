# Redmi K30 5G 上的 Ubuntu 24.04 LTS

**picasso · 骁龙 765G · ARM64 · GNOME 46 / Wayland**

[下载安装器](https://github.com/Wzhhhh123/picasso-linux-desktop/releases/tag/v0.2.0-alpha.1) · [中文安装指南](docs/install.md) · [日常使用](docs/daily.md) · [应用](docs/apps.md) · [实测记录](docs/validation.md) · [救援与回退](docs/recovery.md) · [English](docs/english.md)

[![K30 5G 在 Ubuntu 上运行 GNOME 桌面，横屏显示左侧 Dock 和顶栏](docs/screenshots/ubuntu/desktop.png)](docs/screenshots/ubuntu/desktop.png)

我把一台 **8 + 128 GB 的 Redmi K30 5G 标准版**做成了能直接运行 Linux 的小电脑。手机内置存储上的 Ubuntu 负责启动 systemd、登录中文桌面和运行应用。打开终端就是本机的 ARM64 环境，可以用 `apt`、Git、GCC 和 SSH，也能用触摸屏、屏幕键盘和 Wi‑Fi。日常运行无需启动 Android 或电脑虚拟机。

我在这台 K30 上使用过 **OpenAI Codex 桌面版、Codex CLI 和 CC Switch 的 ARM64 版**。两款图形应用都在手机上重复启动过。图形自动测试停在登录或初始化界面，另用 Codex 本地服务打开中文路径项目、执行 Git、Python 和 Node 并写入测试文件。应用需另装，在线模型、登录和服务商配置由使用者自己完成。

> [!CAUTION]
> **这是面向备用机的实验版。`install` 会清空整个 userdata，包括照片、下载和应用数据。`flash-boot` 另行覆盖 boot。** 请先把重要资料备份到其他设备，确认能进 fastboot 并熟悉原厂恢复方法。默认自动登录，息屏不锁定桌面，文件系统没有加密。不要用它保存唯一的工作副本或密钥。
>
> 早期版本曾出现整机冻结。r3 在同一台手机上分别完成了 3 小时试启动和 4 小时持久启动测试，未再出现整机冻结。这两轮没有持续使用实体键鼠。参考机保留资料迁移，公开安装器从空盘安装的测试在 ARM64 QEMU 中完成，尚未在第二台空白真机上从头验收。
>
> 仅测试过电脑 USB 供电。电池健康值由驱动固定报告，无法读取电芯温度。专用充电器、快充和过热保护未经验证，请勿无人看管充电。

## 适用范围

- 只支持已解锁的 **Redmi K30 5G 标准版 8 + 128 GB**，`fastboot getvar product` 返回 `picasso`，原厂 GPT、vendor、odm、persist 和无线、DSP 固件分区完整，触摸屏匹配 Novatek FW01。K30 4G、Pro、K30i、极速版、其他容量或重分区机型均未支持。
- 电脑端优先使用 Windows 11，准备 Python 3.10+、OpenSSH、curl 和 Google SDK Platform‑Tools。Linux 电脑也有客户端，实机覆盖较少。USB 要能传数据，不要让虚拟机接管手机。
- 新版 `v0.2.0-alpha.1` 的日常系统为 Ubuntu 24.04 ARM64。早期启动和内存救援仍使用精简 Alpine。已有 Alpine 用户请先导出数据，旧版资料见 [v0.1.0-alpha.3](https://github.com/Wzhhhh123/picasso-linux-desktop/tree/v0.1.0-alpha.3)。

## 先试启动，再决定是否安装

下载 [Release](https://github.com/Wzhhhh123/picasso-linux-desktop/releases/tag/v0.2.0-alpha.1) 中的 **`picasso-linux-desktop-v0.2.0-alpha.1.zip` 和同名 `.sha256`**。按照[安装指南](docs/install.md)核对文件并解压到新的本地目录。在其中先执行下面两条命令。它们只在电脑上工作。

```console
python picasso.py plan
python picasso.py prepare --ubuntu --ram-only
```

| 阶段 | 如何判断可以继续 |
| --- | --- |
| 试启动与备份 | `trial` 暂时启动命令行救援系统。`inspect` 核对手机、USB 和分区，保存原 boot 及散列。先将备份另存到安全位置 |
| 准备 Ubuntu | `prepare --ubuntu` 下载并校验桌面、内核和工具。`stage --ubuntu` 在手机内存组装，检查本机固件和空间。到这里还没格式化 |
| 安装到 UFS | 只有确认能丢弃全部旧数据后才执行 `install`。等独立任务成功再进入 fastboot。每台设备自行设置密码，自行生成密钥 |
| 试用桌面 | `test-boot` 临时装入 r3，`verify` 检查桌面、显卡、SSH 等。用 `health` 观察，再实际测试触控、键鼠、网络和重负载。发现卡死请先[排查](docs/recovery.md) |
| 独立启动 | 再次回到 fastboot、核对提示后才可 `flash-boot`。重启后再做一次 `verify`，核对启动 ID 和 boot 中的镜像内容 |

两次进入 fastboot 的时机、输入参数和失败后的处理见[完整安装流程](docs/install.md)。**不要把单独的 `Image`、ZIP 或根目录压缩包交给 fastboot 刷写。** `.local/` 内含免口令 root 密钥、专用镜像及备份。请保存在自己的配对电脑上，不要发给别人。

## 真机上能做什么

| 功能 | 当前实测和限制 |
| --- | --- |
| 桌面与显示 | Ubuntu 24.04.5 LTS、GDM、GNOME 46、左侧 Dock、终端、文件、Web 浏览器、智能拼音。内屏 1080 × 2400、120 Hz、150% 缩放，横屏更适合开发 |
| CPU、内存与 UFS | 8 核运行，Linux 可用物理内存约 7,303 MiB，userdata 约 107 GiB，ext4。为排查冻结限制了性能峰值，禁用深度休眠 |
| GPU 和视频 | Mesa Freedreno FD620 渲染与像素读回通过。Venus 对 720p H.264 样片解码通过。Codex 和 CC Switch 各自采用保守渲染设置 |
| 触摸与方向 | r3 真机已收到同帧多触点报告，也观察到桌面从竖屏切到横屏。还需复核双指连续滑动、一起抬起和手持时的四个方向。部分桌面程序仍把手指当鼠标 |
| 无线与登录 | Wi‑Fi SSH 可用，部分网络空闲后会掉线重连。USB 网卡回传曾停顿，现按连接限速。USB 串口提供独立的配对密钥 SSH，可作备用终端。全新安装默认不开局域网登录 |
| 蓝牙 | WCN3991 可上电，参考机保留了两件经典蓝牙键鼠的配对。旧版本出现过断连，r3 还缺真实键鼠同时持续工作的验证。低功耗蓝牙外设未实测 |
| 声音、相机和电源 | 扬声器与麦克风短测有响应。三颗相机能出 RAW10 帧，可选安装“随手拍”拍单张，成像仍属实验。电脑 USB 能给电池充电，断开后电量估计值曾在约五分钟内从 100% 跳到 88%。快充未验证 |
| 仍有缺口 | 通话、短信、蜂窝数据、GPS、指纹、NFC 读卡、第四颗相机、完整 ISP 和 Android 容器均未作为可用能力交付 |

[测试条件、数值和已知问题](docs/validation.md) · [桌面与 Wi-Fi 实测图](docs/figures/desktop-wifi.png) · [充电曲线](docs/figures/usb-charge.png) · [使用 sudo、SSH 和备份](docs/daily.md) · [自动恢复能处理哪些卡死](docs/recovery.md)

## 应用画面

| Codex ARM64 登录页 | CC Switch ARM64 中文欢迎页 |
| --- | --- |
| [![Codex 桌面版横屏](docs/screenshots/ubuntu/codex.png)](docs/screenshots/ubuntu/codex.png) | [![CC Switch 欢迎界面](docs/screenshots/ubuntu/cc-switch.png)](docs/screenshots/ubuntu/cc-switch.png) |
| [![终端查询 Ubuntu、内核、GNOME、Codex CLI、Node 和 Git](docs/screenshots/ubuntu/terminal.png)](docs/screenshots/ubuntu/terminal.png) | [![随手拍演示模式的合成色条](docs/screenshots/ubuntu/camera-demo.png)](docs/screenshots/ubuntu/camera-demo.png) |
| 系统与开发工具 | 随手拍的合成色条模式 |

截图来自手机本机的独立 GNOME 会话，使用临时资料、虚拟显示和软件渲染，关闭了外网。相机演示没有访问摄像头。点击图片可看原图。另有 [Codex 竖屏截图](docs/screenshots/ubuntu/codex-portrait.png)和[应用安装步骤](docs/apps.md)。手机照片、账号、网络配置、已配对镜像和商业应用包不随项目发布。

## 源码与致谢

- [电脑端安装器](src/picasso)和[手机端安装脚本](installer)负责校验、临时启动、配对、备份与安装。`ubuntu/` 包含[硬件服务、桌面配置和检查程序](ubuntu)。[相机](extras/camera)可单独安装。
- [内核构建](docs/kernel.md)介绍 boot223、Linux 7.3.5、r3 的触控与内核改动、补丁包和离线复现方法。[来源与许可](docs/sources.md)列出 Ubuntu 包、对应源文件、硬件项目和下载工具。
- 特别感谢 [minhtritt1996/picasso-linux](https://github.com/minhtritt1996/picasso-linux) 的引导链、设备树、Linux 补丁和整机适配，以及 [lazybrar/avicii-mainline](https://github.com/lazybrar/avicii-mainline) 的 SM7250 工作。上游测试表与本机结果分开记录。
- 提交问题时请按[实测记录](docs/validation.md)只提供必要的脱敏信息。本项目独立维护，未获小米、Canonical、GNOME、OpenAI 或其他上游团队的官方背书。
