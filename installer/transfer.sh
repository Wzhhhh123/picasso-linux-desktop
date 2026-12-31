#!/bin/sh
# Inside the clean, staged runtime. The caller mounts an empty ext4 target.
set -eu
set -o pipefail
umask 022
D=/mnt/picasso-target
test -f /setup/fresh-root
test ! -e /etc/picasso-root
test -d "$D/lost+found"
test -z "$(ls -A "$D" | grep -vx 'lost+found' || :)"
test "$(readlink /sbin/init)" = /bin/busybox
test -s /etc/picasso-install
test -u /bin/su
test -u /usr/bin/sudo
test "$(readlink /etc/mtab)" = ../proc/mounts
cd /
# Do not copy the assembler or any virtual filesystems. Preserve ACLs, device
# ownership, file capabilities, setuid helpers, hardlinks and package data.
tar --numeric-owner --acls --xattrs --xattrs-include='*' --one-file-system \
    --exclude='./setup' --exclude='./mnt/picasso-target' --exclude='./etc/mtab' --exclude='./run/*' \
    --exclude='./dev/*' --exclude='./sys/*' --exclude='./proc/*' --exclude='./tmp/*' \
    -cf - . | tar --numeric-owner --same-owner --same-permissions --acls --xattrs \
    --xattrs-include='*' -xf - -C "$D"
ln -s ../proc/mounts "$D/etc/mtab"
test ! -e "$D/setup"
test ! -e "$D/repo"
test ! -e "$D/etc/picasso-root"
test -u "$D/bin/su"
test -u "$D/usr/bin/sudo"
test "$(readlink "$D/sbin/init")" = /bin/busybox
for f in etc/machine-id etc/picasso-install etc/inittab etc/dropbear/host etc/ssh/ssh_host_ed25519_key \
    root/.ssh/authorized_keys usr/bin/gnome-shell usr/sbin/dropbear usr/local/sbin/picasso-startup \
    usr/local/sbin/picasso-iio-proxy lib/firmware/qcom/a620_zap.mbn lib/firmware/qcom/a650_sqe.fw; do
    cmp "/$f" "$D/$f"
done
echo 'Copied and compared critical files'
