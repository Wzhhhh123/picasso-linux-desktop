#!/bin/sh
# RAM assembly. This script has no mkfs, partition writes or reboot action.
set -eu
umask 022
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
test -f /run/picasso-ram-only
test ! -e /etc/ufs-binding
test ! -f /etc/picasso-root
test "$(cat /etc/picasso-install)" = "$1"
test "$(cat /proc/sys/kernel/random/boot_id)" = "$2"
phase=$3
action=$4
case "$phase" in sdk|desktop) ;; *) exit 2 ;; esac
W=/run/picasso-build
R=$W/root
exec 9>/run/picasso-assembly.lock
flock -n 9
. /storage.sh
check_layout
test "$(cat /sys/kernel/rcu_stall_count)" = 0
test ! -f /run/install-started
test "$(awk '/^MemTotal:/ {print $2}' /proc/meminfo)" -ge 6600000
mounted() { grep -q "^tmpfs $W tmpfs " /proc/mounts; }
if [ "$action" = new ]; then
    test ! -e /run/desktop-ready
    if [ "$phase" = sdk ]; then
        test ! -e /run/built
        test "$(awk '/^MemAvailable:/{print $2}' /proc/meminfo)" -gt 5450000
        check_energy
        sh /run/tune.sh boot
    else
        test -d /run/built
    fi
    test ! -e "$W"
    mkdir -m700 "$W"
    mount -t tmpfs -o size=5056m,mode=700 tmpfs "$W"
    mounted
    printf '%s\n' "$phase" >"$W/phase"
    mkdir -m755 "$R" "$W/repo"
    exit 0
fi
mounted
test "$(cat "$W/phase")" = "$phase"
cd "$W"
case "$action" in
    open)
        test ! -e "$R/bin"
        tar xf source.tar
        rm source.tar
        echo 'ec3045bc27d4fdb0a6f4405f7f8a71058477832225c03f853f062e949d442964  alpine.tar.gz' |sha256sum -c - >&2
        tar xzf alpine.tar.gz -C "$R"
        tar xf index.tar -C repo
        rm index.tar alpine.tar.gz
        test -x "$R/sbin/apk"
        mkdir -p "$R/repo" "$R/dev" "$R/proc"
        mount -o bind "$W/repo" "$R/repo"
        mount -t tmpfs -o mode=755,nosuid,size=16m tmpfs "$R/dev"
        mkdir -p "$R/dev/pts" "$R/dev/shm"
        for pair in null:3 zero:5 random:8 urandom:9; do
            mknod -m666 "$R/dev/${pair%:*}" c 1 "${pair#*:}"
        done
        mknod -m666 "$R/dev/tty" c 5 0
        ln -s /proc/self/fd "$R/dev/fd"
        ln -s /proc/self/fd/0 "$R/dev/stdin"
        ln -s /proc/self/fd/1 "$R/dev/stdout"
        ln -s /proc/self/fd/2 "$R/dev/stderr"
        mount -t proc -o ro,nosuid,nodev,noexec proc "$R/proc"
        printf '/repo/main\n/repo/community\n' >"$R/etc/apk/repositories"
        chroot "$R" /sbin/apk --no-network add --simulate $(cat packages.txt) >plan
        cat plan
        ;;
    unpack)
        test -s plan
        test ! -e packages-installed
        tar xf batch.tar -C repo
        rm batch.tar
        ;;
    packages)
        test -s plan
        test ! -e packages-installed
        # Signed repositories only. Fail on dependency, signature or trigger errors.
        if ! chroot "$R" /sbin/apk --no-network add $(cat packages.txt) >apk.log 2>&1; then
            tail -16 apk.log >&2
            exit 1
        fi
        tail -1 apk.log
        umount "$R/repo"
        rmdir "$R/repo"
        touch packages-installed
        ;;
    compile)
        test "$phase" = sdk
        test -e packages-installed
        test ! -e /run/built
        test ! -e "$R/build"
        test -r /proc/config.gz
        zcat /proc/config.gz >build/running.config
        mv build "$R/build"
        chroot "$R" adduser -D -u 1234 -s /bin/ash sdk
        chown -R 1234:1234 "$R/build"
        if ! nice -n 8 chroot "$R" su -s /bin/sh sdk -c 'sh /build/build.sh' >/run/build.log 2>&1; then
            tail -16 /run/build.log >&2
            exit 1
        fi
        test -s "$R/build/out/hidp.required"
        test -s "$R/build/out/uhid.required"
        cat "$R/build/out/"*.required >symbols
        awk 'NR==FNR {want[$1]=1;next}
             $3 ~ /^__ksymtab_/ {sub(/^__ksymtab_/,"",$3);delete want[$3]}
             END {for (s in want) {print "Missing export",s;bad=1} exit bad+0}' symbols /proc/kallsyms
        mkdir -m700 /run/built
        for f in hidp.ko uhid.ko pd-mapper picasso-bootloader picasso-gpu-check picasso-shell picasso-iio-proxy sunrise.png; do
            test -f "$R/build/out/$f" && test ! -L "$R/build/out/$f" || exit 1
            cp "$R/build/out/$f" "/run/built/$f"
        done
        chmod 755 /run/built/picasso-bootloader
        umount "$R/proc"
        umount "$R/dev"
        cd /
        umount "$W"
        rmdir "$W"
        echo 'Native build and kernel export checks passed'
        ;;
    configure)
        test "$phase" = desktop
        test -e packages-installed
        test -d /run/built
        test ! -e "$R/setup"
        test ! -e /run/desktop-ready
        test "$(cat /etc/picasso-install)" = "$1"
        now=$5
        case "$now" in *[!0-9]*|'') exit 2;; esac
        test "$now" -ge 1767225600
        test "$now" -lt 2147483647
        for rtc in /sys/class/rtc/rtc*; do
            if grep -qs '^rtc-pm8xxx' "$rtc/name"; then
                ticks=$(cat "$rtc/since_epoch")
                echo "$((now-ticks))" >setup/rtc-offset
                break
            fi
        done
        test -s setup/rtc-offset
        date -u -s "@$now" >/dev/null
        cp /root/.ssh/authorized_keys setup/authorized_keys
        cp /etc/picasso-install setup/installer-id
        cp -R /run/built setup/built
        touch setup/fresh-root
        mv setup "$R/setup"
        mkdir -p "$R/lib/firmware"
        cp -R firmware/. "$R/lib/firmware/"
        if ! chroot "$R" /bin/sh /setup/configure.sh >/run/configure.log 2>&1; then
            tail -12 /run/configure.log >&2
            exit 1
        fi
        # Hardware access is confined to the audited vendor firmware import.
        umount "$R/dev"
        mount -o bind /dev "$R/dev"
        mount -o bind /sys "$R/sys"
        if ! chroot "$R" /bin/sh /setup/vendor.sh >/run/vendor.log 2>&1; then
            tail -12 /run/vendor.log >&2
            exit 1
        fi
        umount "$R/sys"
        umount "$R/dev"
        umount "$R/proc"
        test "$(cat /sys/kernel/rcu_stall_count)" = 0
        cat "$R/setup/host.pub"
        touch /run/desktop-ready
        ;;
    *) exit 2 ;;
esac
