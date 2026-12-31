#!/bin/sh
# Runs inside the app's private Ubuntu mount and D-Bus namespaces.
set -eu
umask 077
if [ "${PICASSO_START_BUS:-}" = 1 ]; then
    /usr/bin/dbus-daemon --session --address=unix:path=/run/picasso-bus/session --fork --nopidfile
    unset PICASSO_START_BUS
fi
mkdir -p "$HOME/.config" "$HOME/Downloads"
if [ ! -e "$HOME/.config/user-dirs.dirs" ]; then
    printf '%s\n' 'XDG_DOWNLOAD_DIR="$HOME/Downloads"' >"$HOME/.config/user-dirs.dirs"
fi
exec /mnt/AppRun
