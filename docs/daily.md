# 日常使用与维护

[安装](install.md) · [Codex / CC Switch](apps.md) · [恢复](recovery.md)

## 触屏桌面

启动后进入 `picasso` 的 GNOME Wayland 会话。底部 Dock 左边的九宫格打开应用列表。点击文本框使用屏幕键盘，输入源提供英文键盘和中文拼音。触控体验取决于应用本身，GTK 和原生 Wayland 应用通常比传统 X11 软件更合适。

- **电源键**短按只控制背光。屏幕熄灭时应用仍在运行，触摸仍可能产生输入。此版本没有可靠的安全锁屏和深睡，注意电量与发热。
- **旋转**使用内置加速度计和 GNOME 显示变换。可从快速设置锁定方向，也可以打开旋转工具。横屏更适合看代码。
- **桌面终端**以 `picasso` 登录。`sudo -i` 输入桌面用户密码，`su -` 输入 root 密码。两个密码在安装时分别设置，应用不需要 root。管理员终端由 sudo 验证。
- **存储**位于机内 ext4。`~/Projects`、`~/Documents`、`~/Downloads` 在可选 Codex 环境中同样可写，请定期导出。`/run`、`/tmp` 和大部分系统日志为内存文件系统，重启即清空。
- **重启**先保存工作，在终端执行 `sudo /sbin/reboot`。关机用 `sudo /sbin/poweroff`。不要以长按电源代替日常关机。首次临时启动尚未刷 boot 时，请按安装文档回到 fastboot。

本机使用 BusyBox init、GDM 和 elogind。网络通过 NetworkManager 管理，`systemctl` 不适用。基础软件使用 Alpine `apk`。例如先在终端执行 `apk search 包名`，确认架构和来源再用 `sudo apk add 包名`。本项目依赖特定的内核、模块和桌面组合，整套跨版本升级前先备份。

## USB 管理

在第一次安装时的电脑上打开项目目录，保留原 `.local/`。

```console
python picasso.py ssh
```

此命令用设备专用私钥和配对时的 USB 主机公钥登录 root。Dropbear 监听 USB 22，禁止密码和端口转发。ACM 负责状态与救援，串口也没有免认证 root shell。RAM 阶段使用 `python picasso.py ssh --ram`。

## Wi-Fi 和受限制的 SSH

1. 从 GNOME 设置连接自己的 Wi-Fi。只在你信任的专用网络启用远程登录。
2. 在**手机终端**或 USB root 会话里执行下列命令。将 `客户端IPv4` 替换成你的电脑在这个私有子网的 IPv4 地址。已经是 root 时去掉 `sudo`。

```sh
sudo /usr/local/sbin/picasso-openssh trust-current 客户端IPv4
sudo rc-service sshd status
sudo ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

3. 在**电脑**上使用安装时生成的私钥。将 `手机IPv4` 换成 status 显示的地址。首次连接请逐字核对上一条输出的主机指纹，拒绝不匹配的连接。Wi-Fi OpenSSH 和 USB Dropbear 使用不同主机密钥。

```console
ssh -o IdentitiesOnly=yes -i .local/client -p 2222 root@手机IPv4
sftp -o IdentitiesOnly=yes -i .local/client -P 2222 root@手机IPv4
```

为减少局域网空闲连接掉线，SSH 服务端仅在已建立的会话里每 20 秒检查一次空闲连接。它不会为无人使用的 Wi-Fi 主动发送外网请求。若手机、路由器或网络本身断开，仍需重新连接。重要文件传输前请保留 USB 救援通道。

公版 OpenSSH 缺省只监听回环地址，Wi-Fi 采用当前 NetworkManager 配置 UUID、同网段单个客户端地址、客户端密钥三项限制，禁止密码、键盘交互和端口转发。换路由器或电脑地址变动后需重新绑定。不要把 SSH 转发到公网。可以用 `sudo rc-service sshd disable` 关闭并禁止下次自启，`enable` 恢复。`stop` 仅停止当前监听，已有登录会话可能继续存在。`start`、`restart`、`checkconfig` 和 `status` 可用于排障。此管理脚本不影响 USB 22。

## 备份和数据安全

用 SFTP 导出普通项目和文件即可。以 root 写回文件时要确认目标账号对文件有权限。更推荐在手机普通用户会话中把需要的目录先打包，再用 SFTP 取走。

```sh
cd "$HOME"
umask 077
tar -czf "/tmp/projects-backup-$$.tar.gz" Projects Documents
printf 'Backup path /tmp/projects-backup-%s.tar.gz\n' "$$"
```

此示例只用于小项目，`/tmp` 为约 1 GiB 的内存盘，空间不够时请分批 SFTP 复制。取走后在电脑打开备份核对，随后删除手机端这份临时归档。项目中可能有 `.env`、SSH 配置或 Git 历史，请加密保存，不要发到 issue。归档不包含下载目录、系统设置和 Codex 凭据。

**自动登录意味着拿到手机的人可能直接查看本地文件。** BL 解锁和未加密的 ext4 也使离线读取成为可能。不要在这里保存唯一的密钥、助记词或无法承受泄露的代码。
