#!/bin/sh
# A failed check returns to USB rescue. Never auto-format or run fsck.
set -eu
. /storage.sh
check_layout
read -r expected uuid </etc/ufs-binding
test "$part_id" = "$expected"
blkid /dev/sda34 |grep -F "UUID=\"$uuid\""|grep -q 'TYPE="ext4"'
verify_root() {
    test "$(cat /mnt/etc/picasso-root)" = "picasso-ufs-$uuid"
    cmp /etc/picasso-install /mnt/etc/picasso-install
    cmp /root/.ssh/authorized_keys /mnt/root/.ssh/authorized_keys
    for f in bin/busybox lib/ld-musl-aarch64.so.1 usr/local/sbin/picasso-startup \
        usr/sbin/dropbear usr/bin/gnome-shell usr/sbin/gdm; do
        test -x "/mnt/$f"
    done
    test -s /mnt/etc/inittab
    test "$(readlink /mnt/sbin/init)" = /bin/busybox
}
trap 'umount /mnt 2>/dev/null || true; lock_data' EXIT
mount -t ext4 -o ro,noload,noatime,nosuid,nodev,noexec /dev/sda34 /mnt
verify_root
umount /mnt
allow_data
mount -t ext4 -o rw,noatime,errors=remount-ro /dev/sda34 /mnt
verify_root
chroot /mnt /bin/busybox true
trap - EXIT
