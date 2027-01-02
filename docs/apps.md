# Codex、CC Switch 和随手拍

[首页](../README.md) · [安装 Ubuntu](install.md) · [日常使用](daily.md) · [Alpine 旧版](https://github.com/Wzhhhh123/picasso-linux-desktop/blob/v0.1.0-alpha.3/docs/apps.md)

这两个 ARM64 应用已在 K30 5G 的 Ubuntu 24.04 桌面上启动。**打开它们要用登录 GNOME 的普通用户 `picasso`。** 软件包需要管理员权限安装，图形进程使用当前用户的 Wayland、桌面总线和密钥环。在 root 终端直接运行会被启动器拒绝。

| 项目 | 验证版本与范围 |
| --- | --- |
| [OpenAI Codex 桌面版](https://developers.openai.com/codex/app/) | 官方 Linux ARM64 DEB，包名 `chatgpt`，版本 `26.1218.102019`，已到登录页 |
| Codex CLI | 同一 DEB 内的 `0.180.0-alpha.5.1`，Node.js `v24.24.0`，可打开本地项目和运行离线检查 |
| [CC Switch](https://github.com/farion1231/cc-switch/releases/tag/v4.0.66) | `4.0.66` ARM64 AppImage，已打开中文欢迎页 |

没有代用户登录、配置服务商、调用付费模型或验证在线任务。网络、服务可用性、订阅与账户问题需要分别处理。公共系统不含这些应用的安装包、账号或配置。

在持久启动的 Ubuntu 上还单独检查了 Codex 本地服务。普通用户使用空白配置、独立内存目录和仅有回环接口的网络环境，以标准输入输出连接 `codex app-server`。在带中文和空格的临时项目中，服务能读取 Git 状态、执行 Python 和 ARM64 Node、用工作区写入权限创建测试文件并打开只读会话。进程正常退出，临时目录随隔离环境回收。这次没有发送模型请求。

## 首次安装

先完整执行[安装流程](install.md)，包括在刷 boot 后做最后一次 `verify`。保留 USB 连接和电脑端的 `.local`。手机至少留 10 GiB 空间，等系统更新结束。以下在**配对电脑的安装器目录**执行，只需运行一次。

```console
python picasso.py apps
```

电脑下载约 631 MB，按[固定版本和 SHA-256](../src/picasso/apps.py)校验，再经 USB 传给手机。安装服务只有回环网络，不需要手机联网。程序检查运行内核、存储、温度、依赖和剩余内存。CC Switch 的提取过程在普通用户的隔离环境里运行，只取已经校验的 ARM64 可执行文件和图标。Codex 使用原始 deb 安装，保留应用沙箱。

已从官方渠道下载同一版本的文件时，可以用本机路径替代下载。两种方式任选其一。

```console
python picasso.py apps --codex-deb "chatgpt_26.1218.102019_arm64.deb" --cc-appimage "CC-Switch-v4.0.66-Linux-arm64.AppImage"
```

| 文件 | 字节数 | SHA-256 |
| --- | ---: | --- |
| `chatgpt_26.1218.102019_arm64.deb` | 526147590 | `d4ff99652f15abe1568dbf296e83f65ed5098fdb70950005725a44de2df73965` |
| `CC-Switch-v4.0.66-Linux-arm64.AppImage` | 104909320 | `be179215950e1c96131a7162ba186b6fffef2b49d6944915d8ada365e7f59989` |

官方的 latest 链接可能已经指向新版。校验失败时先核对版本、架构和来源。不要重命名 x86_64 文件、关掉校验或用 root 执行来源不明的 AppImage。`apps` 不覆盖已有安装，不能当作升级命令。Ubuntu 版无需 `--tuna`。

## 打开项目

在 GNOME 的应用列表搜索 **Codex** 或 **CC Switch**。按住 Codex 图标可以打开项目文件夹或终端。建议横屏使用大窗口。首次运行若提示创建或解锁密钥环，请自己设置并妥善保管密码。自动登录后密钥环可能仍然处于锁定状态。

在手机桌面的终端里可以直接检查环境。下列命令由普通用户运行。

```sh
whoami
cd ~/Projects
git --version
node --version
codex --version
/usr/local/lib/picasso-checks/desktop.py --apps --panel
```

在项目目录运行 `codex` 可进入 CLI。若终端和桌面都看不到 Codex，先查 `dpkg-query -W chatgpt` 与 `command -v codex-desktop`。图标检查输出中，`visible` 表示应用菜单可见，`icon` 表示图标可以加载，`pinned` 表示已固定到 Dock。没有固定时可在应用列表手动添加到收藏夹。

Codex 使用原生 Wayland、输入法支持和软件渲染。CC Switch 使用系统 GTK 和 WebKit，禁用此程序的 DMA-BUF 渲染和合成。桌面本身仍使用 Freedreno。两款软件均按桌面窗口设计，竖屏下部分对话框较挤。窗口打不开时，分别从普通用户的图形终端运行 `codex-desktop` 和 `cc-switch`，不要加 `sudo` 或关闭沙箱。

## 安装中断和网络设置

- USB 断线后安装服务会独立继续。等手机恢复，再用 `python picasso.py ssh` 查询下列状态。保留电脑打印的安装目录，按它对应的编号找记录。状态是 `ok` 时先验证应用，仍在运行时不要重启或再装一次。
- `failed` 表示检查、解包或安装发生异常。先看对应目录的 `install.log` 和 `dpkg --audit`。每个版本的依赖不同，不应直接执行来源不明的修复脚本。不要公开整个日志。
- GNOME 的“设置 → 网络 → 网络代理”写入当前用户的设置。用普通用户运行 `gsettings writable org.gnome.system.proxy mode` 应返回 `true`。`/usr/local/lib/picasso-checks/proxy.sh` 用临时 dconf 和独立会话完成写入、读取、恢复，不改变真实桌面。
- 应用可能有自己的联网方式。能写入 GNOME 设置不等于每个 VPN 客户端都能配置系统路由、创建隧道或代理所有应用。项目不内置 VPN 账户、代理规则或 API 密钥。

```sh
systemctl list-units 'picasso-app-*' --all --no-pager
ls -ld /var/lib/picasso/app-*
grep -H . /var/lib/picasso/app-*/status
dpkg --audit
```

## 可选的随手拍相机

安装 Ubuntu 并通过最终的 `verify` 后，在原配对电脑的安装器目录执行下列命令。它只安装 GTK 4 应用和图标，不打开传感器。相机可以独立安装，无需先运行 `apps`。

```console
python picasso.py camera
```

1. 在 GNOME 应用列表搜索 **随手拍** 或 **Picasso Camera**。用普通用户打开。左上角可以选后置主摄、后置广角或前置。
2. 先对准目标，按下底部中央的快门，稍等片刻。这会短暂采集三帧，用最后一帧生成预览，之后释放相机。再次拍摄会替换未保存的预览。没有实时取景和录音。
3. 底部的旋转按钮每次顺时针转 90°。亮度按钮在 −2 到 +2 EV 之间循环，作用于已经拍到的画面。建议在光线充足的环境使用，暗部噪声、偏色和过曝都可能出现。软件把每个 2 × 2 Bayer 单元合成一个 RGB 像素，色彩和曝光只做了初步处理，尚未验证自动对焦。
4. 点击最右侧的保存按钮才会写入 `~/Pictures/Picasso-*.jpg`。新文件权限为 `0600`，不写入 EXIF。左侧垃圾桶只丢弃预览，已保存的文件不受影响。照片目录没有加密，请注意隐私。

在手机桌面终端运行 `picasso-camera --demo` 可以只看合成色条，测试旋转、亮度和窗口布局。演示模式不打开摄像头，也不能保存文件。下图是这种模式的实机窗口，不能用它判断拍照质量。

![随手拍的合成色条界面](screenshots/ubuntu/camera-demo.png)

## 实机画面

这些画面由手机本身运行的独立 GNOME 会话生成。使用临时用户资料、软件渲染和虚拟显示输出，禁用了外网。画面用于说明窗口布局和登录前状态。

![Codex ARM64 登录界面](screenshots/ubuntu/codex.png)

![CC Switch ARM64 中文初始设置](screenshots/ubuntu/cc-switch.png)

<details>
<summary>展开查看 Codex 竖屏布局</summary>

<img src="screenshots/ubuntu/codex-portrait.png" width="360" alt="Codex 竖屏登录页">

</details>
