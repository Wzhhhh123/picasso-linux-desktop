#!/bin/bash
# Inside a CLEAN, offline Ubuntu arm64 chroot with /setup bind-mounted.
# All keys, radio data and credentials are added ON THE HANDSET later.
set -euo pipefail
umask 022
test "$(id -u)" = 0
test "${SYSTEMD_OFFLINE:-}" = 1
test "$(dpkg --print-architecture)" = arm64
grep -qx VERSION_CODENAME=noble /etc/os-release
test -f /setup/picasso-offline-build
test -f /usr/sbin/policy-rc.d
test ! -e /etc/picasso-root
test ! -e /etc/picasso-install
test ! -e /root/.ssh/authorized_keys
test ! -e /etc/dropbear/host
release=7.3.5-00001-gfdb38e3cdc12-dirty
src=/setup/ubuntu
o=/setup/overlay
hw=/usr/local/lib/picasso-hw
s=/usr/local/sbin
u=/etc/systemd/system
c="$src/etc"
put() { install -Dm644 "$1" "$2"; }
bin() { install -Dm755 "$1" "$2"; }
dropin() { put "$c/$1" "$u/$2.service.d/90-picasso.conf"; }
link() { mkdir -p "$(dirname "$2")"; ln -sfn "$1" "$2"; }
want() {
    local unit=$1 target=${2:-multi-user}
    local from="/usr/lib/systemd/system/$unit"
    if test -f "$u/$unit"; then from="$u/$unit"; fi
    test -f "$from"
    link "$from" "$u/$target.target.wants/$unit"
}

# A regular desktop account, polkit and Ubuntu's standard sudo group.
for grp in netdev render fastrpc; do getent group "$grp" >/dev/null || groupadd -r "$grp"; done
getent group picasso >/dev/null || groupadd -g 1000 picasso
getent passwd picasso >/dev/null || useradd -u 1000 -g picasso -G sudo,netdev,render -m -s /bin/bash -c 'Picasso' picasso
test "$(id -u picasso)" = 1000
test "$(id -g picasso)" = 1000
getent passwd fastrpc >/dev/null || useradd -r -M -g fastrpc -d /nonexistent -s /usr/sbin/nologin fastrpc
for account in root picasso; do usermod -L "$account"; done
home=$(getent passwd picasso | cut -d: -f6)
test "$home" = "/home/$(id -un picasso)"
chmod 700 "$home"
for name in Desktop Documents Downloads Projects Music Pictures Videos Templates Public .config; do
    install -d -o picasso -g picasso -m700 "$home/$name"
done
for name in Desktop Documents Downloads Music Pictures Videos Templates Public; do
    key=${name^^}
    if [ "$key" = DOWNLOADS ]; then key=DOWNLOAD; fi
    if [ "$key" = PUBLIC ]; then key=PUBLICSHARE; fi
    printf 'XDG_%s_DIR="$HOME/%s"\n' "$key" "$name"
done >"$home/.config/user-dirs.dirs"
echo zh_CN >"$home/.config/user-dirs.locale"
chown picasso:picasso "$home"/.config/user-dirs.*
# Match only the built-in, EDID-less panel. Respect saved user settings.
if [ ! -e "$home/.config/monitors.xml" ]; then
    install -o picasso -g picasso -m600 "$c/monitors.xml" "$home/.config/monitors.xml"
fi
install -d -m700 /var/lib/picasso /root/.ssh /etc/dropbear /etc/NetworkManager/system-connections
install -d -m755 /mnt/{modem-fw,dsp-fw,bt-fw} /usr/local/{sbin,bin,share/applications} \
    /usr/lib/firmware/{qca,qcom,novatek,ath10k/WCN3990/hw1.0} "$hw" /etc/ssh
printf 'picasso\n' >/etc/hostname
cat >/etc/hosts <<'EOF'
127.0.0.1 localhost
127.0.1.1 picasso
::1 localhost ip6-localhost ip6-loopback
ff02::1 ip6-allnodes
ff02::2 ip6-allrouters
EOF
echo '# The initramfs already mounted the verified ext4 system directory.' >/etc/fstab
echo Asia/Shanghai >/etc/timezone
link /usr/share/zoneinfo/Asia/Shanghai /etc/localtime
if ! locale -a | grep -iqx 'zh_CN.utf8'; then
    sed -i 's/^# *zh_CN.UTF-8 UTF-8$/zh_CN.UTF-8 UTF-8/; s/^# *en_US.UTF-8 UTF-8$/en_US.UTF-8 UTF-8/' /etc/locale.gen
    locale-gen
