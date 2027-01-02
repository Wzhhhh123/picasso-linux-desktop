#!/bin/bash
# Run only after the shared, interactive installer mounts empty ext4.
set -euo pipefail
umask 022
disk=/mnt/picasso-target
test -f /setup/fresh-root
test "$(stat -c '%u:%g:%a' /)" = 0:0:755
test ! -e /etc/picasso-root
test -s /etc/picasso-install
test -s /etc/picasso-ubuntu
test -s /etc/machine-id
test "$(cat /sys/fs/ext4/sda34/errors_count)" = 0
grep -q "^/dev/sda34 $disk ext4 rw," /proc/mounts
test -d "$disk/lost+found"
test -z "$(ls -A "$disk" | grep -vx 'lost+found' || :)"
mkdir -m755 "$disk/ubuntu-noble"
D=$disk/ubuntu-noble
cd /
tar --numeric-owner --acls --xattrs --xattrs-include='*' --one-file-system \
    --exclude='./setup' --exclude='./mnt/picasso-target' --exclude='./run/*' \
    --exclude='./dev/*' --exclude='./sys/*' --exclude='./proc/*' --exclude='./tmp/*' \
    -cf - . | tar --numeric-owner --same-owner --same-permissions --acls --xattrs \
        --xattrs-include='*' -xf - -C "$D"
test ! -e "$D/setup"
test "$(stat -c '%u:%g:%a' "$D")" = 0:0:755
test "$(stat -c '%u:%g:%a' "$D/root")" = 0:0:700
test "$(stat -c '%u:%g:%a' "$D/tmp")" = 0:0:1777
test ! -e "$D/etc/picasso-root"
test ! -e "$D/mnt/picasso-target"
test ! -e "$D/etc/ssh/picasso-wifi"
test -u "$D/usr/bin/su"
test -u "$D/usr/bin/sudo"
test "$(readlink "$D/usr/sbin/init")" = ../lib/systemd/systemd
test "$(readlink "$D/etc/mtab")" = ../proc/self/mounts
test "$(stat -c '%a:%u' "$D/root/.ssh/authorized_keys")" = 600:0
test "$(stat -c '%a:%u' "$D/etc/dropbear/host")" = 600:0
for f in etc/machine-id etc/picasso-install etc/picasso-ubuntu etc/picasso-rtc etc/shadow \
         etc/dropbear/host etc/ssh/ssh_host_ed25519_key root/.ssh/authorized_keys \
         usr/lib/systemd/systemd usr/bin/gnome-shell usr/sbin/dropbear usr/sbin/sshd \
         usr/local/sbin/picasso-serial etc/systemd/system/picasso-loopback.service \
         usr/local/lib/picasso-hw/serial-bridge.py \
         usr/local/lib/picasso-hw/usb-pace.py etc/systemd/system/picasso-usb@.service.d/50-pace.conf \
         etc/systemd/system/picasso-usb@.service etc/systemd/system/picasso-usb.socket \
         usr/local/sbin/picasso-early usr/local/sbin/picasso-health usr/local/sbin/picasso-watchdog \
         usr/local/sbin/picasso-touch-start etc/systemd/system/picasso-touch-start.service \
         etc/systemd/system/graphical.target.wants/picasso-touch-start.service \
         usr/local/lib/picasso-hw/picasso-bootloader usr/lib/modules/7.3.5-picasso-r3/extra/qcom-wdt.ko \
         usr/lib/firmware/qcom/a620_zap.mbn usr/lib/firmware/qcom/a650_sqe.fw; do
    cmp "/$f" "$D/$f"
done
(cd "$D"; sha256sum -c /setup/firmware.sha256)
echo 'Copied Ubuntu and compared critical files'
