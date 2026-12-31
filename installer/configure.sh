#!/bin/sh
# Inside a freshly assembled Alpine runtime. Public installer has no default
# passwords, shared machine ID, Wi-Fi credentials or reused host keys.
set -eu
umask 022
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
test "$(id -u)" = 0
test -f /setup/fresh-root
test ! -e /etc/picasso-root
test -x /usr/bin/gnome-shell
account=picasso
picasso_home=/home/$account
test ! -e "$picasso_home"
test -s /setup/authorized_keys
test -s /setup/rtc-offset
release=7.3.5-00001-gfdb38e3cdc12-dirty
S=/setup/overlay
C=$S/config
B=/setup/built
cd /
mkdir -p /root/.ssh /etc/dropbear /etc/elogind/logind.conf.d /etc/gdm /etc/profile.d /etc/udev/rules.d \
    /etc/dconf/db/picasso.d /etc/dconf/profile /etc/NetworkManager/conf.d /etc/NetworkManager/system-connections \
    /etc/NetworkManager/dispatcher.d /etc/bluetooth /etc/ssh/sshd_config.d /etc/sudoers.d /etc/X11 \
    /usr/local/bin /usr/local/sbin /usr/share/gnome-shell/extensions /usr/local/share/applications \
    /usr/share/backgrounds/picasso /usr/share/dbus-1/services /etc/xdg/autostart /var/lib/AccountsService/users \
    /var/lib/gdm /var/lib/picasso /run/sshd /run/picasso-sshd /etc/polkit-1/rules.d /lib/modules/"$release"/extra
