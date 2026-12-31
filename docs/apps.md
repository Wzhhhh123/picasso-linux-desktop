# 在手机上使用 Codex 与 CC Switch

[返回首页](../README.md) · [日常使用](daily.md) · [实测与限制](validation.md)

参考机使用过 OpenAI 官方 Linux ARM64 桌面包、同包内的 CLI，以及 CC Switch ARM64 AppImage。手机系统是 Alpine Linux，桌面是 GNOME。安装器为依赖 glibc 的应用单独展开 Ubuntu Base 24.04.5 ARM64，应用通过普通用户的 Bubblewrap 隔离环境运行。它们不需要用 root 打开。

| 组件 | 参考机版本 | 来自哪里 |
| --- | --- | --- |
| Codex 桌面版 | `chatgpt` 26.1218.102019，arm64 | [官方 Linux ARM64 指定版本](https://persistent.oaistatic.com/codex-app-prod/linux/deb/pool/main/c/chatgpt/chatgpt_26.1218.102019_arm64.deb) |
| Codex CLI | `0.180.0-alpha.5.1` | 上述包附带的可执行文件 |
| CC Switch | 4.0.66，ARM64 | [上游发布页](https://github.com/farion1231/cc-switch/releases/tag/v4.0.66) |
| Ubuntu Base | 24.04.5，ARM64 | [Ubuntu 官方镜像目录](https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/) |

## 可选安装

先完成 GNOME 安装和 `verify`，连接能访问 Ubuntu Ports 的 Wi-Fi，电脑可访问对应下载站。手机建议保留 10 GiB 以上空间，并确保电量充足、温度合适。当前命令**同时安装两个应用**，对已有 `/opt/picasso/ubuntu` 拒绝覆盖。阅读 [两个上游的许可](sources.md)，同意后再执行。

```console
python picasso.py apps
```

电脑下载并校验三个文件，再通过已配对的 USB 通道传给手机。手机在单独的挂载命名空间中使用 Ubuntu 签名仓库安装依赖，耗时较长。可选 `--tuna` 使用清华 Ubuntu Ports 镜像，不改变全局代理。

也可以先在电脑准备以下两个已核验的 ARM64 包，路径可自定。

```console
python picasso.py apps --codex-deb "chatgpt_arm64.deb" --cc-appimage "CC-Switch-v4.0.66-Linux-arm64.AppImage"
```

程序只接受 [apps.py](../src/picasso/apps.py) 和 [apps.sh](../installer/apps.sh) 中核对过的 SHA-256。优先使用官方软件源的指定版本，另有官方 `latest` 链接作为备用。备用地址也必须匹配同一个校验值。上游替换或下架文件时，安装器会拒绝未核验的新包。已有匹配文件可使用本地参数，否则等待重新验证的版本。不要为绕过报错删除校验或随便改散列，CC Switch 的 AppImage 解包偏移也随版本变化。应用包没有随本项目再分发。

在应用安装启动后，手机端工作独立于 SSH 连接。如果 USB 中断，在 `python picasso.py ssh` 中用以下只读命令检查。找到刚才命令打印的目录，不要盲目重复运行 apps。

```sh
ls -dt /var/lib/picasso/app-*
```

进入对应目录后用 `tail -n 12 install.log` 和 `cat status` 查看。`ok` 表示完成，`failed` 表示停止。还没有 status 时先检查进程，不要强行重启。若 apt 或 dpkg 已经中断，确认没有安装进程后可用 `/usr/local/sbin/picasso-ubuntu dpkg --audit` 检查。不要删除正在使用的运行环境、项目或账号目录。

## 启动和自检

在手机桌面打开应用列表，搜索 **Codex** 或 **CC Switch**。Codex 会被尝试固定到底部 Dock。若图标缓存未刷新，先用普通用户终端执行以下命令检查。

```sh
cd ~/Projects
codex --version
codex-shell -c 'dpkg-query -W chatgpt'
picasso-codex-test
```

`picasso-codex-test` 创建一个临时项目，检查 UTF-8、Git、C、Python、Node、ripgrep 和 Codex CLI 沙箱，完成后清理。它不发起模型请求。图形入口分别是 `codex-desktop` 和 `cc-switch`，命令行入口是 `codex`，需要 Ubuntu 工具链时进入 `codex-shell`。

- Codex 桌面使用 Wayland 和输入法协议，默认为软件绘制以减少 GPU 压力，保留 Chromium 沙箱。CC Switch 使用普通用户解包，避免依赖宿主 FUSE。GNOME 仍可使用 Freedreno。
- 电脑端的登录不会自动转移到手机。登录、订阅、地区可用性和联网由用户自行安排。项目不会配置代理、VPN、表单、账号或 API 密钥。首次启用密钥环时请自行保存密码。
- `~/Projects`、`~/Documents`、`~/Downloads` 以读写方式与 Codex 共享。不要给予不可信项目额外权限。应用环境的系统目录只读，隔离环境仍能联网并使用部分桌面服务，不能当作安全运行恶意代码的虚拟机。
- Codex 的个人目录在 `~/.local/share/picasso-codex/home`。CC Switch 的个人目录在 `~/.local/share/picasso-apps/cc-switch-home`。两者共享前者下面的 `.codex`，CC Switch **可以读取和修改 Codex 的配置与认证文件**。切换供应商前请确认目标和隐私条款，保留自己的加密备份。
- 不要把应用日志、账号目录、`auth.json`、`config.toml` 或含敏感项目的窗口截图上传到 GitHub。示例图在断网且没有个人数据的临时会话中拍摄，不证明任何地区或网络能登录。