fi
locale -a | grep -iqx 'zh_CN.utf8'
printf 'LANG=zh_CN.UTF-8\nLANGUAGE=zh_CN:zh:en\n' >/etc/default/locale
put "$o/config/gnome-env.sh" /etc/profile.d/90-picasso.sh
mkdir -p /etc/environment.d
printf 'MUTTER_DEBUG_DISABLE_HW_CURSORS=1\nMOZ_ENABLE_WAYLAND=1\n' >/etc/environment.d/90-picasso.conf
# The boot223 marker identifies the boot container, not the active kernel.
printf 'picasso Ubuntu 24.04 LTS arm64 | boot223\n' >/etc/picasso-ubuntu
echo gnome >/etc/picasso-desktop

# Private runtime libraries keep distribution packages independently updatable.
for name in hexagonrpcd libhexagonrpc.so.0.4 libqrtr.so.1 libssc.so.2 pd-mapper picasso-bootloader \
    picasso-gpu-check picasso-iio-proxy qrtr-lookup rmtfs tqftpserv; do
    bin "/setup/hw/$name" "$hw/$name"
done
link "$hw/picasso-gpu-check" /usr/local/bin/picasso-gpu-check
for name in hidp uhid qcom-wdt fuse uinput; do
    put "/setup/modules/$name.ko" "/usr/lib/modules/$release/extra/$name.ko"
    put "/setup/modules/$name.required" "$hw/$name.required"
    modinfo -F vermagic "/usr/lib/modules/$release/extra/$name.ko" | grep -Fq "$release "
done
mkdir -p /etc/modules-load.d
printf 'fuse\nuhid\n' >/etc/modules-load.d/90-picasso.conf
for f in modules.order modules.builtin modules.builtin.modinfo; do touch "/usr/lib/modules/$release/$f"; done
depmod "$release"
if test -f /setup/r3/qcom-wdt.ko; then
    r3=7.3.5-picasso-r3
    kdir=/usr/lib/modules/$r3
    put /setup/r3/qcom-wdt.ko "$kdir/extra/qcom-wdt.ko"
    for f in modules.builtin modules.builtin.modinfo; do
        test -s "/setup/r3/$f"
        put "/setup/r3/$f" "$kdir/$f"
    done
    : >"$kdir/modules.order"
    modinfo -F vermagic "$kdir/extra/qcom-wdt.ko" | grep -Fq "$r3 "
    depmod "$r3"
    for m in qcom-wdt uhid hidp uinput fuse; do modprobe -S "$r3" -n "$m"; done
fi
for name in stability usb usb-link modem-prepare modem-start bt-address bluetooth sensors sensors-prepare lp powerkey; do
    bin "$o/sbin/picasso-$name" "$s/picasso-$name"
