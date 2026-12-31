#!/bin/sh
# Read-only prerequisite checks. No radio startup, raw writes or calibration export.
set -eu
umask 077
test "$(id -u)" = 0
test "$(cat /sys/devices/soc0/machine)" = SM7250
test "$(cat /sys/devices/soc0/soc_id)" = 400
test "$(cat /sys/class/block/sda34/ro)" = 1
test "$(cat /sys/class/block/sde55/ro)" = 1
for pair in sda23:persist:67108864 sde33:bluetooth:1048576 sde47:dsp:67108864 sde48:modem:335544320 \
            sdf2:modemst1:8388608 sdf3:modemst2:8388608 sdf4:fsg:8388608 sdf5:fsc:1048576;do
    name=${pair%%:*}
    rest=${pair#*:}
    grep -qx "PARTNAME=${rest%:*}" "/sys/class/block/$name/uevent"
    test "$(blockdev --getro "/dev/$name")" = 1
    test "$(blockdev --getsize64 "/dev/$name")" = "${rest#*:}"
done
d=$(mktemp -d /run/picasso-fw-check.XXXXXXXX)
cleanup() {
    for n in bt modem dsp persist odm;do
        if grep -q " $d/$n " /proc/mounts;then umount "$d/$n" || :;fi
        rmdir "$d/$n" 2>/dev/null || :
    done
    rmdir "$d" 2>/dev/null || :
}
trap cleanup EXIT
for n in bt modem dsp persist odm;do mkdir "$d/$n";done
opts=ro,nosuid,nodev,noexec
mount -t vfat -o "$opts,umask=077" /dev/sde33 "$d/bt"
mount -t vfat -o "$opts,umask=077" /dev/sde48 "$d/modem"
mount -t ext4 -o "$opts,noload" /dev/sde47 "$d/dsp"
mount -t ext4 -o "$opts,noload" /dev/sda23 "$d/persist"
for file in bt/image/crbtfw32.tlv bt/image/crnv32.bin modem/image/modem.mdt modem/image/wlanmdsp.mbn \
        persist/sensors/registry/registry/bmi26x_0_platform.orient \
        persist/sensors/registry/registry/bmi26x_0_platform.accel.fac_cal.bias; do
    test -s "$d/$file" && test ! -L "$d/$file" || { echo "Missing stock prerequisite $file" >&2; exit 1; }
done
test -s "$d/modem/image/bdf_g7a.bin" || test -s "$d/modem/image/bdwlan.bin"
test -s "$d/modem/image/adsp.mdt" || test -s "$d/dsp/image/adsp.mdt"
test -d "$d/dsp/adsp"
layout=$(/usr/local/sbin/picasso-lp)
set -- $layout
test "$#" = 4
loop=$(losetup -r --find --show --offset "$(($3*512))" --sizelimit "$(($4*512))" /dev/sda33)
if test "$(blockdev --getro "$loop")" != 1 || test "$(blkid -s LABEL -o value "$loop")" != odm ||
   ! mount -t ext4 -o "$opts,noload" "$loop" "$d/odm"; then
    losetup -d "$loop"
    exit 1
fi
losetup -d "$loop"
for n in bt modem dsp persist odm;do
    umount "$d/$n"
    rmdir "$d/$n"
done
rmdir "$d"
trap - EXIT
echo 'Stock partitions, Bluetooth, sensor calibration and modem firmware checks passed'
