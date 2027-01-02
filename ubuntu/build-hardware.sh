#!/bin/bash
# Build against an arm64 Ubuntu sysroot, never the host's shared libraries.
set -euo pipefail
umask 022
test "$(id -u)" != 0
test "$(uname -m)" = x86_64
src=$(realpath "$(dirname "$0")/..")
sys=$(realpath "$1")
cache=$(realpath "$2")
out=$(realpath -m "$3")
test -f "$sys/usr/lib/aarch64-linux-gnu/pkgconfig/qmi-glib.pc"
test -f "$src/support/iio-early-claim.patch"
for path in "$sys" "$out"; do [[ "$path" =~ ^/[A-Za-z0-9_./-]+$ ]] || exit 2; done
test "$sys" != /
test ! -e "$out"
mkdir "$out"
cd "$out"
mkdir hw
(cd "$cache"; awk '{print $1 "  " $2}' "$src/ubuntu/sources.txt" | sha256sum -c -)
while read -r sum file url; do
    [[ "$file" = *.tgz ]] || continue
    d=${file%.tgz}
    mkdir "$d"
    tar --extract --gzip --file "$cache/$file" --no-same-owner --no-same-permissions --strip-components=1 --directory "$d"
done <"$src/ubuntu/sources.txt"
python3 -m zipfile -e "$cache/meson.whl" meson
cat > meson/meson.py <<'PY'
from mesonbuild.mesonmain import main
raise SystemExit(main())
PY
m="$out/meson/meson.py"
export PATH=/usr/bin:/bin
export LC_ALL=C.UTF-8
export QEMU_LD_PREFIX="$sys"
export PKG_CONFIG_SYSROOT_DIR="$sys"
lib=/usr/lib/aarch64-linux-gnu
export PKG_CONFIG_LIBDIR="$sys/usr/local/lib/pkgconfig:$sys$lib/pkgconfig:$sys/usr/share/pkgconfig"
export PKG_CONFIG_PATH=
export CC=aarch64-linux-gnu-gcc
export CFLAGS="--sysroot=$sys -O2 -fstack-protector-strong -D_FORTIFY_SOURCE=2 -I$sys/usr/local/include"
export LDFLAGS="--sysroot=$sys -L$sys/usr/local/lib -L$sys$lib -Wl,-rpath-link,$sys$lib -Wl,-z,relro,-z,now"
cat >cross.ini <<INI
[binaries]
c = 'aarch64-linux-gnu-gcc'
ar = 'aarch64-linux-gnu-ar'
strip = 'aarch64-linux-gnu-strip'
pkg-config = 'pkg-config'
[properties]
sys_root = '$sys'
pkg_config_libdir = ['$sys/usr/local/lib/pkgconfig','$sys$lib/pkgconfig','$sys/usr/share/pkgconfig']
needs_exe_wrapper = true
[built-in options]
c_args = ['--sysroot=$sys','-I$sys/usr/local/include','-fstack-protector-strong']
c_link_args = ['--sysroot=$sys','-L$sys/usr/local/lib','-L$sys$lib','-Wl,-rpath-link,$sys$lib','-Wl,-z,relro,-z,now']
[host_machine]
system = 'linux'
cpu_family = 'aarch64'
cpu = 'armv8'
endian = 'little'
INI
meson_setup() {
    local name=$1
    shift
    python3 "$m" setup --wrap-mode=nodownload --cross-file="$out/cross.ini" --prefix=/usr/local \
        --libdir=lib --buildtype=release "build-$name" "$name" "$@"
}
compile() { ninja -j 4 -C "build-$1" "${@:2}"; }
# Use a private copy of libqrtr for the three matching peripheral daemons.
meson_setup qrtr -Dsystemd-service=disabled -Dqrtr-ns=disabled
compile qrtr
DESTDIR="$sys" python3 "$m" install --no-rebuild -C build-qrtr
cp -L "$sys/usr/local/lib/libqrtr.so.1" hw/libqrtr.so.1
cp "$sys/usr/local/bin/qrtr-lookup" hw/
make -C rmtfs -j3 rmtfs
make -C pd -j3 pd-mapper
cp rmtfs/rmtfs pd/pd-mapper hw/
meson_setup tqftpserv
compile tqftpserv tqftpserv
cp build-tqftpserv/tqftpserv hw/
meson_setup hex
compile hex hexagonrpcd/hexagonrpcd
cp build-hex/hexagonrpcd/hexagonrpcd hw/
cp -L build-hex/libhexagonrpc/libhexagonrpc.so.0.4 hw/
# This cross build never installs or runs the Python mock server or target tests.
sed -i "/^subdir('mocking')/d; /^subdir('tests')/d" ssc-off/meson.build
meson_setup ssc-off
compile ssc-off
DESTDIR="$sys" python3 "$m" install --no-rebuild -C build-ssc-off
cp -L "$sys/usr/local/lib/libssc.so.2" hw/libssc.so.2
patch -p1 -d iio <"$src/support/iio-early-claim.patch"
meson_setup iio -Dssc-support=enabled -Dudevrulesdir=/usr/lib/udev/rules.d -Dsystemdsystemunitdir=/usr/lib/systemd/system
compile iio src/iio-sensor-proxy
cp build-iio/src/iio-sensor-proxy hw/picasso-iio-proxy
$CC $CFLAGS $LDFLAGS "$src/support/gpu-check.c" -o hw/picasso-gpu-check -lEGL -lGLESv2
$CC $CFLAGS $LDFLAGS "$src/support/bootloader.c" -o hw/picasso-bootloader
for f in hw/*; do
    aarch64-linux-gnu-strip --strip-unneeded "$f"
    patchelf --set-rpath '$ORIGIN' "$f"
    test "$(patchelf --print-rpath "$f")" = '$ORIGIN'
    aarch64-linux-gnu-readelf -h "$f" | grep -q 'Machine:.*AArch64'
done
sha256sum hw/* >hardware.sha256
cat hardware.sha256
