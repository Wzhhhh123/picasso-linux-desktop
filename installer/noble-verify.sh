#!/bin/sh
# Verify the real paired Ubuntu root, not the fallback RAM shell.
set -eu
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin LC_ALL=C.UTF-8
test "$#" = 4
test "$(id -u)" = 0
test "$(stat -c '%u:%g:%a' /)" = 0:0:755
test ! -e /run/picasso-ram-only
test ! -e /run/picasso-recovery-request
test "$(uname -r)" = 7.3.5-picasso-r3
grep -qx 'VERSION_CODENAME=noble' /usr/lib/os-release
test "$(cat /etc/picasso-root)" = "picasso-ufs-$1"
test "$(cat /etc/picasso-install)" = "$2"
test "$(blkid -p -s UUID -o value /dev/sda34)" = "$1"
test "$(sed -n 's/^PARTUUID=//p' /sys/class/block/sda34/uevent)" = "$3"
test "$(sed -n 's/^PARTUUID=//p' /sys/class/block/sde55/uevent)" = "$4"
test "$(blockdev --getsize64 /dev/sda34)" = 114936492032
test "$(blockdev --getsize64 /dev/sde55)" = 134217728
test "$(blockdev --getro /dev/sde55)" = 1
test -u /usr/bin/sudo
test -u /usr/bin/su
test "$(id -u picasso)" = 1000
id -nG picasso | grep -qw sudo
visudo -c >/dev/null
/usr/sbin/sshd -t -f /etc/ssh/ssh-picasso.conf
test -z "$(dpkg --audit)"
test -n "$(timeout 6 timedatectl show --property=Timezone --value)"
test "$(systemctl show --property=PrivateDevices --value systemd-timedated.service)" = yes
voltage=$(cat /sys/class/power_supply/pm7250b-battery/voltage_now)
test "$voltage" -gt 3600000 && test "$voltage" -le 4450000 || exit 1
test "$(cat /sys/class/power_supply/pm7250b-battery/health)" = Good
test "$(cat /sys/devices/system/cpu/online)" = 0-7
test -s /etc/dropbear/host
pace=/usr/local/lib/picasso-hw/usb-pace.py
conf=/etc/systemd/system/picasso-usb@.service.d/50-pace.conf
for f in "$pace" "$conf"; do
    test "$(stat -c %u:%g:%a:%h "$f")" = 0:0:644:1
done
echo "509388d3516a6ab03e5fe85652782d40498f36e6c06804e9801750af3bc8cc54  $pace" | sha256sum -c - >/dev/null
echo "5086ccc1f32ce747c6abf2c721b1884765e593a56814c2c986f6ddb0ed65b5fc  $conf" | sha256sum -c - >/dev/null
test "$(systemctl show picasso-usb.socket -p BindToDevice --value)" = usb0
systemctl show picasso-usb@check.service -p DropInPaths --value | tr ' ' '\n' | grep -Fxq "$conf"
systemctl is-active --quiet picasso-serial.service
systemctl is-active --quiet picasso-loopback.service
test "$(ss -ntHl 'sport = :2224' | awk '{print $4}')" = 127.0.0.1:2224
grep -Fq '/usr/bin/python3 -ISB /usr/local/lib/picasso-hw/serial-bridge.py' /usr/local/sbin/picasso-serial
test "$(stat -c %u:%g:%a:%h /usr/local/lib/picasso-hw/serial-bridge.py)" = 0:0:644:1
echo '3f70a8cf72bb2fbafba3c328a275cab60af40b3cc08603db6684d676598e25ec  /usr/local/lib/picasso-hw/serial-bridge.py' |sha256sum -c - >/dev/null
pid=$(systemctl show picasso-loopback.service -p MainPID --value)
test "$pid" -gt 1
tr '\0' ' ' <"/proc/$pid/cmdline" | grep -Fq 'dropbear -F -E -s -j -k -K 8 -p 127.0.0.1:2224'
test -s /etc/ssh/ssh_host_ed25519_key
test -s /root/.ssh/authorized_keys
test -x /usr/local/sbin/picasso-touch-start
test -f /etc/systemd/system/graphical.target.wants/picasso-touch-start.service
test ! -e /run/picasso-touch/needs-on
test "$(stat -c %u:%a /root/.ssh/authorized_keys)" = 0:600
test "$(sha256sum /usr/lib/modules/7.3.5-picasso-r3/extra/qcom-wdt.ko | cut -d' ' -f1)" = 77dbabbc2996a2d7b8bc963d0084a3607c429fb852fbeda505e5213f057a5b80
grep -iql 'NVTCapacitive' /sys/class/input/event*/device/name
c=/usr/local/lib/picasso-checks
timeout 15 "$c/system.py" --all >/dev/null
"$c/memory.py" >/dev/null
session() { timeout 18 runuser -u picasso -- /usr/local/bin/gnome-user "$@"; }
session gdbus call --session --timeout 4 --dest org.gnome.Shell --object-path /org/gnome/Shell \
    --method org.freedesktop.DBus.Peer.Ping >/dev/null
session "$c/desktop.py" --panel >/dev/null
result=$(session env MESA_SHADER_CACHE_DISABLE=true /usr/local/bin/picasso-gpu-check 60)
printf '%s\n' "$result" |grep -q 'freedreno / FD620'
printf '%s\n' "$result" |grep -q '^PASS: 60 GPU frames, 120 verified pixel reads'
timeout 15 "$c/system.py" --all >/dev/null
echo "boot_id=$(cat /proc/sys/kernel/random/boot_id)"
echo "uptime=$(cut -d. -f1 /proc/uptime)"
echo "battery=$(cat /sys/class/power_supply/pm7250b-battery/capacity)"
echo 'status=ufs-gnome-fd620'
