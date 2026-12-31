#!/bin/sh
# The USB identification strings and MAC addresses match the RAM rescue image.
set -eu
umask 077
g=/sys/kernel/config/usb_gadget/picasso
mkdir "$g"
cd "$g"
echo 0x1d6b >idVendor
echo 0x0104 >idProduct
echo 0x0200 >bcdUSB
echo 0x0200 >bcdDevice
echo 0xef >bDeviceClass
echo 0x02 >bDeviceSubClass
echo 0x01 >bDeviceProtocol
mkdir strings/0x409 configs/c.1 configs/c.1/strings/0x409
echo picasso-ram-01 >strings/0x409/serialnumber
echo Linux >strings/0x409/manufacturer
echo 'Picasso Linux' >strings/0x409/product
echo 'USB Ethernet and status' >configs/c.1/strings/0x409/configuration
mkdir functions/ncm.usb0
echo 02:00:00:00:00:02 >functions/ncm.usb0/dev_addr
echo 02:00:00:00:00:01 >functions/ncm.usb0/host_addr
ln -s "$g/functions/ncm.usb0" configs/c.1/net
mkdir functions/acm.GS0
ln -s "$g/functions/acm.GS0" configs/c.1/status
for n in $(seq 1 30); do
    for u in /sys/class/udc/*; do
        [ -e "$u" ] && echo "$(basename "$u")" >UDC && break 2
    done
    sleep 0.3
done
net=$(cat functions/ncm.usb0/ifname 2>/dev/null || true)
[ -n "$net" ] && [ -e "/sys/class/net/$net/flags" ] || net=usb0
cd /
for n in $(seq 1 40); do
    ip link set "$net" up && break
    sleep 0.2
done
ip address replace 10.77.71.2/30 dev "$net"
ip -6 address replace fe80::7250/64 dev "$net"
ip address replace 169.254.72.50/16 dev "$net"
echo "$net" >/run/interface
