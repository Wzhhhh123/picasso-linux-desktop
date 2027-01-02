#!/bin/sh
# Run in a new mount, PID and network namespace on the same phone.
# The root directory was built and checked before this step.
set -eu
test "$(id -u)" = 0
test "$$" = 1
test -e /etc/alpine-release
test -s /etc/picasso-install
test "$(readlink /proc/self/ns/net)" != "$(readlink /proc/1/ns/net)"
test "$(readlink /proc/self/ns/mnt)" != "$(readlink /proc/1/ns/mnt)"
test "$(readlink /proc/self/ns/pid)" != "$(readlink /proc/1/ns/pid)"
r=/ubuntu-noble.stage
test "$(readlink -e "$r")" = "$r"
test "$(stat -c %u "$r")" = 0
test -s "$r/etc/picasso-ubuntu"
cmp /etc/picasso-install "$r/etc/picasso-install"
cmp /etc/picasso-root "$r/etc/picasso-root"
test ! -f "$r/usr/sbin/policy-rc.d"
mount -t proc -o nosuid,nodev,noexec proc "$r/proc"
mount -t tmpfs -o mode=755,nosuid tmpfs "$r/dev"
mkdir -p "$r/dev/pts" "$r/dev/shm"
mount -t devpts -o newinstance,mode=620,gid=5,ptmxmode=0666 devpts "$r/dev/pts"
ln -s pts/ptmx "$r/dev/ptmx"
for f in null zero urandom random full tty;do
    touch "$r/dev/$f"
    mount --bind "/dev/$f" "$r/dev/$f"
done
ln -s /proc/self/fd "$r/dev/fd"
ln -s fd/0 "$r/dev/stdin"
ln -s fd/1 "$r/dev/stdout"
ln -s fd/2 "$r/dev/stderr"
mount -t tmpfs -o mode=1777,nosuid,nodev tmpfs "$r/dev/shm"
mount -t tmpfs -o mode=755,nosuid,nodev tmpfs "$r/run"
mount -t tmpfs -o mode=1777,nosuid,nodev tmpfs "$r/tmp"
mount -t sysfs -o ro,nosuid,nodev,noexec sysfs "$r/sys"
test -z "$(ls "$r/sys/class/net" | grep -v '^lo$')" || exit 1
inside() {
    chroot "$r" /usr/bin/env -i PATH=/usr/local/bin:/usr/local/sbin:/usr/bin:/usr/sbin:/bin:/sbin \
        LC_ALL=C.UTF-8 HOME=/root TERM=dumb SYSTEMD_OFFLINE=1 DEBIAN_FRONTEND=noninteractive \
        DPKG_DEB_THREADS_MAX=1 "$@"
}
printf '#!/bin/sh\nexit 101\n' >"$r/usr/sbin/policy-rc.d"
chmod 755 "$r/usr/sbin/policy-rc.d"
trap 'rm -f "$r/usr/sbin/policy-rc.d"' EXIT
for app;do
    case "$app" in
        desktop)
            # The original image has the calendar D-Bus definitions but no
            # service binary. Include AT-SPI, Dbusmenu and RealtimeKit.
            package=/var/lib/picasso/noble-incoming/desktop-support.tar
            test -f "$package" && test ! -L "$package"
            echo "1aff80e4259d92a2ce3be3ac72b1999c8e3c6f4044d0344f612ae9d82bbcf65f  $package" | sha256sum -c -
            mkdir -m755 "$r/run/desktop"
            tar -xf "$package" -C "$r/run/desktop"
            inside /bin/bash -eu <<'DESKTOP'
set -- /run/desktop/*_arm64.deb
test "$#" = 14
nice -n 12 dpkg --skip-same-version -i "$@"
test -x /usr/libexec/at-spi-bus-launcher
test -x /usr/libexec/evolution-source-registry
test -f /usr/lib/systemd/user/evolution-source-registry.service
test -x /usr/bin/gnome-calendar
test -x /usr/libexec/rtkit-daemon
test -s /usr/share/dbus-1/system-services/org.freedesktop.RealtimeKit1.service
test -s /usr/lib/aarch64-linux-gnu/girepository-1.0/Dbusmenu-0.4.typelib
python3 -I -B -c 'import gi; gi.require_version("Dbusmenu", "0.4"); from gi.repository import Dbusmenu'
test -s /usr/share/backgrounds/warty-final-ubuntu.png
test -s /usr/share/backgrounds/ubuntu-wallpaper-d.png
DESKTOP
            ;;
        accessibility)
            # For the first staged image only. New builds already include at-spi2-core.
            if ! inside test -x /usr/libexec/at-spi-bus-launcher; then
                package=/var/lib/picasso/noble-incoming/at-spi2-core.deb
                test -f "$package" && test ! -L "$package"
                echo "7ba62c0df9d56b1f196ba8483f7062eded873e286a4ce249586d7258ccab489a  $package" | sha256sum -c -
                touch "$r/run/at-spi2-core.deb"
                mount --bind "$package" "$r/run/at-spi2-core.deb"
                mount -o remount,bind,ro "$r/run/at-spi2-core.deb"
                inside nice -n 12 dpkg -i /run/at-spi2-core.deb
            fi
            inside test -x /usr/libexec/at-spi-bus-launcher
            inside test -f /usr/share/dbus-1/services/org.a11y.Bus.service
            ;;
        codex)
            package=/var/lib/picasso/noble-incoming/codex.deb
            test ! -L "$package"
            echo "d4ff99652f15abe1568dbf296e83f65ed5098fdb70950005725a44de2df73965  $package" |sha256sum -c -
            touch "$r/run/codex.deb"
            mount --bind "$package" "$r/run/codex.deb"
            mount -o remount,bind,ro "$r/run/codex.deb"
            inside nice -n 12 dpkg -i /run/codex.deb
            inside picasso-activate-app codex
            inside runuser -u picasso -- codex --version
            inside runuser -u picasso -- node --version
            ;;
        cc-switch)
            inside picasso-activate-app cc-switch
            inside sh -ec 'deps=$(ldd /usr/local/libexec/picasso/cc-switch)
                test -n "$deps" && ! printf "%s\n" "$deps" | grep -q "not found"'
            ;;
        ikuuu-vpn) inside picasso-activate-app ikuuu-vpn ;;
        *) exit 2 ;;
    esac
done
inside /bin/bash -eu <<'CHECK'
dconf update
test -s /etc/dconf/db/picasso
test -z "$(dpkg --audit)"
apt-get check
test "$(id -u picasso)" = 1000
test -x /sbin/init
test -f /usr/share/wayland-sessions/ubuntu.desktop
test -x /usr/local/sbin/picasso-serial
test -s /etc/dropbear/host
dropbearkey -y -f /etc/dropbear/host >/dev/null
mkdir -p /run/sshd
/usr/local/sbin/picasso-wifi-ssh generate
/usr/sbin/sshd -t -f /etc/ssh/ssh-picasso.conf
runuser -u picasso -- /usr/local/lib/picasso-checks/proxy.sh
echo 'Offline check passed'
CHECK
