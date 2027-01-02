#!/bin/bash
# A small, independent tar and zstd chroot. Use the same libraries as the
# never-booted rootfs. No host files and no dynamic library search on the PC.
set -euo pipefail
umask 077
test "$(id -u)" = 0
root=$(realpath -e "$1")
out=$(realpath -m "$2")
test "$root" != /
case "$out/" in "$root/"*) exit 2;; esac
test -s "$root/etc/picasso-ubuntu"
test ! -e "$root/etc/picasso-install"
test ! -e "$root/etc/picasso-root"
test ! -s "$root/etc/machine-id"
test ! -e "$out" && test ! -L "$out"
test ! -e "$out.sha256" && test ! -L "$out.sha256"
mkdir -p "$(dirname "$out")"
files=(usr/bin/tar usr/bin/zstd lib/ld-linux-aarch64.so.1
       lib/aarch64-linux-gnu/{libacl.so.1,libselinux.so.1,libpcre2-8.so.0,libc.so.6,libz.so.1,liblzma.so.5,liblz4.so.1})
for f in "${files[@]}";do
    test -f "$root/$f"
    case "$(realpath -e "$root/$f")" in "$root"/usr/*) ;; *) exit 1;; esac
    LC_ALL=C readelf -h "$root/$f" | grep -qE 'Machine: +AArch64$'
done
tmp=$(mktemp "$out.XXXXXXXX")
trap 'rm -f "$tmp"' EXIT
tar --format=ustar --no-recursion --dereference --hard-dereference --numeric-owner \
    --owner=0 --group=0 --mtime=@0 -C "$root" -cf - "${files[@]}" | gzip -n -9 >"$tmp"
gzip -t "$tmp"
mv -T "$tmp" "$out"
trap - EXIT
(cd "$(dirname "$out")"; sha256sum "$(basename "$out")") >"$out.sha256"
cat "$out.sha256"
