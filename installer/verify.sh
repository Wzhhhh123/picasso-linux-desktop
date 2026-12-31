#!/bin/sh
# Read-only verification after fastboot boot, or after the final reboot.
set -eu
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
test -f /etc/picasso-root
test "$(cat /etc/picasso-root)" = "picasso-ufs-$1"
test "$(cat /etc/picasso-install)" = "$2"
test "$(blkid -p -s UUID -o value /dev/sda34)" = "$1"
test "$(sed -n 's/^PARTUUID=//p' /sys/class/block/sda34/uevent)" = "$3"
test "$(sed -n 's/^PARTUUID=//p' /sys/class/block/sde55/uevent)" = "$4"
test "$(cat /sys/kernel/rcu_stall_count)" = 0
test "$(cat /sys/fs/ext4/sda34/errors_count)" = 0
# A driver hang may recover without incrementing rcu_stall_count. Stop the
# verification chain on an observed lockup rather than suggesting a flash.
ring=$(dmesg)
if printf '%s\n' "$ring" |grep -Eiq 'hangcheck detected gpu lockup|gpu fault|gmu fault|soft lockup|hard lockup|watchdog: bug|blocked for more than'; then
    echo 'Kernel lockup or graphics fault recorded. Save your work and check docs/recovery.md.' >&2
    exit 1
fi
unset ring
grep -q '^/dev/sda34 / ext4 rw,' /proc/mounts
for b in /sys/class/block/sd*[0-9];do
    [ "$b" = /sys/class/block/sda34 ] || test "$(cat "$b/ro")" = 1
done
test -S /run/user/1000/wayland-0
test -e /run/picasso-gpu
grep -q '^PASS:' /run/render.log
grep -q FD620 /run/render.log
grep -l -i 'NVTCapacitive' /sys/class/input/event*/device/name >/dev/null
test -e /sys/class/net/wlan0
test -e /sys/class/bluetooth/hci0
test -d /sys/module/hidp
test -c /dev/uhid
test -s /run/host.pub
test -s /run/dropbear-usb.pid
test -x /usr/local/bin/gnome-user
test -u /bin/su
visudo -c >/dev/null
/usr/sbin/sshd -t
timeout 5 su picasso -c '/usr/local/bin/gnome-user gdbus call --session --dest org.gnome.Shell --object-path /org/gnome/Shell --method org.freedesktop.DBus.Peer.Ping' >/dev/null
echo "boot_id=$(cat /proc/sys/kernel/random/boot_id)"
echo "uptime=$(cut -d. -f1 /proc/uptime)"
echo "battery=$(cat /sys/class/power_supply/pm7250b-battery/capacity)"
echo 'status=ufs-gnome-fd620'
