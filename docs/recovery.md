# 故障处理与恢复

[安装步骤](install.md) · [验证范围](validation.md)

原则是先确认现在运行的是哪一个系统、手机是否正在写入、哪些备份还在。**不要通过重复格式化、删除 `.local`、改 UUID 或强制重刷来试错。** 任何时候都不要在非原厂系统上重锁 Bootloader。

| 情况 | 可以做什么 |
| --- | --- |
| `prepare` 下载或散列不符 | 网络中断先检查系统时间、磁盘和网络，重跑原命令复用分段。若提示已完成的缓存文件散列不符，只把报错的那个文件移到项目外，核对版本后再运行。上游已换版时停下，不降低校验要求 |
| `trial` 无设备或超时 | 只接一台已解锁的标准版，确认传统 fastboot、数据线、签名驱动与 USB 口。检查 USB 是否被虚拟机接管。不要改产品名称校验 |
| 试启动后黑屏 | 救援系统不启动 GUI。等约一分钟看 NCM 与 ACM 是否同时出现，重试 `inspect`。关闭串口占用程序、检查 USB 网卡 IPv6 链路本地地址。若仍不可用，且确定没有写入任务，按机型进入 fastboot |
| `stage` 失败 | 保留屏幕最后一段错误。在 `ssh --ram` 里检查 `/run/noble-identity.log` 和 `/run/vendor.log`。检查电量、散热、RAM、固件及文件散列。确认任务已停止，回到 fastboot，重新 `trial`、`inspect` 再 `stage --ubuntu`。已校验的电脑缓存会复用 |
| `install` 后断线 | 保持供电，不要重启。重接 USB，运行 `python picasso.py status`。若显示 working 就继续等待。若显示完成，按文档执行 `to-fastboot`。命令只查询原任务，不会启动第二次安装 |
| `status` 找不到任务或显示 failed | 不要认为磁盘仍完好，也不要直接刷 boot。保持当前状态，从 `ssh --ram` 读取下文列出的标志和日志。确认现场后再做恢复决定 |
| `to-fastboot` 未回到引导加载器 | 等待正常关机完成，查看 `fastboot devices`。Ubuntu 由 systemd 请求重启到 bootloader，USB 会中断。若又进了系统，先正常关机，再按音量下和电源进入 fastboot |
| `test-boot` 后没有桌面 | 等待开机，试 `python picasso.py ssh`。若只出现救援接口，使用 `python picasso.py ssh --ram --pair`。核对根挂载和开机日志。**不要执行 flash-boot** |
| `health` 或 `verify` 报告内核阻塞、GPU 告警 | 保存文件，先检查 [状态计数](validation.md) 和实际桌面。即使后来短暂恢复，仍要排查后再考虑刷入。试启动再次验证失败时会撤销上一次通过记录 |
| `flash-boot` 中断 | 等 fastboot 客户端完全停止，确认当前引导状态。程序在尝试写入前记录一次性标志，禁止自动重写。若已启动新系统，运行 `verify` 回读内容。其余情况先用下文的救援模式检查 |
| 官方 App 版本或散列变化 | 按 [应用说明](apps.md) 使用已核对的本地版本。应用安装失败不会要求重新安装整个系统 |

## 查询状态和日志

RAM 安装阶段在电脑上执行 `python picasso.py ssh --ram` 后可检查下列文件。不存在的文件可能说明对应阶段还没开始。`install-started` 表示已经进入写入区域。`install-complete` 与最终状态必须同时正确，单独看到一个文件不代表成功。

```sh
cat /proc/uptime
cat /run/picasso-job/state
tail -n 25 /run/picasso-job/log
ls -l /run/desktop-ready /run/install-started /run/install-complete
cat /proc/mounts
blockdev --getro /dev/sda34
```

桌面运行时用 `python picasso.py ssh`。以下只能检查当前状态，不会自动重启服务。

