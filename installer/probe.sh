#!/bin/sh
set -eu
test -f /run/picasso-ram-only
test ! -e /etc/ufs-binding
test ! -f /etc/picasso-root
test "$(cat /etc/picasso-install)" = "$1"
. /storage.sh
check_layout
echo "part=$part_id"
echo "installer=$(cat /etc/picasso-install)"
echo "boot_id=$(cat /proc/sys/kernel/random/boot_id)"
echo "memory=$(awk '/^MemTotal:/{print $2}' /proc/meminfo)"
echo "battery=$(cat /sys/class/power_supply/pm7250b-battery/capacity)"
echo "voltage_uv=$(cat /sys/class/power_supply/pm7250b-battery/voltage_now)"
echo "temp=$(cat /sys/class/thermal/thermal_zone0/temp)"
echo "boot_hash=$(sha256sum /dev/sde55 | cut -d' ' -f1)"
echo "boot_part=$(sed -n 's/^PARTUUID=//p' /sys/class/block/sde55/uevent)"
echo 'layout=picasso-128-ufs'
