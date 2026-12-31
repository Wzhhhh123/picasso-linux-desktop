#!/bin/sh
# Optional, bounded, low duty-cycle GPU exercise. Run as the desktop user.
# Opens a private offscreen EGL surface and never interacts with the desktop.
set -eu
[ "$(id -u)" = 1000 ] && [ -f /etc/picasso-root ] || exit 1
test -x /usr/local/bin/picasso-gpu-check
limit=${1:-12}
case "$limit" in *[!0-9]*|'') exit 2;; esac
[ "$limit" -gt 0 ] && [ "$limit" -le 360 ] || exit 2
name=$(mktemp -d /tmp/picasso-egl-XXXXXXXX) || exit 1
trap 'rm -f "$name/result"; rmdir "$name"' EXIT
export MESA_SHADER_CACHE_DISABLE=true
start=$(cut -d. -f1 /proc/uptime)
n=0
skip=0
frames=0
while [ "$n" -lt "$limit" ]; do
    [ ! -e /run/end-postcheck ] && [ ! -e /run/end-gpu-test ] || break
    now=$(cut -d. -f1 /proc/uptime)
    [ "$((now-start))" -le 4000 ] || break
    temp=$(cat /sys/class/thermal/thermal_zone*/temp 2>/dev/null | awk '/^[0-9]+$/ && $1>t {t=$1} END{print t+0}')
    charge=$(cat /sys/class/power_supply/pm7250b-battery/capacity 2>/dev/null || echo 0)
    avail=$(awk '/^MemAvailable:/{print int($2/1024)}' /proc/meminfo)
    [ "$charge" -gt 25 ] && [ "$temp" -gt 0 ] && [ "$temp" -lt 74000 ] || { echo 'Stop at device limit';exit 3; }
    if [ "$avail" -lt 1536 ] || [ "$temp" -ge 66000 ]; then
        skip=$((skip+1))
        echo "pause t=$now mem=$avail temperature=$temp"
        sleep 15
        continue
    fi
    case "$((n%4))" in
        0) count=32;; 1) count=128;; 2) count=192;; 3) count=96;;
    esac
    if ! timeout -k 1 6 /usr/local/bin/picasso-gpu-check "$count" >"$name/result" 2>&1 ||
       ! grep -q "^PASS: $count GPU frames, $((count*2)) verified pixel reads" "$name/result"; then
        cat "$name/result"; echo 'verification failed'; exit 4
    fi
    [ "$n" != 0 ] || head -1 "$name/result"
    frames=$((frames+count))
    n=$((n+1))
    echo "t=$now round=$n frames=$frames readbacks=$((frames*2)) temp_mC=$temp"
    [ "$n" = "$limit" ] || sleep 8
done
printf 'end elapsed=%ss rounds=%d pauses=%d frames=%d reads=%d\n' "$(($(cut -d. -f1 /proc/uptime)-start))" "$n" "$skip" "$frames" "$((frames*2))"