```sh
uptime
cat /proc/loadavg
cat /sys/kernel/rcu_stall_count
cat /sys/fs/ext4/sda34/errors_count
cat /run/picasso-health
systemctl --failed --no-pager
systemctl is-active picasso-watchdog picasso-health gdm bluetooth NetworkManager ssh
/usr/local/lib/picasso-checks/system.py --all
journalctl -b -u picasso-health -u picasso-watchdog -u gdm -n 30 --no-pager
ps -eLo stat,comm,wchan:32 | grep '^D' | head
dmesg | grep -Ei 'rcu: INFO|blocked for|watchdog: BUG|hangcheck|GPU fault|I/O error' | tail
```

如果触摸卡住但 SSH 还活着，先保存工作并复制需要的日志。确认没有安装或系统升级在写入后，可在 Ubuntu 中执行 `sync && systemctl reboot`。临时启动时，普通重启会回到手机原来的 boot。若它无法引导，请重新进入 fastboot。不要公开原始日志、SSH 主机信息、设备序列号或网络名称。

### 有桌面却无法触摸

开机后先等约两分钟。通过 USB 登录 Ubuntu 后检查以下内容。

```sh
cat /sys/bus/spi/devices/spi0.0/state
cat /sys/bus/spi/devices/spi0.0/statistics/{errors,timedout}
journalctl -b -u picasso-touch-start --no-pager
dmesg | grep -E 'panel-xiaomi-g7a.*power mode|spi0.0: (boot crc|normal run|still not scanning)' | tail -12
```

参考机扫描时显示 `state=0xa3`，手指接触后 `contacts` 应增加。扫描状态只能说明控制器启动。若始终是 `0xa0`、`contacts=0`，即使桌面和 SSH 正常也不要继续刷入。记录是否出现 `pm=0x0c`、`boot crc flags 0x21` 和 `still not scanning`。已有 `SPI transfer timed out`、RCU 或存储错误时优先排查内核问题。

`picasso-touch-start` 仅在[特定故障](kernel.md)下尝试一次熄屏和点亮，正常退出后显示 `inactive (dead)` 属于预期。日志显示 `FW01 scanning at 0xa3` 表示扫描已恢复。若没有安全的操作时机，服务会退出，不会循环切屏。调试时可用 `sudo touch /etc/picasso-touch-start.disabled` 跳过下次开机检查，用 `sudo rm -f /etc/picasso-touch-start.disabled` 恢复。切勿为测试连续强制断电。

### 已装 Ubuntu，USB 网卡也不通

先保留已经能对话的终端，关闭其他串口占用程序。在原配对电脑的安装器目录中执行以下命令。

```console
python picasso.py ssh --serial
```

程序要求安装时保存的 USB 主机公钥和设备标识仍然匹配。Windows 需要 PowerShell 7 的 `pwsh.exe`，Linux 需要访问 ACM 串口的权限。这个通道不依赖 Wi-Fi 或 USB 网卡，但仍依赖手机内核、USB 控制器和串口服务。若物理 USB 已卡死，可能也无法登录。密钥不符请检查是否选错安装目录或手机，保留原配对文件。

一次只能开一个串口终端。它适合运行短命令和查看少量日志，回传做了限速。意外关闭客户端后先等约一分钟，让服务端检测断线并释放串口，再从原目录重试。参考机在一次[异常断线测试](validation.md)中约 23 秒释放。若仍失败且可通过触屏或另一条 SSH 登录，检查以下两项服务和回环监听。正常时两个服务均为 `active`，2224 只监听 `127.0.0.1`。该端口仅供串口中继使用，请不要把它暴露到无线网络。

```sh
systemctl is-active picasso-serial.service picasso-loopback.service
ss -lnt 'sport = :2224'
```

如果只有桌面卡住而内核、存储和 SSH 都正常，先用 `systemctl status gdm --no-pager` 判断状态。确认愿意关闭所有图形窗口并已保存数据后，可执行 `sudo systemctl restart gdm` 重新登录。仍在安装或拷贝时请先等后台工作结束。

## 区分断网、桌面停滞和整机冻结

