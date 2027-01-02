#!/bin/bash
# SPDX-License-Identifier: GPL-2.0-only
# Rebuild with only linux-7.3.5.tar.xz and the extracted r3 source kit.
# No USB, phone, network, administrator access or vendor firmware is needed.
set -euo pipefail
umask 077
test "$(id -u)" != 0
test "$(uname -sm)" = "Linux x86_64"
test "$#" = 3 || { echo "Usage: bash $0 KIT LINUX_TAR_XZ NEW_BUILD_DIR" >&2;exit 2; }
kit=$(realpath -e -- "$1")
archive=$(realpath -e -- "$2")
out=$(realpath -m -- "$3")
test -d "$kit" && test -s "$kit/INPUTS.sha256"
test -f "$archive"
[[ "$out" =~ ^/[A-Za-z0-9_./+-]+$ ]]
test ! -e "$out" && test ! -L "$out"
jobs=${JOBS:-4}
[[ "$jobs" =~ ^[1-9][0-9]?$ ]]
for cmd in python3 patch make flex bison bc xz gcc aarch64-linux-gnu-gcc aarch64-linux-gnu-strip sha256sum;do
    command -v "$cmd" >/dev/null
done
(cd "$kit" && sha256sum --quiet -c INPUTS.sha256)
test "$(sha256sum "$archive" | cut -d' ' -f1)" = 8f293f83d54f0b7b9be56863ebc5e4ea79d73e530b4ae55c572be97ef39f0990
test "$(sha256sum "$kit/picasso.config" | cut -d' ' -f1)" = e6656b74d321616b45d9598af482f4704c358d84fa8a3d413cf61085ada87b4d
mkdir -- "$out"
cd "$out"
tar -xJf "$archive" --no-same-owner
cd linux-7.3.5
apply_board() {
    local name
    while IFS= read -r name || test -n "$name";do
        case "$name" in ''|'#'*) continue ;; esac
        [[ "$name" =~ ^(vendor|picasso)/[a-zA-Z0-9_.-]+\.patch$ ]]
        patch -p1 --batch --forward <"$kit/patches/linux/$name" >/dev/null
    done <"$kit/patches/linux/series"
}
apply_board
patch -p1 --batch --forward <"$kit/tools/kryo-silver.patch"
patch -p1 --batch --forward <"$kit/tools/nvt-fifo.patch"
echo '0721eef7b778cfed2076944e6df1ab7695f05d5262da662934b8f065008eee8f  drivers/input/touchscreen/picasso-nvt-vendor.c' | sha256sum -c -
python3 -IB "$kit/tools/test-nvt.py" --tree "$PWD"
export ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu-
export KBUILD_BUILD_USER=picasso KBUILD_BUILD_HOST=builder KBUILD_BUILD_VERSION=1
export KBUILD_BUILD_TIMESTAMP="2026-12-31 00:00:00 UTC"
cp "$kit/picasso.config" .config
make -s olddefconfig
test "$(make -s kernelrelease)" = 7.3.5-picasso-r3
cmp -s .config "$kit/picasso.config" || echo 'Compiler or config changed. Expect a different checksum.' >&2
nice -n 10 make -s -j"$jobs" Image qcom/sm7250-xiaomi-picasso.dtb
nice -n 10 make -s -j"$jobs" drivers/watchdog/qcom-wdt.ko
aarch64-linux-gnu-strip --strip-debug -o ../qcom-wdt.ko drivers/watchdog/qcom-wdt.ko
cp arch/arm64/boot/Image ../Image
cp arch/arm64/boot/dts/qcom/sm7250-xiaomi-picasso.dtb ../board.dtb
cp .config ../picasso.config
cp modules.builtin modules.builtin.modinfo ../
cd ..
sha256sum Image picasso.config board.dtb qcom-wdt.ko modules.builtin modules.builtin.modinfo | tee SHA256SUMS
sha256sum -c "$kit/OUTPUTS.sha256" || {
    echo "Output differs from the published build. Keep it separate from the installer." >&2
    exit 1
}
echo 'All six build products matched. Image is a kernel, not a fastboot image.'
