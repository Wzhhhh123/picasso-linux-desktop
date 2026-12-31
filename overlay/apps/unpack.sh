#!/bin/sh
set -eu
umask 077
test "$(id -u)" = 1000 && test "$(id -un)" = picasso
file=/opt/picasso/.cc-install.AppImage
echo "be179215950e1c96131a7162ba186b6fffef2b49d6944915d8ada365e7f59989  $file" |sha256sum -c -
d="$HOME/.local/share/picasso-apps"
mkdir -p "$d"
test ! -L "$d"
test "$(stat -c %u "$d")" = 1000
test ! -e "$d/cc-switch-4.0.66"
work=$(mktemp -d "$d/.unpack-XXXXXXXX")
nice -n 10 bwrap --new-session --die-with-parent --unshare-all --cap-drop ALL --clearenv \
    --setenv PATH /usr/bin:/bin --setenv HOME /tmp --ro-bind /opt/picasso/ubuntu / \
    --dev /dev --proc /proc --tmpfs /tmp --ro-bind "$file" /tmp/package.AppImage \
    --bind "$work" /mnt --chdir /mnt -- /usr/bin/unsquashfs -processors 1 -no-progress \
    -no-xattrs -o 936456 -d cc-switch-4.0.66 /tmp/package.AppImage
app=$work/cc-switch-4.0.66
test -x "$app/AppRun"
test -x "$app/usr/bin/cc-switch"
icon=$app/usr/share/icons/hicolor/128x128/apps/cc-switch.png
test -s "$icon" && test ! -L "$icon" || exit 1
icons="$HOME/.local/share/icons/hicolor/128x128/apps"
mkdir -p "$icons"
test -e "$icons/cc-switch.png" || install -m644 "$icon" "$icons/cc-switch.png"
mv -T "$app" "$d/cc-switch-4.0.66"
rmdir "$work"
