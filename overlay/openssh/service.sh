#!/bin/sh
# BusyBox init on the persistent K30. Do not fake a global OpenRC boot.
exec /usr/local/sbin/picasso-openssh "$@"
