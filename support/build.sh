#!/bin/sh
# Unprivileged AArch64 Alpine build in a new temporary chroot, not on the PC.
set -eu
umask 022
test "$(id -u)" != 0 && test "$(uname -m)" = aarch64
cd /build
test ! -e out
mkdir out
gcc -O2 -Wall -o out/picasso-shell shell.c $(pkg-config --cflags --libs cairo x11 xtst) -lm
gcc -O2 -o wallpaper wallpaper.c $(pkg-config --cflags --libs cairo) -lm
./wallpaper out/sunrise.png
gcc -O2 -o out/picasso-gpu-check gpu-check.c -lEGL -lGLESv2
gcc -Os -s -o out/picasso-bootloader bootloader.c
tar xzf pd-mapper.tar.gz
make -C pd-mapper-34ae9570a7ab70850c84ba65bcc6994a73eabc79 -j3
install -m755 pd-mapper-*/pd-mapper out/pd-mapper
echo 'af5edd307dcfa52dc3a242d13b7cc756e90a71640caf332efbad960e21649ae4  iio.tar.gz' | sha256sum -c -
tar xzf iio.tar.gz
patch -d iio-sensor-proxy-3.9 -p1 <iio-early-claim.patch
meson setup iio-build iio-sensor-proxy-3.9 --buildtype=release -Dssc-support=enabled \
    -Dudevrulesdir=/usr/lib/udev/rules.d -Dsystemdsystemunitdir=/usr/lib/systemd/system
ninja -C iio-build -j3 src/iio-sensor-proxy
install -m755 iio-build/src/iio-sensor-proxy out/picasso-iio-proxy
strip out/picasso-shell out/picasso-gpu-check out/pd-mapper out/picasso-iio-proxy
echo 'Built desktop, GPU, PD and orientation helpers'
sh /build/modules.sh
sha256sum out/*
