#!/bin/sh
# Compare the actual decoded pixels. A codec listed by ffmpeg is insufficient.
set -eu
umask 077
d=$(mktemp -d /dev/shm/picasso-video-XXXXXXXX)
trap 'rm -f "$d"/test.h264 "$d"/h264*; rmdir "$d"' EXIT
export LC_ALL=C
grep -sxq 'qcom-venus-decoder' /sys/class/video4linux/video*/name
timeout 20 ffmpeg -nostdin -hide_banner -v error -f lavfi -i testsrc2=size=1280x720:rate=30 \
    -frames:v 60 -an -pix_fmt yuv420p -c:v libx264 -threads 2 -preset ultrafast \
    -tune zerolatency -f h264 "$d/test.h264"
for decoder in h264 h264_v4l2m2m; do
    timeout 20 ffmpeg -nostdin -hide_banner -v info -c:v "$decoder" -threads 2 -i "$d/test.h264" \
        -an -fps_mode passthrough -c:v rawvideo -pix_fmt yuv420p -threads 1 \
        -f framemd5 "$d/$decoder.rawlist" 2>"$d/$decoder.log" || {
        tail -18 "$d/$decoder.log" >&2
        exit 1
    }
    awk -F, '/^0,/ {gsub(" ","",$NF); print $NF}' "$d/$decoder.rawlist" >"$d/$decoder.pixels"
    printf '%s complete frames: %s\n' "$decoder" "$(wc -l <"$d/$decoder.pixels")"
    test "$(wc -l <"$d/$decoder.pixels")" -eq 60 || { tail -15 "$d/$decoder.log"; exit 1; }
done
grep -iE 'Using device|driver .*venus|h264_v4l2m2m.*->' "$d/h264_v4l2m2m.log"
cmp "$d/h264.pixels" "$d/h264_v4l2m2m.pixels"
test "$(sort -u "$d/h264.pixels"|wc -l)" -gt 50
echo 'PASS 60 generated 1280x720 H.264 frames, software and hardware output identical'
