# 从 fastboot 安装 Ubuntu 24.04 ARM64

[返回首页](../README.md) · [故障与恢复](recovery.md) · [应用](apps.md)

适用于 [v0.2.0-alpha.1](https://github.com/Wzhhhh123/picasso-linux-desktop/releases/tag/v0.2.0-alpha.1) 的全新安装。旧版 Alpine 见 [v0.1.0-alpha.3 的文档](https://github.com/Wzhhhh123/picasso-linux-desktop/blob/v0.1.0-alpha.3/docs/install.md)。曾经安装过 Alpine 的用户也要先导出个人资料。本流程不做原地升级。请使用新的本地目录，保留旧目录和备份。

> [!CAUTION]
> 这个流程面向能自行恢复原厂系统的开发者。试启动引导代码本身就有风险。安装会永久清空 userdata，无法保留 Android 或双系统。请勿直接把整页命令依次粘贴运行。每步看到预期结果后再继续。

## 1. 检查手机、备份和电脑

在 [Releases](https://github.com/Wzhhhh123/picasso-linux-desktop/releases) 选择同一版本的附加安装 ZIP 和同名 `.sha256`，两者放在一个空目录中。**本项目 ZIP 是电脑端工具，不可直接刷入。** 用下载页展示的 SHA-256 一起核对，匹配后解压。GitHub 自动生成的 `Source code` 归档使用另一种打包方式，不适用此校验文件。

Windows 在下载目录执行以下命令，确保仅放一对文件。Linux 可用 `sha256sum -c picasso-linux-desktop-*.zip.sha256`。

```powershell
$zip = @(Get-ChildItem -File 'picasso-linux-desktop-*.zip')
if ($zip.Count -ne 1) { throw 'Expected one installer ZIP' }
$expected = ((Get-Content -LiteralPath ($zip[0].FullName + '.sha256') -Raw) -split '\s+')[0]
if ((Get-FileHash -LiteralPath $zip[0].FullName -Algorithm SHA256).Hash -ne $expected) { throw 'Checksum mismatch' }
Expand-Archive -LiteralPath $zip[0].FullName -DestinationPath . -ErrorAction Stop
```

- 仅适用 **Redmi K30 5G 标准版 8 + 128 GB**。核对包装、机型、容量和 `fastboot getvar product`，不要仅凭相同 SoC 或代号判断。
- Bootloader 已解锁，可进入传统 fastboot 并允许 `fastboot boot`。不支持 fastbootd。解锁通常会清空手机，这里不执行解锁。
- 保留完整原厂 GPT、super 内的 vendor 和 odm、persist、modem、dsp、蓝牙等分区。Android 无法启动时也要有完整厂商固件。重分区、损坏、替换动态分区、仅剩 fastboot 且 vendor 也被擦掉的手机可能无法安装。
- 先备份照片、文档、验证器、恢复码等到另一台设备，核实能还原。准备好自己机型的官方恢复方案和原厂 boot.img。安装器稍后只备份当前 boot。如果它原来就坏了，备份也无法启动。
- 电脑预留至少 8 GB 可用空间，关闭自动睡眠，保持时钟正确。建议电量高于 70%，环境凉爽，使用能稳定供电的电脑 USB 数据口。准备和写入 userdata 前要求电量估计不低于 50%、电压高于 3.60 V 且不高于 4.45 V，aoss0 读数高于 0 °C 且低于 55 °C。aoss0 测的是芯片温度。驱动固定报告电池健康 `Good`，缺少电芯温度，无法据此判断电池安全。电池鼓包、异常发热或供电不稳时请勿尝试。
- 使用数据线直连，只接一台手机。不要让 Android 刷机工具、串口助手或虚拟机抢占 USB。**安装器在电脑原生系统运行**，手机在 RAM 中完成解压与校验，无需 Ubuntu 虚拟机。完整的 Ubuntu 桌面使用约 3 GiB，Codex 和 CC Switch 另装。
- 检查触控面板。这个版本仅接受原厂引导文件里已知的 Novatek FW01。准备阶段找不到匹配固件就会停下，替换过屏幕的手机尤其要谨慎。

同一解压目录一次只运行一条安装、准备、复核或采样命令，避免两个窗口覆盖配对和安装状态。操作系统会在原进程退出时释放 `.local/operation.lock` 的锁，文件会保留。请勿删除它或复制目录去绕过检查。已配对的普通 USB 和串口 SSH 可以并行使用。

### Windows 11

安装 [Python 3.10 或更新版本](https://www.python.org/downloads/)、系统可选功能 OpenSSH 客户端、[Google SDK Platform-Tools](https://developer.android.com/tools/releases/platform-tools)。将 `platform-tools` 放在 PATH，也可把解压后的整个目录放到安装器的 `.local/platform-tools/`。安装设备匹配的签名 fastboot 驱动。解压安装包到自己的本地目录，避开共享盘、云同步、双引号、百分号和美元符号。安装后如需 [USB 串口备用登录](recovery.md)，另装 [PowerShell 7](https://learn.microsoft.com/powershell/scripting/install/installing-powershell-on-windows)，并确认 `pwsh.exe` 在 PATH 中。

在该目录打开 PowerShell。下面只检查本机工具，若使用 `.local/platform-tools/`，可改为 `.\.local\platform-tools\fastboot.exe --version`。

```powershell
python --version
Get-Command ssh, ssh-keygen, curl.exe
fastboot --version
python picasso.py plan
```

### Linux

准备 Python 3.10+、curl、OpenSSH 客户端和近期版本的 fastboot。以下示例针对 Debian / Ubuntu。若系统中只有 `python3`，后文的 `python` 改为 `python3`。

```bash
sudo apt install python3 curl openssh-client fastboot
python3 picasso.py plan
```

通过发行版 udev 规则和组权限让**当前用户**能访问 fastboot 设备和对应的 `/dev/ttyACM*`（Debian 常用 `dialout` 组）。确保 USB NCM 接口为 UP、IPv6 链路本地地址可用。加入新组后需要重新登录。不要以 root 身份运行整套安装器，不要把串口权限放开给所有用户。Linux 主机路径仍需更多实机测试。

## 2. 在电脑生成 RAM 镜像

```console
python picasso.py prepare --ubuntu
```

首次会生成仅供本次安装的 Ed25519 客户端密钥，下载并核对上游 boot223、Alpine 救援环境、Dropbear 和本版的 `Image`、`bootstrap.tar.gz`、`root.tar.zst`，总计约 930 MB。解包回读 RAM 镜像并核对设备树里的 initrd 地址。再次执行会核对现有文件，保留原来的配对。**参数 `--ubuntu` 必不可少**，省略会选择旧版 Alpine。

如果只想先验证 RAM 和备份 boot，可以改用 `python picasso.py prepare --ubuntu --ram-only`，进入第 4 步前再运行完整的 `prepare --ubuntu`。离线复制预下载文件时，将同一发行版的上述三个文件直接放到 `.local/cache/v0.2.0-alpha.1/`，保留原名。上游的五个 RAM 输入放在 `.local/cache/`，名称及校验值见 [BOOT_INPUTS](../src/picasso/artifacts.py)。即使已缓存，仍要执行 prepare。

`.local/client` 是免口令的 root 登录密钥。项目目录仅允许自己访问，建议启用电脑全盘加密。`.local/` 内还有设备绑定、主机公钥、原 boot、两个专用镜像和软件缓存。不要上传、同步、截图或把这个目录交给别人。

电脑对已知长度的大文件尝试分段下载，最多三个并行请求，每段 2 MiB。HTTP 范围和长度必须匹配，最终按整个文件校验 SHA-256。如果服务器不支持分段，工具会尝试普通 HTTPS 下载。已收齐的分段暂存在本机缓存中的 `.parts` 目录，保留长度与本地散列。中断后重新执行原来的下载命令，工具会尝试只补齐缺失或损坏的分段。拼好后还要匹配预先固定的整包 SHA-256 才能使用。整包不符时丢弃这组分段。服务器不支持分段时的整文件下载不支持续传。

如需在电脑端优先采用清华 Alpine 镜像下载救援组件，Windows PowerShell 运行 `$env:PICASSO_MIRROR = 'tuna'`，Linux 运行 `export PICASSO_MIRROR=tuna`。仍会校验固定文件。Ubuntu 文件来自 GitHub Releases。下载超时或内容更新请见 [故障处理](recovery.md)，不要删掉校验。

## 3. 仅临时启动，验证 USB 和 boot 备份

关机后按住音量下和电源进入 FASTBOOT，连接电脑。检查 `fastboot devices` 只有一台。不要在公开日志里贴序列号。

```console
python picasso.py trial
```

程序核对 `product=picasso`、`unlocked=yes` 和 `is-userspace=no`，记录设备序列号的本地摘要，执行一次 `fastboot boot`。**不会刷 boot**。RAM 镜像只启动救援命令行和 USB 服务，手机屏幕可能没有桌面。待电脑同时出现 USB NCM 网卡和 ACM 串口后执行下一条。

```console
python picasso.py inspect
```

USB 串口返回本次安装标识和服务器公钥，电脑核对后，使用绑定到 USB 接口的 IPv6 链路本地地址建立密钥 SSH。安装器检查设备树、内核、SoC、分区名称、大小、起点、只读标记及占用情况。**将 `.local/original-boot.img` 和同名 `.sha256` 复制到安全位置**。备份必须为 134,217,728 字节，SHA-256 与手机回读一致。

临时环境可用 `python picasso.py ssh --ram` 登录。执行 `uname -a`、`cat /proc/meminfo` 等只读检查。只想试运行可以在此结束，关闭相关任务后在 RAM shell 执行 `sync && /sbin/reboot`。如果机内本来没有可启动的系统，请按设备方法重新进入 fastboot。

## 4. 在内存组装完整系统

在上一步已经配对的同一次 RAM 启动中，以下三种方式**仅选一种**。优先使用自动从当前 boot 备份校验出的 FW01。`stage` 会读取准备阶段选定的系统，显式加上 `--ubuntu` 可再次确认。

```console
python picasso.py stage --ubuntu
```

若当前 boot 已被换过，可从**同型号、同面板的合法自有原厂文件**里查找已验证的 FW01。命令里的文件名替换为实际路径。

```console
python picasso.py stage --ubuntu --stock-boot "stock-boot.img"
```

已经提取出原始触摸固件时，可用 `python picasso.py stage --ubuntu --touch-fw "fw01.bin"`。FW01 匹配的是完整文件内容，大小 139,264 字节。脚本不会猜测偏移或接受不匹配文件。Ubuntu 版拒绝 `--upstream-fw03` 及 `--refresh`。

电脑生成专用的 r3 桌面引导文件。此时只在电脑上保存 `.local/desktop.img`。经 USB 把压缩包传入手机内存后，用 GNU tar 保留文件权限、ACL 和能力。手机检查系统目录的属主、sudo、系统服务、内核模块和厂商固件，生成独立的 SSH 主机密钥与机器 ID。准备阶段持续数分钟，手机不需要联网。目标桌面尚未写入 UFS。

**只在出现 `Ubuntu prepared in RAM` 且确认所有数据已另行备份后继续。** 如果准备阶段失败，不要尝试跳到 install，也不要手工修改 `device.json`。按 [恢复文档](recovery.md) 处理。

## 5. 唯一一次清空 userdata

> [!WARNING]
> 下面一步会永久丢失 `/dev/sda34` 上的全部旧内容。目标大小必须是 114,936,492,032 字节。安装器不会缩小 Android、转换加密数据或创建第二个分区。

```console
python picasso.py install
```

核对屏幕提示，按原样键入带分区标识后缀的确认短语。分别两次输入 `picasso` 和 `root` 的新密码，两者要不同，10–128 个可打印字符，不含冒号。建议选择更长的唯一口令，确保当前键盘布局能输入。没有默认口令。

程序在手机端重新校验状态，格式化为 ext4、复制文件和权限、检查关键内容，最后写入系统就绪标记、同步并卸载，重新核对原 boot。**期间不要重启、拔线或重复执行 install。** USB 若意外中断，请重连并使用 `python picasso.py status`。它只看进度，工作仍在进行时稍后再查，只有明确完成才进入下一步。

## 6. 不刷 boot，先试桌面

看到安装完成后，分别执行下列命令。第一条请求回到引导加载器，等手机明确出现在 `fastboot devices` 再执行第二条。

```console
python picasso.py to-fastboot
python picasso.py test-boot
```

第二条仅临时加载新内核和 initramfs，使用已经写入手机的 ext4 根目录。稍候等待 GNOME 出现，再核对运行中的系统。

有时会在开机后约两分钟内看到一次短暂的黑屏再亮起，这是 G7A 面板和 FW01 触控的[开机检查](kernel.md)。等桌面稳定再执行下列命令。如果触控一直无反应，请先通过 USB 执行 [触控排查](recovery.md)。写入 boot 后的首次独立启动也请检查触控。

```console
python picasso.py verify
python picasso.py ssh
```

SSH 里用 `exit` 退出。检查屏幕点击、双指缩放、四方向、Wi-Fi、键鼠、USB 重连、终端和图形负载。运行一段时间，保存和备份文件。`verify` 检查 GNOME 会话、GPU 自检及阻塞告警、设备节点、SSH 配置和分区身份。再次验证若中断或失败，先前的试启动验证会失效。通过验证也**不能保证长时间稳定**。如果实际卡死或触控不工作，先不要刷 boot。

建议在电脑上执行下面的可选检查，同时在手机上测试触摸、键鼠、应用切换和背光。Ubuntu 每次检查后等待 4 秒。只做一次检查可省略 `--samples 60`。采样只读取手机状态，不会开启后台服务。试启动期间如果检查中断、发现重启、GNOME 无应答、RCU、GPU、阻塞或 ext4 告警，电脑会撤销上一次试启动验证。请保存工作，参考[指标说明](validation.md)排查后重新执行 `verify`。等检查结束再运行下一条安装命令。

```console
python picasso.py health --samples 60
```

## 7. 有条件地写入 boot

确认已保存桌面文件、充好电并通过试启动验证。第一条会再次检查并要求确认重启。等进入 fastboot 后再执行第二条。

```console
python picasso.py to-fastboot
python picasso.py flash-boot
```

确认词带有本次已验证镜像的 SHA-256 前缀。安装器两次核对已配对的设备、传统 fastboot 模式、128 MiB boot 和 `battery-soc-ok`。只执行 `fastboot flash boot`，不写 recovery、vbmeta、super、persist、modem 或 GPT，不重锁 Bootloader。回到 GNOME 后再次运行以下命令。

```console
python picasso.py verify
```

最终会核对本次启动 ID 变化，并读取 boot 中与镜像等长的前缀，验证 SHA-256。剩余分区填充不参与比较。尝试写过 boot 后，`apps` 和 `camera` 必须等这次回读成功才能安装。再次复核中断或失败时，旧的回读结果会失效。请先[排查原因](recovery.md)，不要重复刷写。完成验证后可以断开数据线。日常登录、提权、Wi-Fi SSH、备份及应用见[使用手册](daily.md)。
