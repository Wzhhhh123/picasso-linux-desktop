#!/bin/sh
umask 077
report() {
    /bin/busybox stty raw -echo -ixon -ixoff -opost || return
    while IFS= read -r -n 32 request; do
        case "$request" in
            ''|PICASSO-STATUS)
                echo 'Redmi K30 5G / picasso RAM Linux'
                echo "Installer $(cat /etc/picasso-install)"
                uname -r
                cat /run/host.pub 2>/dev/null
                if [ -s /run/dropbear-usb.pid ]; then echo 'SSH running'; else echo 'SSH pending'; fi
                echo ;;
        esac
    done
}
while :; do
    if [ -c /dev/ttyGS0 ]; then report <>/dev/ttyGS0 >&0 2>/dev/null; fi
    sleep 1
done
