#!/bin/sh
# Build HIDP + UHID from the kernel.org tree and all patches from boot223.
set -eu
test "$(id -u)" != 0
cd /build
release=7.3.5-00001-gfdb38e3cdc12-dirty
test ! -e linux-7.3.5
sha256sum -c - <<'SUMS'
8f293f83d54f0b7b9be56863ebc5e4ea79d73e530b4ae55c572be97ef39f0990  linux-7.3.5.tar.xz
7054fc24b589d69e402d67f67b2e2af015fbab7eb1add36306ccb38834e1f287  running.config
19ab8eb0e276ce07fd656e1a54cf427412b5bfcafcb9f2d2f89a761564fd643c  patches.tar.gz
SUMS
tar -xzf patches.tar.gz --strip-components=1 \
    picasso-linux-11fe23fde1c57903c0395a119b8d0b91ade51a96/patches/linux
tar -xJf linux-7.3.5.tar.xz
while IFS= read -r f || [ -n "$f" ]; do
    case "$f" in ''|'#'*) continue ;; vendor/*.patch|picasso/*.patch) ;; *) exit 1 ;; esac
    echo "Applying $f"
    patch -p1 --batch --forward -d linux-7.3.5 <"patches/linux/$f" >/dev/null
done <patches/linux/series
export ARCH=arm64 LOCALVERSION=${release#7.3.5}
export KBUILD_BUILD_USER=picasso KBUILD_BUILD_HOST=local
cd linux-7.3.5
cp ../running.config .config
make -s olddefconfig
grep -qx 'CONFIG_BT_HIDP=m' .config
grep -qx 'CONFIG_HID=y' .config
grep -qx '# CONFIG_MODVERSIONS is not set' .config
test "$(make -s kernelrelease)" = "$release"
make -s -j3 modules_prepare
# modpost has no Module.symvers in a modules_prepare tree. Before installation
# compare all unresolved symbols against the live boot223 kernel exports.
make -s -j2 KBUILD_MODPOST_WARN=1 M=net/bluetooth/hidp modules
strip --strip-debug -o ../out/hidp.ko net/bluetooth/hidp/hidp.ko
echo '07eb905e156af79fec3bbda79110909114d1e288a107500f23de84a0c7f08cf7  drivers/hid/uhid.c'|sha256sum -c -
mkdir ../uhid-build
cp drivers/hid/uhid.c ../uhid-build/
echo 'obj-m := uhid.o' >../uhid-build/Makefile
make -s -j2 KBUILD_MODPOST_WARN=1 M=/build/uhid-build modules
strip --strip-debug -o ../out/uhid.ko ../uhid-build/uhid.ko
cd ..
for k in hidp uhid;do
    readelf -p .modinfo "out/$k.ko" |grep -F "vermagic=$release "
    nm -u "out/$k.ko" |awk '{print $NF}'|sort -u >"out/$k.required"
    test -s "out/$k.required"
done