chmod 700 /root /root/.ssh /etc/dropbear /etc/NetworkManager/system-connections /var/lib/picasso /run/picasso-sshd
install -m600 /setup/authorized_keys /root/.ssh/authorized_keys
install -m600 /setup/installer-id /etc/picasso-install
install -m644 /setup/rtc-offset /etc/picasso-rtc
test ! -e /etc/dropbear/host
dropbearkey -t ed25519 -f /etc/dropbear/host >/dev/null
chmod 600 /etc/dropbear/host
dropbearkey -y -f /etc/dropbear/host | grep '^ssh-ed25519 ' >/setup/host.pub
ssh-keygen -q -t ed25519 -C picasso -N '' -f /etc/ssh/ssh_host_ed25519_key
test ! -L /etc/machine-id
dbus-uuidgen --ensure=/etc/machine-id
echo picasso >/etc/hostname
printf '127.0.0.1 localhost localhost.localdomain picasso\n::1 localhost localhost.localdomain picasso\n' >/etc/hosts
printf '/dev/sda34 / ext4 rw,noatime,errors=remount-ro 0 1\n' >/etc/fstab
printf 'Picasso Linux | Alpine ARM64 on UFS | GNOME Wayland | USB key login\n' >/etc/motd
printf 'https://dl-cdn.alpinelinux.org/alpine/v3.25/main\nhttps://dl-cdn.alpinelinux.org/alpine/v3.25/community\n' >/etc/apk/repositories
chmod 644 /etc/apk/repositories /etc/hostname /etc/hosts /etc/fstab /etc/motd
install -m644 "$C/gnome-env.sh" /etc/profile.d/99-picasso.sh
printf 'LANG=zh_CN.UTF-8\nLANGUAGE=zh_CN:zh\nLC_MESSAGES=zh_CN.UTF-8\nTZ=Asia/Shanghai\nMOZ_ENABLE_WAYLAND=1\nMOZ_USE_XINPUT2=1\n' >/etc/environment
echo LANG=zh_CN.UTF-8 >/etc/locale.conf
echo MUTTER_DEBUG_DISABLE_HW_CURSORS=1 >>/etc/environment
echo Asia/Shanghai >/etc/timezone
ln -sfn /usr/share/zoneinfo/Asia/Shanghai /etc/localtime
echo gnome >/etc/picasso-desktop
install -m644 "$C/inittab" /etc/inittab
for f in "$S"/bin/*; do install -m755 "$f" /usr/local/bin/; done
for f in "$S"/sbin/*; do install -m755 "$f" /usr/local/sbin/; done
ln -s /usr/local/bin/picasso-session /usr/bin/picasso-session
install -m755 "$B/picasso-shell" /usr/bin/
install -m755 "$B/picasso-gpu-check" "$B/pd-mapper" /usr/local/bin/
install -m755 "$B/picasso-iio-proxy" "$B/picasso-bootloader" /usr/local/sbin/
install -m644 "$B/sunrise.png" /usr/share/backgrounds/picasso/
for k in hidp uhid; do
    install -m644 "$B/$k.ko" "/lib/modules/$release/extra/"
done
for f in modules.order modules.builtin modules.builtin.modinfo; do touch "/lib/modules/$release/$f"; done
depmod -a "$release"
for k in hidp uhid; do
    modinfo -k "$release" -F vermagic "$k" | grep -F "$release "
done
printf '[General]\nUserspaceHID=true\nClassicBondedOnly=true\n' >/etc/bluetooth/input.conf
install -m644 "$C/xorg-fb.conf.in" /etc/X11/picasso-fb.in
install -m644 "$C/xorg-gpu.conf.in" /etc/X11/picasso-gpu.in
install -m644 "$C/NetworkManager.conf" /etc/NetworkManager/conf.d/90-picasso.conf
install -m644 "$C/gdm.conf" /etc/gdm/custom.conf
install -m644 "$C/logind.conf" /etc/elogind/logind.conf
install -m644 "$C/logind.conf" /etc/elogind/logind.conf.d/90-picasso.conf
install -m644 "$C/85-picasso-sensors.rules" /etc/udev/rules.d/
install -m644 "$C/org.picasso.Rotation.service" /usr/share/dbus-1/services/
install -m644 "$C/rotation-autostart.desktop" /etc/xdg/autostart/picasso-rotation.desktop
install -m644 "$C/rotation.desktop" /usr/local/share/applications/picasso-rotation.desktop
install -m644 "$C/picasso-admin.desktop" /usr/local/share/applications/
install -m644 "$C/admin.rules" /etc/polkit-1/rules.d/42-picasso-admin.rules
install -m440 "$C/picasso.sudoers" /etc/sudoers.d/30-picasso
install -m755 "$S/openssh/openssh.py" /usr/local/sbin/picasso-openssh
install -m755 "$S/openssh/service.sh" /etc/init.d/sshd
install -m755 "$S/openssh/dispatcher.sh" /etc/NetworkManager/dispatcher.d/65-picasso-sshd
install -m644 "$S/openssh/00-picasso.conf" /etc/ssh/sshd_config.d/
# The login user is not a member of wheel, input or disk.
adduser -D -u 1000 -s /bin/ash picasso
addgroup picasso netdev
addgroup picasso render
test "$(id -u picasso)" = 1000
visudo -c
/usr/sbin/sshd -t
/usr/sbin/sshd -T | grep -iqx 'passwordauthentication no'
test -u /bin/su && test -u /usr/bin/sudo || exit 1
echo '[User]
Session=gnome
XSession=gnome
SessionType=wayland
Language=zh_CN.UTF-8
SystemAccount=false' >/var/lib/AccountsService/users/picasso
chmod 600 /var/lib/AccountsService/users/picasso
chown gdm:gdm /var/lib/gdm
chmod 750 /var/lib/gdm
cat >/etc/udev/rules.d/99-picasso.rules <<'RULES'
SUBSYSTEM=="input", KERNEL=="event*", ATTRS{name}=="NVTCapacitiveTouchScreen", ENV{ID_INPUT}="1", ENV{ID_INPUT_TOUCHSCREEN}="1", ENV{ID_INPUT_MOUSE}="", ENV{ID_INPUT_TOUCHPAD}="", ENV{ID_INPUT_WIDTH_MM}="69", ENV{ID_INPUT_HEIGHT_MM}="153", TAG+="seat", TAG+="uaccess"
SUBSYSTEM=="drm", KERNEL=="card[0-9]*", TAG+="seat", TAG+="master-of-seat"
SUBSYSTEM=="drm", KERNEL=="renderD*", GROUP="render", MODE="0660"
SUBSYSTEM=="block", KERNEL=="sd*", ENV{UDISKS_IGNORE}="1"
RULES
printf 'user-db:user\nsystem-db:picasso\n' >/etc/dconf/profile/user
install -m644 "$C/gnome.settings" /etc/dconf/db/picasso.d/00-defaults
echo '570c4f6ffffee71c13c6f97bc3beddf0f0edc3d0cef01dbc79473ffa3b2c92fb  /setup/dock.zip' |sha256sum -c -
ext=/usr/share/gnome-shell/extensions/dash-to-dock@micxgx.gmail.com
mkdir -p "$ext"
unzip -oq /setup/dock.zip -d "$ext"
test -f "$ext/metadata.json"
glib-compile-schemas --strict "$ext/schemas"
dconf update
test -f /etc/dconf/db/picasso
install -d -m755 /usr/lib/firefox-esr/defaults/pref
install -m644 "$C/firefox-esr-picasso.js" /usr/lib/firefox-esr/defaults/pref/99-picasso.js
ff=/usr/share/applications/org.mozilla.firefox-esr.desktop
if [ -s "$ff" ]; then
    sed -E 's#^Exec=(/usr/bin/|/usr/lib/firefox-esr/)?firefox-esr( |$)#Exec=/usr/local/bin/picasso-firefox\2#' "$ff" \
        >/usr/local/share/applications/org.mozilla.firefox-esr.desktop
fi
mkdir -p "$picasso_home"/.config/openbox "$picasso_home"/.config/autostart "$picasso_home"/.local/share/applications
install -m644 "$C/rc.xml" "$picasso_home"/.config/openbox/
chown -R picasso:picasso "$picasso_home"
su picasso -c '
    set -eu
    cd "$HOME"
    umask 077
    mkdir -p Desktop Documents Projects Downloads Pictures Videos Music Templates Public
    printf "[Desktop Entry]\nType=Application\nName=Fcitx 5\nHidden=true\n" >.config/autostart/org.fcitx.Fcitx5.desktop
    for d in Desktop Documents Downloads Pictures Music Videos Templates Public; do
        v=$(echo "$d" | tr a-z A-Z)
        case "$v" in DOWNLOADS) v=DOWNLOAD;; PUBLIC) v=PUBLICSHARE;; esac
        printf "XDG_%s_DIR=\"\$HOME/%s\"\n" "$v" "$d"
    done >.config/user-dirs.dirs
    printf "zh_CN\n" >.config/user-dirs.locale
    gsettings get org.gnome.shell enabled-extensions
    gsettings get org.gnome.desktop.a11y.applications screen-keyboard-enabled
    gsettings get org.gnome.desktop.interface scaling-factor
'
test -x /sbin/init && test "$(readlink /sbin/init)" = /bin/busybox || exit 1
for f in /usr/local/sbin/picasso-* /usr/local/bin/picasso-* /usr/local/bin/gnome-user; do
    case "$(head -c2 "$f")" in '#!') ;; *) continue;; esac
    if head -1 "$f" |grep -q python; then python3 -m py_compile "$f"; else /bin/sh -n "$f"; fi
done
gnome-shell --version
echo 'GNOME user and hardware helpers configured'
