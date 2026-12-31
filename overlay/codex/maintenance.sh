#!/bin/sh
# Administrative maintenance of the ARM64 Ubuntu app runtime. Mounts exist
# only in this process's private namespace. Never bind the host root or home.
set -eu
test "$(id -u)" = 0
test "$(uname -m)" = aarch64
test -f /etc/picasso-root
r=/opt/picasso/ubuntu
test -f "$r/etc/os-release"
if [ "${1:-}" != --private ]; then
    exec unshare --mount --propagation private "$0" --private "$@"
fi
shift
umask 022
mount -t proc -o nosuid,nodev,noexec proc "$r/proc"
mount -t tmpfs -o nosuid,mode=755 tmpfs "$r/dev"
for f in null zero random urandom tty full; do
    touch "$r/dev/$f"
    mount --bind "/dev/$f" "$r/dev/$f"
done
mkdir -p "$r/dev/pts" "$r/dev/shm"
mount -t devpts -o newinstance,ptmxmode=0666,mode=620,gid=5 devpts "$r/dev/pts"
ln -s pts/ptmx "$r/dev/ptmx"
ln -s /proc/self/fd "$r/dev/fd"
ln -s /proc/self/fd/0 "$r/dev/stdin"
ln -s /proc/self/fd/1 "$r/dev/stdout"
ln -s /proc/self/fd/2 "$r/dev/stderr"
mount -t tmpfs -o mode=1777,nosuid,nodev tmpfs "$r/dev/shm"
mount -t tmpfs -o mode=755,nosuid,nodev tmpfs "$r/run"
test ! -L "$r/etc/resolv.conf"
mount --bind /etc/resolv.conf "$r/etc/resolv.conf"
mount -o remount,bind,ro "$r/etc/resolv.conf"
cd "$r"
exec chroot "$r" /usr/bin/env -i HOME=/root PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin TERM=dumb LANG=C.UTF-8 LC_ALL=C.UTF-8 DEBIAN_FRONTEND=noninteractive "$@"
