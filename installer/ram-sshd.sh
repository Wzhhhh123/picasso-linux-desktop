#!/bin/sh
set -eu
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
umask 077
exec </dev/null >>/run/ssh.log 2>&1
key=/etc/dropbear/host
if [ ! -s "$key" ]; then
    dropbearkey -t ed25519 -f "$key" >/dev/null
fi
dropbearkey -y -f "$key" | grep '^ssh-ed25519 ' >/run/host.pub
test "$(cat /run/interface)" = usb0 || { sleep 3; exit 1; }
exec /usr/sbin/dropbear -F -E -s -j -k -l usb0 -r "$key" -p 22 -P /run/dropbear-usb.pid
