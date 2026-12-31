#!/bin/sh
# Optional install on a verified UFS desktop. Never login, change a proxy or open a VPN.
set -eu
umask 022
export PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
test "$(id -u)" = 0
stage=$PWD
echo "$stage" |grep -Eq '^/var/lib/picasso/app-[0-9a-f]{16}$'
test -s /etc/picasso-install
test -s /etc/picasso-root
test -x /usr/bin/bwrap
test "$(uname -m)" = aarch64
test "$(id -u picasso)" = 1000
trap 'echo failed >"$stage/status"' EXIT
exec 9>/run/picasso-app-setup.lock
flock -n 9
test ! -e status
sha256sum -c - <<'VERIFIED'
a91d5a93010193712d346d761372b7c9db6dfcf093893161c64ca107f05914f2  base.tgz
d4ff99652f15abe1568dbf296e83f65ed5098fdb70950005725a44de2df73965  codex.deb
be179215950e1c96131a7162ba186b6fffef2b49d6944915d8ada365e7f59989  cc.AppImage
VERIFIED
case "$1" in
    ubuntu) mirror=https://ports.ubuntu.com/ubuntu-ports/ ;;
    tuna) mirror=https://mirrors.tuna.tsinghua.edu.cn/ubuntu-ports/ ;;
    *) exit 2 ;;
esac
mkdir -p /opt/picasso
root=/opt/picasso/ubuntu
test ! -e "$root" && test ! -L "$root" || exit 1
mkdir -m755 "$root"
tar -xzf base.tgz -C "$root"
test -s "$root/usr/share/keyrings/ubuntu-archive-keyring.gpg"
test ! -L "$root/etc/resolv.conf"
touch "$root/etc/resolv.conf"
mkdir -p "$root/etc/ssl/certs" "$root/usr/local/bin" "$root/var/tmp" "$root/mnt"
install -m644 /etc/ssl/certs/ca-certificates.crt "$root/etc/ssl/certs/ca-certificates.crt"
printf '#!/bin/sh\nexit 101\n' >"$root/usr/sbin/policy-rc.d"
chmod 755 "$root/usr/sbin/policy-rc.d"
printf 'Types: deb\nURIs: %s\nSuites: noble noble-updates noble-security\nComponents: main universe\nArchitectures: arm64\nSigned-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg\n' "$mirror" >"$root/etc/apt/sources.list.d/ubuntu.sources"
: >"$root/etc/apt/sources.list"
install -m644 codex.deb "$root/var/tmp/chatgpt_arm64.deb"
u=/usr/local/sbin/picasso-ubuntu
install -m755 codex/maintenance.sh "$u"
"$u" test -f /var/tmp/chatgpt_arm64.deb
test "$("$u" dpkg-deb -f /var/tmp/chatgpt_arm64.deb Architecture)" = arm64
test "$("$u" dpkg-deb -f /var/tmp/chatgpt_arm64.deb Package)" = chatgpt
test "$("$u" dpkg-deb -f /var/tmp/chatgpt_arm64.deb Version)" = 26.1218.102019
"$u" apt-get -o Acquire::Retries=3 -o APT::Update::Error-Mode=any update
nice -n 10 "$u" env DPKG_DEB_THREADS_MAX=1 apt-get -y --no-remove --no-install-recommends \
    -o Acquire::Retries=3 install /var/tmp/chatgpt_arm64.deb ca-certificates git openssh-client dbus-bin \
    xdg-utils libsecret-1-0 libnotify4 libxss1 libxtst6 libgtk-3-0t64 fonts-noto-cjk fontconfig libgl1-mesa-dri \
    libpulse0 curl bubblewrap ripgrep python3 python3-venv less unzip nano procps build-essential pkg-config dbus-x11 \
    libwayland-client0 libxkbcommon0 xdg-desktop-portal locales libxkbfile1 libxshmfence1 libdrm2 libegl1 libgles2 \
    desktop-file-utils gnome-keyring squashfs-tools
"$u" dpkg --configure -a
test -z "$("$u" dpkg --audit)"
"$u" apt-get check
"$u" dpkg-query -W chatgpt
"$u" localedef -i zh_CN -f UTF-8 zh_CN.UTF-8
"$u" groupadd -g 1000 picasso
"$u" useradd -M -u 1000 -g 1000 -s /bin/bash picasso
guest_home=$("$u" getent passwd picasso |cut -d: -f6)
test "$guest_home" = "/home/$(id -un 1000)"
"$u" install -d -m700 -o picasso -g picasso "$guest_home"
"$u" dbus-uuidgen --ensure=/etc/machine-id
for tool in codex node rg; do
    test -x "$root/usr/lib/chatgpt/resources/$tool"
    ln -s "/usr/lib/chatgpt/resources/$tool" "$root/usr/local/bin/$tool"
done
install -m755 codex/xdg-open "$root/usr/local/bin/xdg-open"
mkdir -p /usr/local/share/applications /usr/local/share/icons/hicolor/512x512/apps /usr/local/lib/picasso
install -m755 codex/launcher.py /usr/local/bin/picasso-codex
install -m755 codex/codex-projects codex/codex-terminal /usr/local/bin/
install -m755 codex/smoke-test.py /usr/local/bin/picasso-codex-test
for tool in codex codex-shell codex-desktop;do ln -s picasso-codex "/usr/local/bin/$tool";done
install -m644 "$root/usr/share/pixmaps/chatgpt.png" /usr/local/share/icons/hicolor/512x512/apps/picasso-codex.png
install -m644 codex/chatgpt.desktop /usr/local/share/applications/
install -m755 apps/launcher.py /usr/local/bin/picasso-app
install -m755 apps/app-start.sh /usr/local/bin/picasso-app-start
install -m755 apps/open-web.py /usr/local/bin/picasso-open-web
install -m644 apps/browser.desktop /usr/local/bin/picasso-browser.desktop
ln -s picasso-app /usr/local/bin/cc-switch
# Drop privileges before unpacking the AppImage. Never execute its embedded runtime.
install -m755 apps/unpack.sh /usr/local/lib/picasso/unpack-cc
install -m644 cc.AppImage /opt/picasso/.cc-install.AppImage
su picasso -c 'cd "$HOME" && /usr/local/lib/picasso/unpack-cc'
install -m644 apps/cc-switch.desktop /usr/local/share/applications/
install -m755 codex/pin.py /usr/local/lib/picasso/pin.py
update-desktop-database /usr/local/share/applications
su picasso -c 'cd "$HOME" && /usr/local/bin/codex --version'
su picasso -c '/usr/local/bin/gnome-user /usr/local/lib/picasso/pin.py' || echo 'Use the application grid to pin Codex'
rm -f /opt/picasso/.cc-install.AppImage "$root/var/tmp/chatgpt_arm64.deb"
rm -f base.tgz codex.deb cc.AppImage
sync
echo 'Codex and CC Switch ARM64 installed. Sign in privately from GNOME.'
trap - EXIT
echo ok >status
