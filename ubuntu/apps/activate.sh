#!/bin/bash
# This helper is run locally. It never downloads data, starts a GUI or logs in.
set -euo pipefail
test "$(id -u)" = 0
test "$(dpkg --print-architecture)" = arm64
test -s /etc/picasso-ubuntu
app=/usr/local/share/picasso-apps
desk=/usr/local/share/applications
home=$(getent passwd picasso | cut -d: -f6)
test "$(id -u picasso)" = 1000
case "${1:-}" in
  codex)
    test -x /usr/bin/chatgpt
    test -x /usr/lib/chatgpt/resources/codex
    test -x /usr/lib/chatgpt/resources/node
    for f in codex-desktop codex-terminal codex-projects codex-shell; do
        install -m755 "$app/$f" /usr/local/bin/
    done
    ln -sfn /usr/lib/chatgpt/resources/codex /usr/local/bin/codex
    if ! command -v node >/dev/null; then
        ln -sfn /usr/lib/chatgpt/resources/node /usr/local/bin/node
    fi
    sed 's/^Icon=picasso-codex$/Icon=chatgpt/' "$app/chatgpt.desktop" >"$desk/chatgpt.desktop"
    # Some GTK icon themes do not index the package's unthemed pixmap.
    if test -s /usr/share/pixmaps/chatgpt.png; then
        install -Dm644 /usr/share/pixmaps/chatgpt.png /usr/local/share/icons/hicolor/512x512/apps/chatgpt.png
    fi
    ;;
  cc-switch)
    # Only accept the original application binary. Copy with the desktop user's
    # permissions to a private staging directory, check, then install from there.
    src="$home/.local/share/picasso-apps/cc-switch-4.0.66"
    if [[ $# -eq 2 ]]; then
        [[ "$2" =~ ^/run/picasso-app-[a-zA-Z0-9]{8}/out/cc-switch-4\.0\.66$ ]]
        src=$2
    fi
    tmp=$(mktemp -d /run/picasso-cc-XXXXXXXX)
    trap 'rm -f "$tmp/cc-switch" "$tmp/icon"; rmdir "$tmp"' EXIT
    timeout 20 runuser -u picasso -- head -c 134217728 "$src/usr/bin/cc-switch" >"$tmp/cc-switch"
    echo "d7607185fd3b3f6c05309822ebc7811d53d64e17d1c64af98d0be4ac26637083  $tmp/cc-switch" | sha256sum -c -
    icon="$src/usr/share/icons/hicolor/128x128/apps/cc-switch.png"
    timeout 8 runuser -u picasso -- head -c 524288 "$icon" >"$tmp/icon"
    echo "8e24e5968cac75da1698ae5c2cf2d5f542625bc9d2060b9a052f0348f9cf8795  $tmp/icon" | sha256sum -c -
    install -Dm755 "$tmp/cc-switch" /usr/local/libexec/picasso/cc-switch
    install -m755 "$app/cc-switch" /usr/local/bin/
    install -m644 "$app/cc-switch.desktop" "$desk/"
    install -Dm644 "$tmp/icon" /usr/local/share/icons/hicolor/128x128/apps/cc-switch.png
    ;;
  ikuuu-vpn)
    # Use only an existing, owner-supplied app. Do not bundle a VPN.
    runuser -u picasso -- test -x "$home/.local/share/picasso-apps/ikuuu-0.19.0/iKuuuVPN"
    install -m755 "$app/ikuuu-vpn" /usr/local/bin/
    install -m644 "$app/org.ikuuu.vpn.desktop" "$desk/"
    ;;
  *) echo 'Usage: picasso-activate-app codex|cc-switch|ikuuu-vpn' >&2; exit 2 ;;
esac
update-desktop-database "$desk"
