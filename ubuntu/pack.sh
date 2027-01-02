#!/bin/bash
# Pack only an offline, never-booted build. Keys and calibration are installed
# on the phone and must never be distributed in a root archive.
set -euo pipefail
umask 077
test "$(id -u)" = 0
root=$(realpath -e "$1")
out=$(realpath -m "$2")
test "$root" != /
test "$(stat -c '%u:%g:%a' "$root")" = 0:0:755
for directory in etc usr run proc sys dev var home; do
    test -d "$root/$directory" && test ! -L "$root/$directory"
    test "$(stat -c '%u:%g:%a' "$root/$directory")" = 0:0:755
done
test "$(stat -c '%u:%g:%a' "$root/root")" = 0:0:700
test "$(stat -c '%u:%g:%a' "$root/tmp")" = 0:0:1777
test -z "$(find "$root" -xdev \( -uid 1000 -o -gid 1000 \) ! -path "$root/home/picasso" \
    ! -path "$root/home/picasso/*" -print -quit)"
case "$out/" in "$root/"*) echo 'Output must be outside the build root' >&2;exit 2;;esac
test -s "$root/etc/picasso-ubuntu"
test ! -e "$root/etc/picasso-install"
test ! -e "$root/etc/picasso-root"
test ! -e "$root/setup"
test ! -e "$root/usr/sbin/policy-rc.d"
test ! -s "$root/etc/machine-id"
test ! -e "$root/var/lib/systemd/random-seed"
test ! -e "$root/etc/dropbear/host"
test ! -e "$root/etc/ssh/picasso-wifi"
test ! -e "$root/opt/picasso"
test ! -e "$root/usr/lib/chatgpt"
test ! -e "$root/root/.ssh/authorized_keys"
test ! -e "$root/var/lib/NetworkManager/secret_key"
test ! -e "$root/var/lib/picasso/recovery-guard"
test ! -e "$root/var/lib/picasso/last-stall.json"
test ! -e "$root/var/lib/picasso/noble-incoming"
test ! -e "$root/etc/picasso-archive"
test ! -e "$root/etc/picasso-rtc"
test ! -e "$root/etc/apt/auth.conf"
test ! -e "$root/etc/ssh/ssh_host_ed25519_key"
test ! -e "$root/var/lib/NetworkManager/NetworkManager.state"
test -z "$(find "$root/etc/netplan" -mindepth 1 -not -type d -print -quit)"
for dir in var/lib/bluetooth etc/apt/auth.conf.d etc/NetworkManager/system-connections;do
    if test -d "$root/$dir";then test -z "$(find "$root/$dir" -mindepth 1 -print -quit)";fi
done
test -z "$(find "$root/home" ! -type d ! -path "$root/home/picasso/.profile" \
    ! -path "$root/home/picasso/.config/monitors.xml" \
    ! -path "$root/home/picasso/.bashrc" ! -path "$root/home/picasso/.bash_logout" \
    ! -path "$root/home/picasso/.config/user-dirs.dirs" \
    ! -path "$root/home/picasso/.config/user-dirs.locale" -print -quit)"
test -z "$(find "$root/home" -type l -print -quit)"
cmp "$root/home/picasso/.config/monitors.xml" "$(dirname "$0")/etc/monitors.xml"
test -L "$root/etc/resolv.conf"
test "$(readlink "$root/etc/resolv.conf")" = ../run/systemd/resolve/stub-resolv.conf
test -z "$(find "$root/etc/ssh" "$root/etc/NetworkManager/system-connections" "$root/home" \
    -name 'ssh_host_*' -o -name '*.nmconnection' -o -name .codex -o -name .cc-switch)"
test -z "$(find "$root/usr/lib/firmware" -type f \( -name 'a620*' -o -name 'novatek*' -o -name 'crnv*' -o -name 'board.bin' \))"
test -z "$(find "$root/usr/lib/firmware" ! -type d ! -path "$root/usr/lib/firmware/regulatory.db" \
    ! -path "$root/usr/lib/firmware/regulatory.db.p7s" \
    ! -path "$root/usr/lib/firmware/skl_hda_dsp_generic-tplg.bin" -print -quit)"
test -z "$(find "$root/dev" "$root/proc" "$root/sys" "$root/run" -mindepth 1 -not -type d -print -quit)"
awk -F: '$2 !~ /^[!*]+$/ {bad=1} END{exit bad+0}' "$root/etc/shadow"
test -z "$(find "$root/root" -mindepth 1 -maxdepth 1 ! -name '.profile' ! -name '.bashrc' ! -name '.ssh' ! -name '.cache' -print -quit)"
test -z "$(find "$root/root/.ssh" -mindepth 1 -print -quit)"
test ! -e "$out"
test ! -L "$out"
test ! -e "$out.sha256"
test ! -L "$out.sha256"
mkdir -p "$(dirname "$out")"
tmp=$(mktemp "$out.XXXXXXXX")
trap 'rm -f "$tmp"' EXIT
# Only neutral system files, no apt cache, logs or host-generated run state.
tar --create --one-file-system --acls --xattrs --xattrs-include='*' \
    --numeric-owner --sort=name --clamp-mtime --mtime="@$(date +%s)" \
    --exclude='./var/lib/apt/lists/*' --exclude='./var/cache/apt/*' \
    --exclude='./var/log/*' --exclude='./root/.cache' --exclude='./tmp/*' \
    --exclude='./var/tmp/*' --exclude='./var/lib/systemd/timesync/clock' \
    --exclude='./etc/ssh/ssh_host_*' --exclude='./var/lib/dbus/machine-id.*' \
    --exclude='./etc/passwd-' --exclude='./etc/shadow-' --exclude='./etc/group-' \
    --exclude='./etc/gshadow-' --exclude='./etc/subuid-' --exclude='./etc/subgid-' \
    --exclude='./var/cache/debconf/*-old' \
    -C "$root" . | zstd -T3 -5 -q -o "$tmp" -f
zstd -qt "$tmp"
mv -T "$tmp" "$out"
trap - EXIT
(cd "$(dirname "$out")"; sha256sum "$(basename "$out")") >"$out.sha256"
cat "$out.sha256"
