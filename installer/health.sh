#!/bin/sh
# One read-only sample. Never emit raw journal messages, addresses, input
# reports, process names, identifiers or contents of the user's desktop.
set -eu
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
test "$(id -u)" = 0
test -s /etc/picasso-root
if [ "$#" -ne 0 ]; then
    test "$#" = 1
    test "$1" = ubuntu
    test "$(uname -r)" = 7.3.5-picasso-r3
    timeout 14 /usr/local/lib/picasso-checks/system.py >/dev/null
fi
tr '\000' '\n' </sys/firmware/devicetree/base/compatible |grep -qx 'xiaomi,picasso'
grep -q '^/dev/sda34 / ext4 rw,' /proc/mounts
test "$(cat /sys/class/thermal/thermal_zone0/type)" = aoss0-thermal
echo "boot_id=$(cat /proc/sys/kernel/random/boot_id)"
echo "uptime=$(cut -d. -f1 /proc/uptime)"
echo "mem_mib=$(awk '/^MemAvailable:/{print int($2/1024)}' /proc/meminfo)"
echo "battery=$(cat /sys/class/power_supply/pm7250b-battery/capacity)"
echo "soc_mc=$(cat /sys/class/thermal/thermal_zone0/temp)"
echo "rcu=$(cat /sys/kernel/rcu_stall_count)"
echo "ext=$(cat /sys/fs/ext4/sda34/errors_count)"
# Ring buffer counts can fall as messages age out. One incident may produce
# several warnings. Check dmesg succeeded before accepting a zero count.
log=$(dmesg)
printf '%s\n' "$log" |awk '
    {line=tolower($0)}
    line ~ /hangcheck detected gpu lockup|gpu fault|gmu fault/ {gpu++}
    line ~ /soft lockup|hard lockup|watchdog: bug|blocked for more than/ {stuck++}
    line ~ /wlan0: deauthenticated/ {wifi++}
    line ~ /ath10k.*failed to install key.*-110/ {timeouts++}
    END {print "gpu=" gpu+0; print "stuck=" stuck+0; print "deauth=" wifi+0; print "wlan_timeout=" timeouts+0}'
unset log
bluetooth=0
for f in /sys/class/input/event*/device/id/bustype; do
    [ -r "$f" ] || continue
    if grep -qx 0005 "$f"; then bluetooth=$((bluetooth+1)); fi
done
echo "bt_inputs=$bluetooth"
gnome=0
if timeout 5 su picasso -c '/usr/local/bin/gnome-user gdbus call --session --timeout 2 --dest org.gnome.Shell --object-path /org/gnome/Shell --method org.freedesktop.DBus.Peer.Ping' >/dev/null 2>&1; then
    gnome=1
fi
echo "gnome=$gnome"
