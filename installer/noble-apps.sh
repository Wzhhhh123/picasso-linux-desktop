#!/bin/bash
# Optional offline installation. Never execute the AppImage runtime as root.
set -euo pipefail
export LC_ALL=C.UTF-8 DEBIAN_FRONTEND=noninteractive DPKG_DEB_THREADS_MAX=1
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
umask 022
[[ "$PWD" =~ ^/var/lib/picasso/app-[a-f0-9]{16}$ ]]
test "$(realpath -e .)" = "$PWD"
test "$(stat -c %a:%u .)" = 700:0
test "$(id -u)" = 0
test "$(id -u picasso)" = 1000
test "$(uname -r)" = 7.3.5-picasso-r3
test -s /etc/picasso-ubuntu
test -s /etc/picasso-root
test ! -e /run/picasso-ram-only
test -z "$(ls /sys/class/net | grep -vx lo || :)"
test ! -e status
exec 9>/run/picasso-apps.lock
flock -n 9
tmp=
finish() {
    rc=$?
    trap - EXIT
    if [[ "$tmp" =~ ^/run/picasso-app-[a-zA-Z0-9]{8}$ ]] && [[ ! -L "$tmp" && -d "$tmp" ]]; then
        rm -rf --one-file-system -- "$tmp" || rc=1
    fi
    if [[ $rc -eq 0 ]]; then echo ok >status.next; else echo failed >status.next; fi
    mv status.next status
    exit "$rc"
}
trap finish EXIT
test -z "$(dpkg --audit)"
test "$(cat /sys/kernel/rcu_stall_count)" = 0
test "$(cat /sys/fs/ext4/sda34/errors_count)" = 0
test "$(cat /sys/class/thermal/thermal_zone0/temp)" -lt 51000
test "$(df -Pk . | awk 'NR==2{print $4}')" -gt 4000000
test "$(awk '/MemAvailable:/{print $2}' /proc/meminfo)" -gt 1900000
test ! -e /usr/local/libexec/picasso/cc-switch
test ! -e /usr/local/bin/codex-desktop
test ! -e /usr/lib/chatgpt
sha256sum -c - <<'SUMS'
d4ff99652f15abe1568dbf296e83f65ed5098fdb70950005725a44de2df73965  codex.deb
be179215950e1c96131a7162ba186b6fffef2b49d6944915d8ada365e7f59989  cc.AppImage
SUMS
test "$(dpkg-deb -f codex.deb Package)" = chatgpt
test "$(dpkg-deb -f codex.deb Version)" = 26.1218.102019
test "$(dpkg-deb -f codex.deb Architecture)" = arm64
# APT can reject a local package in the --no-download simulation when
# old lists exist. The unit has only loopback and only dpkg writes files.
apt-get --simulate --no-remove --no-install-recommends install ./codex.deb >plan
test "$(grep -c '^Inst ' plan)" = 1
grep -q '^Inst chatgpt ' plan
test "$(grep -c '^Conf ' plan)" = 1
grep -q '^Conf chatgpt ' plan
tmp=$(mktemp -d /run/picasso-app-XXXXXXXX)
chmod 711 "$tmp"
install -d -m700 -o picasso -g picasso "$tmp/out"
install -m444 cc.AppImage "$tmp/package"
# Only the two verified files are needed. Ignore embedded executables and libraries.
runuser -u picasso -- env -i PATH=/usr/bin:/bin LC_ALL=C.UTF-8 HOME=/tmp \
    nice -n 12 bwrap --new-session --die-with-parent --unshare-all --cap-drop ALL \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib \
    --dev /dev --proc /proc --tmpfs /tmp --ro-bind "$tmp/package" /package \
    --bind "$tmp/out" /mnt --chdir /mnt -- /usr/bin/unsquashfs -processors 1 \
    -no-progress -no-xattrs -o 936456 -d cc-switch-4.0.66 /package \
    usr/bin/cc-switch usr/share/icons/hicolor/128x128/apps/cc-switch.png
picasso-activate-app cc-switch "$tmp/out/cc-switch-4.0.66"
deps=$(runuser -u picasso -- ldd /usr/local/libexec/picasso/cc-switch)
test -n "$deps" && ! grep -q 'not found' <<<"$deps" || exit 1
nice -n 12 dpkg -i codex.deb
picasso-activate-app codex
test -z "$(dpkg --audit)"
apt-get check
runuser -u picasso -- codex --version
runuser -u picasso -- node --version
for a in cc-switch chatgpt;do
    test -s /usr/local/share/applications/"$a".desktop
    desktop-file-validate /usr/local/share/applications/"$a".desktop
done
rm -f codex.deb cc.AppImage
echo "Codex and CC Switch ARM64 installed. Open from GNOME to sign in."
