#!/bin/sh
# Sourced from the installer ramdisk only. No repair, formatting or mount here.
# Every mutation requires a direct, checked call from a guarded entry point.
protect_all() {
    for disk in /dev/sd?; do
        [ -b "$disk" ] || continue
        blockdev --setro "$disk" || return 1
    done
}
check_layout() {
    test "$(tr -d '\000' </sys/firmware/devicetree/base/model)" = 'Xiaomi Redmi K30 5G'
    tr '\000' '\n' </sys/firmware/devicetree/base/compatible | grep -qx 'xiaomi,picasso'
    test "$(cat /sys/devices/soc0/machine)" = SM7250
    test "$(cat /sys/devices/soc0/soc_id)" = 400
    test "$(uname -m)" = aarch64
    test "$(uname -r)" = 7.3.5-00001-gfdb38e3cdc12-dirty
    for i in a b c d e f; do
        test "$(cat "/sys/block/sd$i/ro")" = 1
    done
    for pair in sda23:persist sda29:recovery sda33:super sda34:userdata sde33:bluetooth \
                sde47:dsp sde48:modem sde55:boot sdf2:modemst1 sdf3:modemst2 sdf4:fsg sdf5:fsc; do
        b=${pair%:*}
        test -b "/dev/$b"
        grep -qx "PARTNAME=${pair#*:}" "/sys/class/block/$b/uevent"
        test "$(cat "/sys/class/block/$b/ro")" = 1
    done
    test "$(cat /sys/block/sda/queue/logical_block_size)" = 4096
    test "$(cat /sys/block/sda/size)" = 247554048
    test "$(ls -d /sys/block/sda/sda[0-9]* | wc -l)" -eq 34
    test "$(cat /sys/class/block/sda33/size)" = 17825792
    test "$(cat /sys/class/block/sda34/start)" = 23068672
    test "$(cat /sys/class/block/sda34/size)" = 224485336
    test "$(blockdev --getsize64 /dev/sda34)" = 114936492032
    test "$(cat /sys/class/block/sde55/start)" = 1303856
    test "$(blockdev --getsize64 /dev/sde55)" = 134217728
    test "$(grep -hxc 'PARTNAME=userdata' /sys/class/block/sda34/uevent)" -eq 1
    test "$(grep -h '^PARTNAME=userdata$' /sys/class/block/*/uevent | wc -l)" -eq 1
    test "$(grep -h '^PARTNAME=boot$' /sys/class/block/*/uevent | wc -l)" -eq 1
    for b in sda sda34 sde55; do
        test -z "$(ls -A "/sys/class/block/$b/holders")"
    done
    devno=$(cat /sys/class/block/sda34/dev)
    awk -v d="$devno" '$3==d {exit 1}' /proc/self/mountinfo
    if grep -q '^/dev/sd' /proc/mounts || grep -q '^/dev/sd' /proc/swaps; then
        echo 'An unexpected disk is in use' >&2
        exit 1
    fi
    part_id=$(sed -n 's/^PARTUUID=//p' /sys/class/block/sda34/uevent)
    echo "$part_id" | grep -Eq '^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$'
}
check_energy() {
    battery=/sys/class/power_supply/pm7250b-battery
    # PM7250B reports a fixed Good. Also check measured voltage before writes.
    test "$(cat "$battery/health")" = Good
    capacity=$(cat "$battery/capacity")
    voltage=$(cat "$battery/voltage_now")
    test "$capacity" -ge 50 && test "$capacity" -le 100 || exit 1
    test "$voltage" -gt 3600000 && test "$voltage" -le 4450000 || exit 1
    test "$(cat /sys/class/thermal/thermal_zone0/type)" = aoss0-thermal
    temp=$(cat /sys/class/thermal/thermal_zone0/temp)
    test "$temp" -gt 0 && test "$temp" -lt 55000 || exit 1
}
lock_data() {
    blockdev --setro /dev/sda34
    blockdev --setro /dev/sda
}
allow_data() {
    # The whole-disk flag has to be lifted. Keep *every* sibling protected.
    for i in $(seq 1 33); do blockdev --setro "/dev/sda$i"; done
    blockdev --setrw /dev/sda
    for i in $(seq 1 33); do blockdev --setro "/dev/sda$i"; done
    blockdev --setrw /dev/sda34
    test "$(blockdev --getro /dev/sda34)" = 0
    for i in $(seq 1 33); do test "$(cat "/sys/class/block/sda$i/ro")" = 1; done
}
