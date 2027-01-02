#!/bin/sh
# Run after support/modules.sh in the same unprivileged arm64 build.
# This does not modify the boot223 Image, DTB or kernel configuration.
set -eu
test "$(id -u)" != 0
release=7.3.5-00001-gfdb38e3cdc12-dirty
export ARCH=arm64 LOCALVERSION=${release#7.3.5}
export KBUILD_BUILD_USER=picasso KBUILD_BUILD_HOST=local
cd /build/linux-7.3.5
test "$(cat include/config/kernel.release)" = "$release"
grep -Fqx '# CONFIG_MODVERSIONS is not set' .config
grep -Fqx 'CONFIG_FUSE_FS=m' .config
grep -Fqx 'CONFIG_WATCHDOG_CORE=y' .config
sha256sum -c - <<'SUMS'
7054fc24b589d69e402d67f67b2e2af015fbab7eb1add36306ccb38834e1f287  ../running.config
ae514edc824eb09e1d9a2e2d36051a481d09666798a5adf86c55767e48c25ebc  drivers/watchdog/qcom-wdt.c
b256f2504c308d4944af6e7c562682a8ddbba82bebd6155827a41a0d96830368  drivers/input/misc/uinput.c
SUMS
dir=/build/noble-modules
mkdir -p "$dir"
cp drivers/watchdog/qcom-wdt.c drivers/input/misc/uinput.c "$dir"
printf '%s\n' 'obj-m := qcom-wdt.o uinput.o' 'ccflags-y += -I$(srctree)/drivers/input/misc' >"$dir/Makefile"
make -s -j3 KBUILD_MODPOST_WARN=1 M="$dir" modules
make -s -j3 KBUILD_MODPOST_WARN=1 M=fs/fuse modules
strip --strip-debug -o ../out/fuse.ko fs/fuse/fuse.ko
for k in qcom-wdt uinput; do
    strip --strip-debug -o "../out/$k.ko" "$dir/$k.ko"
done
cd ../out
for k in hidp uhid qcom-wdt uinput fuse; do
    readelf -p .modinfo "$k.ko" | grep -F "vermagic=$release "
    nm -u "$k.ko" | awk '{print $NF}' | sort -u >"$k.required"
    test -s "$k.required"
    sha256sum "$k.ko"
done
