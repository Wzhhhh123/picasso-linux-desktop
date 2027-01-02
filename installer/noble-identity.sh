#!/bin/bash
# Runs only in the new Ubuntu RAM tree. Never clone a server key from a build.
set -euo pipefail
umask 077
test "$(id -u)" = 0
test "$(dpkg --print-architecture)" = arm64
test -f /setup/fresh-root
test -s /etc/picasso-ubuntu
test -s /etc/picasso-install
test ! -e /etc/picasso-root
test ! -s /etc/machine-id
test ! -e /etc/dropbear/host
test ! -e /etc/ssh/ssh_host_ed25519_key
test -s /root/.ssh/authorized_keys
test -z "$(dpkg --audit)"
test "$(id -u picasso)" = 1000
test "$(id -g picasso)" = 1000
test -e /etc/systemd/system/multi-user.target.wants/picasso-health.service
test -e /etc/systemd/system/multi-user.target.wants/picasso-watchdog.service
for m in qcom-wdt hidp uhid uinput fuse;do modprobe -S 7.3.5-picasso-r3 -n "$m";done
sha256sum -c /setup/firmware.sha256
# This boot-only recovery is tied to the FW01 input selected during staging.
# Install it before copying the new RAM tree. There is no running D-Bus here.
unit=picasso-touch-start.service
target=/etc/systemd/system
test ! -e "$target/$unit"
test ! -e /usr/local/sbin/picasso-touch-start
test ! -e "$target/graphical.target.wants/$unit"
install -d -m755 "$target/graphical.target.wants"
install -m755 /setup/noble-touch-start.py /usr/local/sbin/picasso-touch-start
install -m644 "/setup/$unit" "$target/$unit"
ln -s "../$unit" "$target/graphical.target.wants/$unit"
cmp "/setup/$unit" "$target/graphical.target.wants/$unit"
cmp /setup/noble-touch-start.py /usr/local/sbin/picasso-touch-start
# In this Dropbear release, disabling remote forwarding can suppress the
# reply to an OpenSSH global keepalive request. Keep forwarding disabled.
# Probe from the server and bound the radio-independent serial fallback.
unit=/etc/systemd/system/picasso-loopback.service
relay=/usr/local/sbin/picasso-serial
bridge=/usr/local/lib/picasso-hw/serial-bridge.py
test "$(readlink -e /usr/local/lib/picasso-hw)" = /usr/local/lib/picasso-hw
test "$(stat -c %u:%g:%a /usr/local/lib/picasso-hw)" = 0:0:755
test ! -e "$bridge" && test ! -L "$bridge" || exit 1
test ! -L "$unit" && test ! -L "$relay" || exit 1
test "$(stat -c %u:%g:%a:%h "$unit")" = 0:0:644:1
test "$(stat -c %u:%g:%a:%h "$relay")" = 0:0:755:1
echo "ab5c8fb79123401ff0b90a42f0bd1d2849aa15c0b010347e7333e18bb0399270  $unit"|sha256sum -c -
echo "1e8ed84cee16d4d88802d54aae343ba89b0369f3a144aa975238bf7974fb82a9  $relay"|sha256sum -c -
sed -i 's|^ExecStart=/usr/sbin/dropbear -F -E -s -j -k -p |ExecStart=/usr/sbin/dropbear -F -E -s -j -k -K 8 -p |' "$unit"
install -m644 /setup/noble-serial-bridge.py "$bridge"
sed -i 's|/usr/bin/nc -N 127\.0\.0\.1 2224$|/usr/bin/python3 -ISB /usr/local/lib/picasso-hw/serial-bridge.py|' "$relay"
echo "edb2a2df5cd83ebfd5993afaa0a2815cc88d206c2e31fc8664756737876e291e  $unit"|sha256sum -c -
echo "c88f896c1bae1c4e6f70165b9b794daa2d8994dfb4721eca39fe73933f0f70d4  $relay"|sha256sum -c -
echo "3f70a8cf72bb2fbafba3c328a275cab60af40b3cc08603db6684d676598e25ec  $bridge"|sha256sum -c -
test "$(stat -c %u:%g:%a:%h "$bridge")" = 0:0:644:1
bash -n "$relay"
# A burst on the USB Ethernet link can delay the last few packets for
# seconds. Pace only an accepted USB socket. The SSH service and its
# authentication stay unchanged, even if the kernel lacks this option.
usbdir=/etc/systemd/system/picasso-usb@.service.d
pace=/usr/local/lib/picasso-hw/usb-pace.py
test ! -e "$pace" && test ! -L "$pace" || exit 1
test ! -e "$usbdir" && test ! -L "$usbdir" || exit 1
echo "17e5809f1be153b98e1cd447848a2e984ca39e4449c28fa3309069d28b8f71e6  /etc/systemd/system/picasso-usb.socket" | sha256sum -c -
echo "22770f245b642ec9aac275f7264d736e931377aa15146a6e9fb702173a4aed0a  /etc/systemd/system/picasso-usb@.service" | sha256sum -c -
install -m644 /setup/noble-usb-pace.py "$pace"
mkdir -m755 "$usbdir"
printf '%s\n' '[Service]' "ExecStartPre=-/usr/bin/python3 -ISB $pace" >"$usbdir/50-pace.conf"
chmod 644 "$usbdir/50-pace.conf"
echo "509388d3516a6ab03e5fe85652782d40498f36e6c06804e9801750af3bc8cc54  $pace" | sha256sum -c -
echo "5086ccc1f32ce747c6abf2c721b1884765e593a56814c2c986f6ddb0ed65b5fc  $usbdir/50-pace.conf" | sha256sum -c -
for f in "$pace" "$usbdir/50-pace.conf"; do
    test "$(stat -c %u:%g:%a:%h "$f")" = 0:0:644:1
done
test "$(stat -c %u:%g:%a:%h "$unit")" = 0:0:644:1
test "$(stat -c %u:%g:%a:%h "$relay")" = 0:0:755:1
tr -d '-' </proc/sys/kernel/random/uuid >/etc/machine-id
grep -qxE '[0-9a-f]{32}' /etc/machine-id
chmod 444 /etc/machine-id
install -d -m700 /etc/dropbear
dropbearkey -t ed25519 -f /etc/dropbear/host >/dev/null
dropbearkey -y -f /etc/dropbear/host |awk '$1=="ssh-ed25519"{print $1,$2}' >/setup/host.pub
test "$(wc -l </setup/host.pub)" = 1
ssh-keygen -q -t ed25519 -N '' -C picasso -f /etc/ssh/ssh_host_ed25519_key
chmod 600 /etc/dropbear/host /etc/ssh/ssh_host_ed25519_key
install -d -m755 /run/sshd /mnt
visudo -c
/usr/sbin/sshd -t -f /etc/ssh/ssh-picasso.conf
/bin/bash -n /setup/noble-transfer.sh
echo "Ubuntu RAM tree prepared"
