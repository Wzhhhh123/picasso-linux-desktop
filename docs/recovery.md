# 故障处理与恢复

[安装步骤](install.md) · [验证范围](validation.md)

原则是先确认现在运行的是哪一个系统、手机是否正在写入、哪些备份还在。**不要通过重复格式化、删除 `.local`、改 UUID 或强制重刷来试错。** 任何时候都不要在非原厂系统上重锁 Bootloader。

| 情况 | 可以做什么 |
| --- | --- |
| `prepare` 下载或散列不符 | 网络中断先检查系统时间、磁盘和网络，重跑原命令复用分段。若提示已完成的缓存文件散列不符，只把报错的那个文件移到项目外，核对版本后再运行。上游已换版时停下，不降低校验要求 |
| `trial` 无设备或超时 | 只接一台已解锁的标准版，确认传统 fastboot、数据线、签名驱动与 USB 口。检查 USB 是否被虚拟机接管。不要改产品名称校验 |
| 试启动后黑屏 | 救援系统不启动 GUI。等约一分钟看 NCM 与 ACM 是否同时出现，重试 `inspect`。关闭串口占用程序、检查 USB 网卡 IPv6 链路本地地址。若仍不可用，且确定没有写入任务，按机型进入 fastboot |
| `stage` 失败 | 保留屏幕最后一段错误。RAM 中可读 `/run/build.log`、`/run/configure.log`、`/run/vendor.log`、`/run/picasso-build/apk.log`。检查电量、散热、可用内存、固件及索引。确认构建已停止，重新进入 fastboot，重新 `trial`、`inspect` 再 `stage`。镜像站换版可用 `stage --refresh`。已校验的电脑缓存会复用 |
| `install` 后断线 | 保持供电，不要重启。重接 USB，运行 `python picasso.py status`。若显示 working 就继续等待。若显示完成，按文档执行 `to-fastboot`。命令只查询原任务，不会启动第二次安装 |
| `status` 找不到任务或显示 failed | 不要认为磁盘仍完好，也不要直接刷 boot。保持当前状态，从 `ssh --ram` 读取下文列出的标志和日志。确认现场后再做恢复决定 |
| `to-fastboot` 未回到引导加载器 | 先等正常关机完成，查看 `fastboot devices`。桌面关机流程只在根分区已重新挂载为只读时请求 bootloader。若又进了系统，先正常关机，再按音量下和电源进入 fastboot |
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
cat /run/render.log
tail -n 20 /run/desktop.log
tail -n 20 /run/radio.log
tail -n 12 /run/picasso-bt.log
ps -eLo stat,comm,wchan:32 | grep '^D' | head
dmesg | grep -Ei 'rcu: INFO|blocked for|watchdog: BUG|hangcheck|GPU fault|I/O error' | tail
```

如果触摸卡住但 SSH 还活着，先保存工作并复制需要的日志。只有确认没有安装或系统升级在写入时才考虑 `sync && /sbin/reboot`。所有通道均失去响应、持续无法正常关机时，长按电源约 10–15 秒是最后手段，可能导致数据丢失。关机后重新开机也可能需要按音量下进入 fastboot。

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
ls -la /mnt/home/picasso
umount /mnt
```

挂载失败请停下，优先找有经验的人对副本做数据恢复。根 UUID、设备密钥或关键文件不符时，正常启动会尝试退回 RAM 救援，不会自动格式化或执行写入式 fsck。

## 还原与退出

`original-boot.img` 是安装前的 **boot 分区单独备份**，并非 Android 全机备份。若你在 `install` 前停止，原 boot 和 userdata 应保持未写入，重新启动即可回到原先状态。若原系统本来就空，仍需使用原有恢复方案。

完成 `install` 后，原加密数据和应用无法通过恢复 boot 找回。要恢复 Android，先把 Linux 文件导出并核实，再按小米提供的机型、地区和防回滚要求选择完整原厂恢复流程。恢复过程可能再次清空整机，切勿使用带有自动重锁的脚本。项目不代替厂商救砖工具，不附带通用 rawprogram、EDL 文件或跨机型镜像。

若仍保留已验证的专用 `desktop.img`、正确的 ext4 根、配对电脑和原状态，且还没尝试写 boot，可安全回到 fastboot 再次使用 `test-boot`。一次性写入标志已经设置时不要手改状态绕过检查。
