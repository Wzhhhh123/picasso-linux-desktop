#!/bin/bash
# Optional Ubuntu still camera. Install only. No sensor access or file capture.
set -euo pipefail
export LC_ALL=C.UTF-8 PATH=/usr/sbin:/usr/bin:/sbin:/bin
umask 022
test "$(id -u)" = 0
test "$(uname -r)" = 7.3.5-picasso-r3
test "$(cat /sys/devices/soc0/soc_id)" = 400
test "$(tr -d '\000' </sys/firmware/devicetree/base/model)" = 'Xiaomi Redmi K30 5G'
grep -qx VERSION_CODENAME=noble /usr/lib/os-release
grep -q ' /ubuntu-noble / rw,' /proc/self/mountinfo
test -s /etc/picasso-ubuntu && test -s /etc/picasso-root
test ! -e /run/picasso-ram-only
test ! -e /run/picasso-recovery-request
test "$(id -u picasso)" = 1000
test "$(cat /sys/kernel/rcu_stall_count)" = 0
test "$(cat /sys/fs/ext4/sda34/errors_count)" = 0
test -c /dev/media0
test "$(df -Pk /usr/local |awk 'NR==2{print $4}')" -gt 100000
[[ "$PWD" =~ ^/run/picasso-camera-[a-f0-9]{16}$ ]]
test "$(realpath -e .)" = "$PWD"
test "$(stat -c %u:%g:%a .)" = 0:0:700
for f in picasso-camera.py io.github.picasso.Camera.desktop /usr/local/lib/picasso-checks/camera.py; do
    test -f "$f" && test ! -L "$f" && test "$(stat -c %u "$f")" = 0
done
sha256sum -c - <<'SHA'
11417957ae6793d7c8972014643c56daf542d6cfcc23ec936b27aae7e30035f2  /usr/local/lib/picasso-checks/camera.py
aaf3c658a71874f03f176cda8b6721d0c75cb50646aca054815a6dd9b9e764d9  picasso-camera.py
079fce1ef74b420abd909e1f53e5bed992214ace2a76ece837bd8e760bd8d5f5  io.github.picasso.Camera.desktop
SHA
desktop-file-validate io.github.picasso.Camera.desktop
runuser -u picasso -- env -i PATH=/usr/bin:/bin HOME=/nonexistent OPENBLAS_NUM_THREADS=1 python3 -IB -c '
import gi, PIL.Image, numpy
gi.require_version("Gtk","4.0")
gi.require_version("Adw","1")
from gi.repository import Gtk, Adw
assert hasattr(Adw, "ToolbarView") and hasattr(Gtk, "ContentFit")'
for tool in /usr/bin/media-ctl /usr/bin/v4l2-ctl; do test -x "$tool"; done
exe=/usr/local/bin/picasso-camera
desk=/usr/local/share/applications/io.github.picasso.Camera.desktop
safe_target() {
    test ! -L "$2" || exit 1
    if test -e "$2"; then
        test -f "$2"
        test "$(stat -c %u:%g:%a:%h "$2")" = "0:0:$3:1"
        cmp "$1" "$2"
    fi
}
safe_target picasso-camera.py "$exe" 755
safe_target io.github.picasso.Camera.desktop "$desk" 644
install_local() {
    if test ! -e "$2"; then
        local tmp
        tmp=$(mktemp "$2.XXXXXXXX")
        install -o root -g root -m "$3" "$1" "$tmp"
        ln -T "$tmp" "$2"
        unlink "$tmp"
    fi
    safe_target "$1" "$2" "$3"
}
install_local picasso-camera.py "$exe" 755
install_local io.github.picasso.Camera.desktop "$desk" 644
update-desktop-database /usr/local/share/applications
runuser -u picasso -- test -x "$exe"
sync -f "$exe"
echo 'Installed Picasso Camera. No camera has been opened.'
