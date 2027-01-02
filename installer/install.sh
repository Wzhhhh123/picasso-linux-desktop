#!/bin/sh
# Only the host's separate, interactive install command calls this entry point.
# Do not run manually or from an installed desktop.
set -eu
umask 077
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
test "$#" = 6
test -f /run/picasso-ram-only
test ! -e /etc/ufs-binding
test ! -e /etc/picasso-root
test -f /run/desktop-ready
test ! -e /run/install-started
test "$(cat /etc/picasso-install)" = "$1"
test "$(cat /proc/sys/kernel/random/boot_id)" = "$2"
expected=$3
uuid=$4
boot_hash=$5
test "$6" = "erase-userdata-$uuid"
echo "$uuid" | grep -Eq '^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$'
exec 9>/run/picasso-assembly.lock
flock -n 9
. /storage.sh
check_layout
test "$part_id" = "$expected"
test "$(sha256sum /dev/sde55 |cut -d' ' -f1)" = "$boot_hash"
check_energy
test "$(cat /sys/kernel/rcu_stall_count)" = 0
test "$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)" -gt 1000000
W=/run/picasso-build
R=$W/root
D=$R/mnt/picasso-target
grep -q "^tmpfs $W tmpfs " /proc/mounts
phase=$(cat "$W/phase")
case "$phase" in
    desktop)
        test ! -e "$R/etc/picasso-ubuntu"
        test -s "$R/setup/transfer.sh"
        test -x "$R/usr/local/sbin/picasso-bootloader"
        target=$D ;;
    ubuntu)
        test "$(stat -c '%u:%g:%a' "$R")" = 0:0:755
        test -s "$R/etc/picasso-ubuntu"
        test -s "$R/setup/noble-transfer.sh"
        test -x "$R/usr/local/lib/picasso-hw/picasso-bootloader"
        test -s "$R/usr/lib/modules/7.3.5-picasso-r3/extra/qcom-wdt.ko"
        test -s "$R/etc/ssh/ssh-picasso.conf"
        target=$D/ubuntu-noble ;;
    *) exit 1 ;;
esac
test -f "$R/setup/fresh-root"
test -x "$R/sbin/mkfs.ext4"
test ! -e "$R/etc/picasso-root"
cmp /etc/picasso-install "$R/etc/picasso-install"
cmp /root/.ssh/authorized_keys "$R/root/.ssh/authorized_keys"
test -s "$R/etc/dropbear/host"
test -s "$R/lib/firmware/qcom/a620_zap.mbn"
test -x "$R/usr/bin/gnome-shell"
test -x "$R/usr/local/sbin/picasso-stability"
test -u "$R/bin/su"
test -u "$R/usr/bin/sudo"
test -z "$(ls -A /mnt)"
test ! -e "$D"
cleanup() {
    cd /
    umount "$D" 2>/dev/null || :
    umount "$R/proc" 2>/dev/null || :
    umount "$R/sys" 2>/dev/null || :
    umount "$R/dev" 2>/dev/null || :
    sync
    lock_data
}
trap cleanup EXIT
trap 'exit 1' HUP INT TERM
mkdir -m755 "$D"
mount -o bind /dev "$R/dev"
mount -t proc -o ro,nodev,noexec,nosuid proc "$R/proc"
mount -o bind /sys "$R/sys"
# No passwords in command-line arguments, host state, progress logs, or boot.
chroot "$R" chpasswd -c SHA512
awk -F: '($1=="root" || $1=="picasso") && $2 ~ /^\$6\$/ {n++} END {exit n!=2}' "$R/etc/shadow"
test "$(chroot "$R" id -u picasso)" = 1000
chroot "$R" visudo -c >/dev/null
if [ "$phase" = ubuntu ];then
    chroot "$R" /usr/sbin/sshd -t -f /etc/ssh/ssh-picasso.conf
    chroot "$R" /bin/bash -n /setup/noble-transfer.sh
    chroot "$R" /usr/bin/sha256sum -c /setup/firmware.sha256
else
    chroot "$R" /usr/sbin/sshd -t
    chroot "$R" /bin/sh -n /setup/transfer.sh
fi
test "$(chroot "$R" blockdev --getsize64 /dev/sda34)" = 114936492032
check_layout
check_energy
test "$(cat /sys/kernel/rcu_stall_count)" = 0
test "$part_id" = "$expected"
# There is exactly one formatting operation. Never accept a caller-supplied path.
touch /run/install-started
allow_data
chroot "$R" /sbin/mkfs.ext4 -F -E nodiscard,lazy_itable_init=1,lazy_journal_init=0 \
    -b 4096 -i 32768 -m 1 -L PICASSO_LINUX -U "$uuid" /dev/sda34
sync
test "$(chroot "$R" blkid -p -s UUID -o value /dev/sda34)" = "$uuid"
test "$(chroot "$R" blkid -p -s TYPE -o value /dev/sda34)" = ext4
mount -t ext4 -o rw,noatime,errors=remount-ro /dev/sda34 "$D"
grep -q "^/dev/sda34 $D ext4 rw," /proc/mounts
if [ "$phase" = ubuntu ];then
    chroot "$R" /bin/bash /setup/noble-transfer.sh
    test -d "$target" && test ! -L "$target" || exit 1
    test "$(stat -c '%u:%g:%a' "$target")" = 0:0:755
    chroot "$target" /usr/bin/true
else
    chroot "$R" /bin/sh /setup/transfer.sh
    chroot "$D" /bin/busybox true
fi
test "$(cat /sys/fs/ext4/sda34/errors_count)" = 0
test "$(cat /sys/kernel/rcu_stall_count)" = 0
sync
# The boot marker is committed last, only after a successful copy.
printf 'picasso-ufs-%s\n' "$uuid" >"$target/etc/picasso-root"
chmod 644 "$target/etc/picasso-root"
sync
umount "$D"
umount "$R/proc"
umount "$R/sys"
umount "$R/dev"
lock_data
trap - EXIT HUP INT TERM
check_layout
test "$(sha256sum /dev/sde55 |cut -d' ' -f1)" = "$boot_hash"
echo "$uuid" >/run/install-complete
echo 'userdata installation complete, boot partition unchanged'
