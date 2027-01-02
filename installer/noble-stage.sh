#!/bin/sh
# Prepare Ubuntu on a new tmpfs. Storage is read-only throughout this step.
set -eu
set -o pipefail
umask 022
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
test "$#" = 4
test -f /run/picasso-ram-only
test ! -e /etc/ufs-binding
test ! -f /etc/picasso-root
test "$(cat /etc/picasso-install)" = "$1"
test "$(cat /proc/sys/kernel/random/boot_id)" = "$2"
test ! -e /run/install-started
test ! -e /run/desktop-ready
test ! -e /run/built
exec 9>/run/picasso-assembly.lock
flock -n 9
. /storage.sh
check_layout
check_energy
test "$(cat /sys/kernel/rcu_stall_count)" = 0
test "$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)" -ge 6600000
W=/run/picasso-build
R=$W/root
case "$3" in
    new)
        test "$4" = ubuntu
        test "$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)" -gt 5450000
        test ! -e "$W"
        sh /run/tune.sh boot
        mkdir -m700 "$W"
        mount -t tmpfs -o size=5056m,mode=700 tmpfs "$W"
        grep -q "^tmpfs $W tmpfs " /proc/mounts
        printf 'ubuntu\n' >"$W/phase"
        mkdir -m755 "$W/tools" "$R"
        exit 0
        ;;
    assemble)
        now=$4
        test "$now" -ge 1767225600 && test "$now" -lt 2147483647 || exit 1
        ;;
    *) exit 2 ;;
esac
grep -q "^tmpfs $W tmpfs " /proc/mounts
test "$(cat "$W/phase")" = ubuntu
date -u -s "@$now" >/dev/null
# Pair the host timestamp with the PMIC counter before unpacking the desktop.
# Extracting several GiB can take minutes. Never set the phone's RTC.
offset=
for rtc in /sys/class/rtc/rtc*; do
    if grep -qs '^rtc-pm8xxx' "$rtc/name"; then
        ticks=$(cat "$rtc/since_epoch")
        echo "$ticks" | grep -Eq '^[0-9]{1,10}$'
        offset=$((now-ticks))
        break
    fi
done
test -n "$offset"
cd "$W"
test -z "$(ls -A root)"
test -z "$(ls -A tools)"
test -s root.tar.zst
test -s bootstrap.tar.gz
test -s source.tar
# Each archive was SHA-256 checked both before transfer and before rename.
tar -xzf bootstrap.tar.gz -C tools
mkdir tools/root
cleanup() {
    umount "$W/tools/root" 2>/dev/null || :
    umount "$R/sys" 2>/dev/null || :
    umount "$R/dev" 2>/dev/null || :
    umount "$R/proc" 2>/dev/null || :
}
trap cleanup EXIT
trap 'exit 1' INT TERM HUP
mount -o bind "$R" "$W/tools/root"
# BusyBox tar cannot restore all capabilities and ACLs. Feed GNU tar a
# stream, keep the decoder and its libraries outside of the target tree.
chroot "$W/tools" /usr/bin/zstd -dqc <root.tar.zst |
    chroot "$W/tools" /usr/bin/tar -xf - -C /root --numeric-owner --same-permissions \
        --same-owner --acls --xattrs --xattrs-include='*' --warning=no-timestamp
umount "$W/tools/root"
# The archive root itself must never inherit a builder's UID, GID or umask.
for d in "$R" "$R/etc" "$R/dev" "$R/sys" "$R/run" "$R/proc" "$R/usr" "$R/var" "$R/home"; do
    test -d "$d" && test ! -L "$d" || exit 1
    test "$(stat -c '%u:%g:%a' "$d")" = 0:0:755
done
test "$(stat -c '%u:%g:%a' "$R/root")" = 0:0:700
test "$(stat -c '%u:%g:%a' "$R/root/.ssh")" = 0:0:700
test "$(stat -c '%u:%g:%a' "$R/tmp")" = 0:0:1777
test -s "$R/etc/picasso-ubuntu"
grep -qx VERSION_CODENAME=noble "$R/usr/lib/os-release"
test ! -e "$R/etc/picasso-install"
test ! -e "$R/etc/picasso-root"
test ! -e "$R/etc/dropbear/host"
test ! -e "$R/etc/ssh/ssh_host_ed25519_key"
test ! -e "$R/root/.ssh/authorized_keys"
test ! -e "$R/usr/sbin/policy-rc.d"
test ! -s "$R/etc/machine-id"
test ! -e "$R/setup"
test ! -e "$R/etc/ssh/picasso-wifi"
test -x "$R/usr/lib/systemd/systemd"
test -x "$R/usr/local/lib/picasso-checks/system.py"
test -f "$R/usr/lib/modules/7.3.5-picasso-r3/extra/qcom-wdt.ko"
test "$(readlink "$R/sbin")" = usr/sbin
test "$(readlink "$R/usr/sbin/init")" = ../lib/systemd/systemd
test -u "$R/usr/bin/sudo"
test -u "$R/usr/bin/su"
test "$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)" -gt 1350000
tar -xf source.tar -C "$R"
touch "$R/setup/fresh-root"
mount -t proc -o ro,nodev,noexec,nosuid proc "$R/proc"
mount -o bind /dev "$R/dev"
mount -o bind /sys "$R/sys"
printf '%s\n' "$offset" >"$R/etc/picasso-rtc"
test -s "$R/etc/picasso-rtc"
cp /root/.ssh/authorized_keys "$R/root/.ssh/authorized_keys"
cp /etc/picasso-install "$R/etc/picasso-install"
chmod 600 "$R/etc/picasso-install" "$R/root/.ssh/authorized_keys"
if ! chroot "$R" /bin/bash /setup/noble-identity.sh >/run/noble-identity.log 2>&1; then
    echo "Ubuntu identity and offline validation failed. Inspect /run/noble-identity.log" >&2
    exit 1
fi
if ! chroot "$R" /bin/sh /setup/vendor.sh >/run/vendor.log 2>&1; then
    echo "Failed stock firmware check. Inspect /run/vendor.log" >&2
    exit 1
fi
umount "$R/sys"
umount "$R/dev"
umount "$R/proc"
trap - EXIT HUP INT TERM
check_layout
check_energy
test "$(cat /sys/kernel/rcu_stall_count)" = 0
test -s "$R/setup/host.pub"
test -s "$R/usr/lib/firmware/qcom/a620_zap.mbn"
test -s "$R/usr/lib/firmware/ath10k/WCN3990/hw1.0/firmware-5.bin"
cat "$R/setup/host.pub"
touch /run/desktop-ready
