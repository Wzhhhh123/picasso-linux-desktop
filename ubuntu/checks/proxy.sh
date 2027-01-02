#!/bin/sh
# Demonstrate read/write/rollback in a disposable dconf database and bus.
# Does not configure the running desktop, start a VPN or contact a proxy.
set -eu
test "$(id -u)" != 0
umask 077
tmp=$(mktemp -d /tmp/picasso-proxy-XXXXXXXX)
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/home" "$tmp/settings" "$tmp/runtime" "$tmp/cache"
echo 'user-db:isolated' >"$tmp/profile"
env -i HOME="$tmp/home" PATH=/usr/bin:/bin LANG=C.UTF-8 \
    XDG_RUNTIME_DIR="$tmp/runtime" XDG_CONFIG_HOME="$tmp/settings" XDG_CACHE_HOME="$tmp/cache" \
    DCONF_PROFILE="$tmp/profile" XDG_CURRENT_DESKTOP=GNOME dbus-run-session -- sh -eu <<'TEST'
schema=org.gnome.system.proxy
test "$(gsettings writable "$schema" mode)" = true
test "$(gsettings get "$schema" mode)" = "'none'"
gsettings set "$schema.http" host '127.0.0.1'
gsettings set "$schema.http" port 9
gsettings set "$schema" mode manual
test "$(gsettings get "$schema" mode)" = "'manual'"
test "$(gsettings get "$schema.http" port)" = 9
test "$(gsettings get "$schema.http" host)" = "'127.0.0.1'"
gsettings reset-recursively "$schema"
test "$(gsettings get "$schema" mode)" = "'none'"
echo 'PASS isolated GNOME proxy write, read and reset'
TEST
