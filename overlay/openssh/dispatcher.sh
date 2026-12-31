#!/bin/sh
# Refresh only this SSH listener when NetworkManager changes wlan0.
[ "$1" = wlan0 ] || exit 0
case "$2" in
    up|dhcp4-change|reapply) exec /usr/local/sbin/picasso-openssh update ;;
    pre-down|down) exec /usr/local/sbin/picasso-openssh offline ;;
esac
exit 0
