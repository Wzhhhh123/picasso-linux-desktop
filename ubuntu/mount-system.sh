#!/bin/sh
# boot223 initramfs. Check the phone, ext4 volume, target and owner twice.
# Never format, repair, remount the previous OS as /, or try another device.
set -eu
. /storage.sh
check_layout
read -r expected uuid </etc/ufs-binding
test "$part_id" = "$expected"
blkid /dev/sda34 | grep -F " UUID=\"$uuid\"" | grep -q 'TYPE="ext4"'
target=/mnt/ubuntu-noble
verify_root() {
    test -d "$target" && test ! -L "$target" || return 1
    test "$(stat -c %u "$target")" = 0
    test "$(cat "$target/etc/picasso-root")" = "picasso-ufs-$uuid"
    grep -qx 'picasso Ubuntu 24.04 LTS arm64 | boot223' "$target/etc/picasso-ubuntu"
    grep -qx 'VERSION_CODENAME=noble' "$target/usr/lib/os-release"
    cmp /etc/picasso-install "$target/etc/picasso-install"
    cmp /root/.ssh/authorized_keys "$target/root/.ssh/authorized_keys"
    for d in dev sys proc run etc usr var; do
        test -d "$target/$d" && test ! -L "$target/$d" || return 1
    done
    for f in usr/lib/systemd/systemd usr/bin/gnome-shell usr/sbin/gdm3 usr/sbin/dropbear \
        usr/bin/bash usr/local/sbin/picasso-early etc/dropbear/host etc/ssh/ssh_host_ed25519_key; do
        test -s "$target/$f"
    done
    test "$(readlink "$target/usr/sbin/init")" = ../lib/systemd/systemd
    test "$(readlink "$target/sbin")" = usr/sbin
    test "$(readlink "$target/lib")" = usr/lib
}
restore_clock() {
    shift_by=$(cat "$target/etc/picasso-rtc" 2>/dev/null) || return 0
    echo "$shift_by" | grep -Eq '^[0-9]{1,10}$' || return 0
    for rtc in /sys/class/rtc/rtc*; do
        grep -qs '^rtc-pm8xxx' "$rtc/name" || continue
        now=$(cat "$rtc/since_epoch" 2>/dev/null) || continue
        echo "$now" | grep -Eq '^[0-9]{1,10}$' || continue
        now=$((now + shift_by))
        if [ "$now" -gt 1767225600 ] && [ "$now" -lt 2147483647 ]; then
            /bin/busybox date -u -s "@$now" || :
        fi
    done
}
cleanup() {
    umount /newroot 2>/dev/null || :
    umount /mnt 2>/dev/null || :
    lock_data
}
trap cleanup EXIT
mount -t ext4 -o ro,noload,noatime,nosuid,nodev,noexec /dev/sda34 /mnt
verify_root
umount /mnt
allow_data
mount -t ext4 -o rw,noatime,errors=remount-ro /dev/sda34 /mnt
verify_root
restore_clock
chroot "$target" /usr/bin/true
test -x "$target/usr/lib/systemd/systemd"
mkdir /newroot
mount --bind "$target" /newroot
umount /mnt
mount -n -o move /newroot /mnt
trap - EXIT
