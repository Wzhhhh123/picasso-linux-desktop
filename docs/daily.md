# 在 K30 5G 上日常使用 Ubuntu

[首页](../README.md) · [安装](install.md) · [应用](apps.md) · [恢复](recovery.md) · [Alpine 旧版](https://github.com/Wzhhhh123/picasso-linux-desktop/blob/v0.1.0-alpha.3/docs/daily.md)

## 开机和数据

成功刷入并回读 boot 后，开机进入 Ubuntu 的 `picasso` 普通用户。数据在手机自己的 ext4 上。打开终端检查系统和工作目录。

```sh
. /etc/os-release
echo "$PRETTY_NAME"
uname -rm
cat /proc/1/comm
findmnt -no SOURCE,FSTYPE /
df -h /
echo "$HOME"
```

Ubuntu 版应显示 `Ubuntu 24.04.5 LTS` 或相应的后续 Noble 更新、`7.3.5-picasso-r3 aarch64`、`systemd` 和 `/dev/sda34[/ubuntu-noble] ext4`。在第一次 `test-boot` 之后、`flash-boot` 之前重启，仍会启动原来的 boot。看到 Alpine 时先核对是否还在临时试启动或 RAM 救援环境，勿重复格式化。

新安装的默认主目录为 `/home/picasso`，推荐用 `~/Projects` 存代码，`~/Documents` 存文档，`~/Downloads` 放下载的文件。历史迁移的路径可能不同，始终以 `$HOME` 为准。首次准备重要项目之前，先确认手机与电脑两边有可恢复的副本。`.local/original-boot.img` 只备份了 boot。

> [!WARNING]
> 默认自动登录，关闭了自动锁屏、深度睡眠和磁盘加密。短按电源键只切换背光。拿到手机的人可能读到文件和已登录应用。请保管手机和配对电脑，定期把项目和重要资料备份到独立的加密存储。不要在这台实验机上保存唯一的密钥或恢复码。

## 触屏、旋转与输入

某些重启后，桌面出现时触摸还在初始化。若匹配到已知的面板异常，开机检查会让亮着的屏幕短暂熄灭约一秒并重新点亮，最多一次。请等到开机约两分钟再判断。如果图像仍在刷新却始终不能点，请用 USB 查看[触控自检](recovery.md)。正常启动不需要手动切屏。

- 内屏配置为 1080 × 2400、120 Hz、150% 缩放。竖屏通常有 720 × 1600 个逻辑像素，横屏为 1600 × 720。可以在“设置 → 显示器”里调整缩放。屏幕按键太小时可以尝试 200%，空间不足时换横屏。
- 从左侧 Dock 打开“显示应用程序”，搜索“终端”或“文件”。单击输入框会尝试唤起屏幕键盘。GNOME 也支持从屏幕底边向上拖出键盘。在“设置 → 无障碍 → 输入”检查屏幕键盘。外接键盘可用 Super + 空格切换英文与智能拼音。
- 将手机竖直拿起再换方向。平放时旋转服务忽略方向变化。桌面会尽量使用 Mutter 原生旋转，外接鼠标等使它不接管时由辅助服务处理。应用菜单的旋转开关或下列命令可锁定、恢复自动旋转，最后一条只检查四种变换能否应用。
- 触屏是内核直接多点输入。程序还要自己支持手势，部分传统桌面程序会将手指当成鼠标。双指缩放请在支持触摸的应用里试，避免用单个旧应用判断触屏硬件。

```sh
picasso-rotation --lock
picasso-rotation --auto
picasso-rotation --verify
```

## 终端、sudo 和 root

在桌面终端运行 `whoami` 应显示 `picasso`。`sudo` 提示时输入**当前普通用户**的密码，`su -` 使用 **root** 密码。输入时通常没有星号回显。不要用管理员身份启动图形桌面、浏览器、Codex 或 AppImage。

```sh
id
sudo -v
sudo -i
whoami
exit
```

若希望使用 root 自己的登录环境，单独运行 `su -`，结束后 `exit`。普通用户用 `passwd` 改自己的密码，管理员用 `sudo passwd root` 为 root 设置独立长密码。设置密码不自动开放无线密码登录。

## 三种 SSH 通道

### USB 网卡

配对电脑从原安装器目录执行 `python picasso.py ssh`。USB NCM 使用 IPv6 链路本地地址上的独立服务，密钥来自安装时生成的 `.local/client`。USB 不要求手机能访问互联网，也不依赖无线的 `ssh.service`。登录后是 root，执行前请检查命令。

Ubuntu 会尝试把每条 USB SSH 从手机发往电脑的速率限制在 12 MiB/s，缓解传输末尾长时间停顿。实际文件传输速度还受加密、压缩和电脑处理速度影响。这个限制不作用于 Wi-Fi 或早期的 RAM 安装环境。独立备用终端用下面的串口命令。

### USB 串口

```console
python picasso.py ssh --serial
```

适用于配对过的 Ubuntu，仍需要正常工作的 USB 控制器、ACM 串口和手机端服务。Windows 需要 PATH 中有 PowerShell 7 的 `pwsh.exe`，Linux 需要 Python 3 以及当前用户有串口权限。请先退出串口助手。此路径在串口上传输 SSH，仍校验安装时保存的服务器公钥和系统身份。为避免突发传输中断，串口回传有限速，适合短命令和少量日志。意外关闭窗口后等约一分钟再重连。仅用于交互式维护，不可代替安装流程。完全锁死时串口也可能无响应。

### 可选的局域网登录

全新安装默认只有 `127.0.0.1:2222`。以下设置仅允许**指定私网中的一台电脑**用配对密钥登录 root。先让手机通过“设置 → Wi-Fi”连接可信网络，在电脑查看同一子网的 IPv4 地址。执行前先核对电脑和手机各自的地址。下列步骤在手机桌面终端逐行进行。

```sh
ip -4 addr show wlan0
read -r -p '输入本机信任的电脑 IPv4 地址 ' client
sudo picasso-wifi-ssh trust-current "$client"
sudo systemctl is-active ssh
sudo ss -lnpt 'sport = :2222'
sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

手机在当前 NetworkManager 连接配置下监听自己获得的地址。电脑换 IP 时，请重新确认并授权新地址。切换到别的网络后，无线访问默认收回。地址可被重新分配，**不要仅靠 IP 来鉴别身份**。公版默认只开密钥认证。

在电脑安装器目录中，把下面的 `PHONE_IP` 换成手机的私网地址。首次连接时逐字核对刚才手机显示的主机指纹，若不一致请中止。

```console
ssh -o IdentitiesOnly=yes -o ServerAliveInterval=10 -i .local/client -p 2222 root@PHONE_IP
sftp -o IdentitiesOnly=yes -i .local/client -P 2222 root@PHONE_IP
```

SFTP 登录为 root。写入普通用户家目录的文件会受所有权影响，建议用普通用户管理项目。结束无线授权时用手机桌面或 USB 登录后运行 `sudo picasso-wifi-ssh disable`。这会撤销新的无线登录，不会清除 USB 配对。SSH 由 `ssh.service` 管理，`ssh.socket` 已屏蔽。配置检查必须使用 `sudo /usr/sbin/sshd -t -f /etc/ssh/ssh-picasso.conf`。

## Wi-Fi 空闲重连诊断

部分路由器在手机一段时间无流量后会断开关联，内核有时还会记录移除密钥超时。USB SSH 能用且桌面仍有响应时，可通过电脑的 `python picasso.py health` 比较 `deauth` 和 `wlan_timeout`。空闲后的首次登录可能需要十几秒。

上面的 SSH 示例在会话空闲时每 10 秒尝试一次保活。参考机这样连了一小时没有新增掉线记录。仅使用服务端 20 秒保活的一次半小时测试也没有新增掉线记录。中间断开 SSH 的 15 分钟内有 10 次掉线重连，见[对照记录](validation.md)。保活随连接结束而停止，会增加少量流量和功耗，不能保证所有路由器都有效。

在手机的**普通用户**终端运行 `picasso-wifi-check --minutes 30`，在开始前和结束后各记一次计数。这会每 20 秒向当前私有局域网的 DHCP 网关发一个 TTL 为 1、数据长度为 0 的 ICMP Echo，请只在自己有权测试的网络运行。Ctrl+C 停止。接入配置、地址或网关变动时会退出。该工具默认关闭，不会添加后台任务或更改代理。网关不答 ICMP 时，不能仅凭零回复认定 Wi-Fi 不可用。

## 蓝牙、声音与供电

- 目前有配对记录的是经典蓝牙 BR/EDR 的 HID 键鼠。多模式设备可优先试“蓝牙 3.0”一档。只支持低功耗蓝牙的键鼠还缺实机验收。
- 在“设置 → 蓝牙”打开蓝牙，在键鼠上主动进入配对模式，按屏幕提示完成确认。已有配对时先唤醒外设。部分键盘需要由键盘主动发起重连。控制器上电、保存配对和设备持续传入事件是三种不同结果。连接反复断开时保留 USB，参阅[键鼠实测](validation.md)。
- 声音走 PipeWire、WirePlumber 和本机 UCM 路由。首次播放请从很低的音量开始。`wpctl status` 查看输出和输入。避免强制写入功放寄存器或启用超量放大。
- GNOME 电池百分比来自 PM7250B 的估算。电脑 USB 口可能只够维持轻负载，亮屏编译时即使显示充电也可能净放电。降低亮度，使用合规电源，保持通风。`sudo /usr/local/lib/picasso-checks/power.py --seconds 120` 检查一段时间内的电流和电压趋势。
- 驱动的 `Good` 和 4,500 mAh 为固定报告值，无法说明电池损耗，aoss0 温度也无法代表电芯。上游驱动在部分电源上可能尝试提高电流限制。仅实测电脑 USB 数据口，不建议使用未经验证的快充或无人看管充电。发现机身异常发热、异味或鼓包应停止使用。详见[充电限制](kernel.md)。
- 保存文件后使用系统菜单关机或 `sudo systemctl poweroff`。测试时保留充足电量。普通重启用 `sudo systemctl reboot`。电源键长按只在完全无法操作时作为最后手段。

## 更新和备份

先运行 `sudo apt update`、`apt list --upgradable` 和 `apt-get -s upgrade` 查看计划。升级前备份，保证稳定电源。为保留已验证的硬件配置，请逐项检查显示、蓝牙、音频、OpenSSH 和应用版本变化。发行版通用内核不包含本机启动所需的全部补丁与专用引导容器，`apt` 更新不会重建本项目的 boot 镜像。避免直接跨发行版升级或自动执行不明维护脚本。

如需备份，可从电脑用 SFTP 的 `get -R` 复制目录，或先在手机以普通用户执行下列命令，再把打印出的归档和校验文件复制到另一台设备。请先停止正在修改这些目录的程序，并保护归档中的隐私信息。

```sh
cd "$HOME"
backup=$(mktemp "$HOME/picasso-backup-XXXXXXXX.tar.gz")
tar -czf "$backup" Documents Projects && sha256sum "$backup" > "$backup.sha256"
printf '%s\n' "$backup"
```

该示例只备份两个目录。下载、图片、浏览器配置和应用数据需按需单独备份。定期检查压缩包完整性和可恢复性，不要把备份直接上传到公共仓库。