done
sed -i -e "s,/usr/bin/rmtfs,$hw/rmtfs,g;s,/usr/local/bin/pd-mapper,$hw/pd-mapper,g;s,/usr/bin/tqftpserv,$hw/tqftpserv,g" "$s/picasso-modem-start"
sed -i "s,/usr/bin/hexagonrpcd,$hw/hexagonrpcd,g" "$s/picasso-sensors"
sed -i "s,/usr/bin/qrtr-lookup,$hw/qrtr-lookup,g" "$s/picasso-bt-address"
sed -i -e 's,/lib/firmware/qca,/usr/lib/firmware/qca,g' -e '/^exec .*bluetoothd -n$/c exit 0' "$s/picasso-bluetooth"
# Loading the stock HIDP fallback is optional. BlueZ uses UHID for normal HID devices.
for f in "$src"/lib/picasso-*; do bin "$f" "$s/$(basename "$f")"; done
for f in "$src"/units/picasso-*; do put "$f" "$u/$(basename "$f")"; done
for f in "$src"/checks/*; do
    test -f "$f" || continue
    bin "$f" "/usr/local/lib/picasso-checks/$(basename "$f")"
done
app=/usr/local/share/picasso-apps
for f in "$src"/apps/* "$o/apps/cc-switch.desktop" "$o/codex/chatgpt.desktop" "$o/codex/codex-projects"; do
    put "$f" "$app/$(basename "$f")"
done
bin "$src/apps/activate.sh" /usr/local/sbin/picasso-activate-app
bin "$o/codex/smoke-test.py" /usr/local/lib/picasso-checks/codex.py
for f in gnome-user picasso-rotation; do bin "$o/bin/$f" "/usr/local/bin/$f"; done
bin "$src/bin/picasso-wifi-check" /usr/local/bin/picasso-wifi-check
put "$o/config/85-picasso-sensors.rules" /etc/udev/rules.d/85-picasso-sensors.rules
put "$c/86-picasso-ssc.rules" /etc/udev/rules.d/86-picasso-ssc.rules
put "$c/99-picasso.rules" /etc/udev/rules.d/99-picasso.rules
put "$o/config/org.picasso.Rotation.service" /usr/share/dbus-1/services/org.picasso.Rotation.service
put "$o/config/rotation-autostart.desktop" /etc/xdg/autostart/picasso-rotation.desktop
put "$o/config/rotation.desktop" /usr/local/share/applications/picasso-rotation.desktop
put "$c/custom.conf" /etc/gdm3/custom.conf
printf '/usr/sbin/gdm3\n' >/etc/X11/default-display-manager
install -d -m755 /etc/dconf/profile
printf 'user-db:user\nsystem-db:picasso\nsystem-db:local\n' >/etc/dconf/profile/user
put "$c/gnome.defaults" /etc/dconf/db/picasso.d/10-picasso
mkdir -p /etc/dconf/db/local.d
dconf update
test -s /usr/share/wayland-sessions/ubuntu.desktop
test -s /usr/share/gnome-session/sessions/ubuntu.session
for profile in ubuntu gnome; do
    put /etc/dconf/profile/user "/etc/dconf/profile/$profile"
done
put "$c/90-picasso.conf" /etc/NetworkManager/conf.d/90-picasso.conf
put "$c/10-usb.link" /etc/systemd/network/10-picasso-usb.link
put "$c/ssh-picasso.conf" /etc/ssh/ssh-picasso.conf
bin "$c/65-picasso-ssh" /etc/NetworkManager/dispatcher.d/65-picasso-ssh
link ../65-picasso-ssh /etc/NetworkManager/dispatcher.d/pre-down.d/65-picasso-ssh
for item in login:logind journal:journald system:system sleep:sleep; do
    put "$c/90-picasso-${item%:*}.conf" "/etc/systemd/${item#*:}.conf.d/90-picasso.conf"
done
dropin 90-bluez.conf bluetooth
dropin 90-sensor.conf iio-sensor-proxy
dropin 90-gdm.conf gdm
dropin 90-upower.conf upower
dropin 90-sshd.conf ssh
dropin 90-networkmanager.conf NetworkManager
dropin 90-timedated.conf systemd-timedated
printf '[General]\nUserspaceHID=true\nClassicBondedOnly=true\n' >/etc/bluetooth/input.conf
a=/usr/share/alsa/ucm2
put "$src/audio/Picasso.conf" "$a/conf.d/sm8250/Xiaomi-RedmiK305G-picasso-G7AE.conf"
link Xiaomi-RedmiK305G-picasso-G7AE.conf "$a/conf.d/sm8250/Xiaomi-Redmi-K30-5G.conf"
put "$src/audio/HiFi.conf" "$a/Qualcomm/Picasso/HiFi.conf"
put "$src/audio/51-picasso.lua" /etc/wireplumber/main.lua.d/51-picasso.lua
for name in pipewire wireplumber; do
    put "$c/90-audio.conf" "/etc/systemd/user/$name.service.d/90-picasso.conf"
done
for name in pipewire.socket pipewire-pulse.socket; do
    link "/usr/lib/systemd/user/$name" "/etc/systemd/user/sockets.target.wants/$name"
done
link /usr/lib/systemd/user/wireplumber.service /etc/systemd/user/pipewire.service.wants/wireplumber.service

# Fixed service list, independent of the package installer's preset ordering.
# Noble enables socket activation via a Requires symlink; remove it as
# well as the socket target link before masking the default listener.
rm -f "$u/ssh.service.requires/ssh.socket" "$u/sockets.target.wants/ssh.socket"
for name in ssh.socket qrtr-ns.service NetworkManager-wait-online.service systemd-networkd.service systemd-networkd.socket; do
    link /dev/null "$u/$name"
done
link /usr/lib/systemd/system/ssh.service "$u/sshd.service"
link /usr/lib/systemd/system/gdm.service "$u/display-manager.service"
link /usr/lib/systemd/system/graphical.target "$u/default.target"
link /usr/lib/systemd/system/bluetooth.service "$u/dbus-org.bluez.service"
want systemd-timesyncd.service sysinit
for name in ssh NetworkManager systemd-resolved bluetooth iio-sensor-proxy; do
    want "$name.service"
done
for f in "$src"/units/*.service; do
    name=$(basename "$f")
    case "$name" in
        *@.service) continue ;;
        *) want "$name" ;;
    esac
done
rm -f "$u/graphical.target.wants/picasso-health.service"
mkdir -p /var/log/journal
chgrp systemd-journal /var/log/journal
chmod 2755 /var/log/journal
link ../run/systemd/resolve/stub-resolv.conf /etc/resolv.conf
# All these are build-time generated. Never clone a host's identity.
rm -f /etc/ssh/ssh_host_* /var/lib/systemd/random-seed /var/lib/dbus/machine-id
: >/etc/machine-id
link /etc/machine-id /var/lib/dbus/machine-id
echo 'Ubuntu Noble overlay configured'