- Wi-Fi 断线时先试配对的 USB SSH。背光关闭不等于死机，短按一次电源键唤醒。如果 USB 也断开，先排除虚拟机接管、线材和端口故障。
- 通过 USB 网卡传大文件时，参考机曾在接近传完时停顿十几秒，此时桌面和内核心跳仍然正常。Ubuntu 桌面版增加了[回传限速](validation.md)。保留现有会话，给传输留出重试时间。安装写盘中断时先看 `status`，不要再次执行 `install`。已装 Ubuntu 且串口能应答时，可用它检查 `uptime` 和 `/run/picasso-health`。
- 只看见 `wlan_timeout` 增加、没有 RCU 或存储错误且桌面仍能操作时，参考[无线诊断](daily.md)。USB 服务独立于 Wi-Fi 上的 OpenSSH。某些发行版镜像中 `ssh.socket` 被屏蔽是预期行为，这里使用 `ssh.service`。
- r3 的 `picasso-watchdog` 每 5 秒左右给硬件看门狗发送心跳。若整个系统彻底停摆，芯片可能在约 30 秒后复位。局部内核阻塞时，`picasso-health` 必须观测到特定 RCU 与网络等待，或 RCU 和 CPU 计数的组合证据持续约 120 秒，才请求正常重启。此后给系统最多 90 秒关机，必要时才停止心跳。系统调度、驱动和电源状态都会影响实际时间。
- 该设计避免为一次网络波动或应用卡顿重启整机。单个应用、GNOME 或触屏无响应时，看门狗可能一直正常工作。连续短时间多次启动会暂停自动恢复以限制重启循环。请检查 `/run/picasso-recovery-paused`、`/var/lib/picasso/last-stall.json` 和 `journalctl -b -1 -k`。完全锁死或掉电可能来不及保存记录。
- 所有通道都无法使用、等待数分钟仍未恢复且无法正常关机时，长按电源约 10–15 秒是最后手段，可能导致数据丢失。**安装写盘时不要主动测试看门狗，不要杀死或挂起它。**

## 从原配对电脑启动一次救援系统

仅在手机已处于 fastboot 且原来的写盘工作已经停止后使用。要求原来的 `.local`、匹配设备和 `trial.img`。先执行第一条，等到新的 USB 网卡和串口枚举后执行第二条。

```console
python picasso.py rescue
python picasso.py ssh --ram --pair
```

救援时内核默认把整块 UFS 设为只读。以下示例只适用于确认装过本项目、`blkid` 显示正确 ext4 UUID 的 `userdata`。先与自己电脑的 `.local/device.json` 核对，内容不要公开。

```sh
cat /sys/class/block/sda34/uevent
blockdev --getro /dev/sda34
blkid /dev/sda34
```

确认是本机对应的文件系统、块设备为只读、没有异常 I/O 后才可考虑只读挂载。`noload` 禁止日志重放，异常掉电后看到的内容可能不完整。不要在已挂载文件系统上做修复。

```sh
mount -t ext4 -o ro,noload,nosuid,nodev,noexec /dev/sda34 /mnt
ls -la /mnt/ubuntu-noble/home/picasso
umount /mnt
```

挂载失败请停下，优先找有经验的人对副本做数据恢复。根 UUID、设备密钥或关键文件不符时，正常启动会尝试退回 RAM 救援，不会自动格式化或执行写入式 fsck。

## 还原与退出

`original-boot.img` 是安装前的 **boot 分区单独备份**，并非 Android 全机备份。若你在 `install` 前停止，原 boot 和 userdata 应保持未写入，重新启动即可回到原先状态。若原系统本来就空，仍需使用原有恢复方案。

完成 `install` 后，原加密数据和应用无法通过恢复 boot 找回。要恢复 Android，先把 Linux 文件导出并核实，再按小米提供的机型、地区和防回滚要求选择完整原厂恢复流程。恢复过程可能再次清空整机，切勿使用带有自动重锁的脚本。项目不代替厂商救砖工具，不附带通用 rawprogram、EDL 文件或跨机型镜像。

若仍保留已验证的专用 `desktop.img`、正确的 ext4 根、配对电脑和原状态，且还没尝试写 boot，可安全回到 fastboot 再次使用 `test-boot`。一次性写入标志已经设置时不要手改状态绕过检查。
