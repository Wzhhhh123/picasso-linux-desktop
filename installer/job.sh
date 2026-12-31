#!/bin/sh
# The only path to install.sh. Never accept a disk name, a command or a password in argv.
set -eu
umask 077
export PATH=/bin:/sbin:/usr/bin:/usr/sbin
test "$#" = 7
action=$1
shift
test -e /run/picasso-ram-only && test ! -e /etc/ufs-binding && test ! -e /etc/picasso-root || exit 1
test "$(cat /etc/picasso-install)" = "$1"
test "$(cat /proc/sys/kernel/random/boot_id)" = "$2"
test "$6" = "erase-userdata-$4"
test -f /run/desktop-ready
job=/run/picasso-job
case "$action" in
    start)
        test ! -e /run/install-started
        test ! -e /run/install-complete
        # Do not start on a truncated SSH request. Neither line is saved in a file.
        IFS= read -r rootline
        IFS= read -r userline
        case "$rootline" in root:?*) ;; *) exit 1 ;; esac
        case "$userline" in picasso:?*) ;; *) exit 1 ;; esac
        test -x /run/picasso-build/root/usr/sbin/chpasswd || test -x /run/picasso-build/root/sbin/chpasswd
        mkdir -m700 "$job"
        echo working >"$job/state"
        # The pipe ends inside the new session. All terminal descriptors are closed.
        (
            trap '' HUP
            printf '%s\n' "$rootline" "$userline" | setsid /bin/sh /run/job.sh worker "$@"
        ) </dev/null >"$job/log" 2>&1 &
        unset rootline userline
        echo started
        ;;
    worker)
        test -d "$job" && test "$(cat "$job/state")" = working || exit 1
        echo "$$" >"$job/pid"
        if sh /run/install.sh "$@" && test "$(cat /run/install-complete)" = "$4"; then
            echo complete >"$job/next"
        else
            echo failed >"$job/next"
        fi
        mv "$job/next" "$job/state"
        ;;
    *) exit 2 ;;
esac
