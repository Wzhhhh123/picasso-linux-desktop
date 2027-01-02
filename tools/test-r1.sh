#!/bin/bash
# Boot only the separate research build, on QEMU virt without disks or networking.
set -euo pipefail
test "$(id -u)" -ne 0 || { echo 'Use a normal Linux account.' >&2; exit 1; }
test "$(uname -sm)" = 'Linux x86_64'
umask 077
cd "$(dirname "$0")/.."
for command in qemu-system-aarch64 cpio gzip fdtput timeout aarch64-linux-gnu-gcc;do command -v "$command" >/dev/null;done
revision=${1:-r1}
case "$revision" in r1|r3) ;; *) exit 2 ;; esac
test -s ".local/research/$revision/Image"
python3 -B tools/kernel-inputs.py --revision "$revision" --ram
top=$PWD
cd ".local/research/$revision"
sha256sum -c SHA256SUMS
test ! -L vm
mkdir -p vm
printf '7.3.5-picasso-%s\n' "$revision" >vm/expected-release
if test "$revision" = r3; then
    test -s qcom-wdt.ko
    cp qcom-wdt.ko vm/
fi
aarch64-linux-gnu-gcc -static -Os -Wall -Wextra -Werror -o vm/uhid-check "$top/tools/uhid-check.c"
cat >vm/selftest <<'CHECK'
#!/bin/sh
set -eu
export PATH=/usr/bin:/bin:/sbin:/usr/sbin
mount -t proc proc /proc
mount -t sysfs sysfs /sys
mount -t devtmpfs devtmpfs /dev
test "$(tr -d '\000' </sys/firmware/devicetree/base/model)" = linux,dummy-virt
test ! -b /dev/sda && test ! -b /dev/vda || exit 1
trap 'echo "FAIL: VM test did not complete"; poweroff -f' EXIT
echo "BOOTED: $(uname -srmp)"
test "$(uname -r)" = "$(cat /expected-release)"
test "$(uname -m)" = aarch64
test "$(cat /sys/devices/system/cpu/online)" = 0-7
test -r /proc/config.gz
test -c /dev/uhid
test -d /sys/module/hidp
/uhid-check
if [ "$(uname -r)" = 7.3.5-picasso-r3 ];then
    test -c /dev/fuse
    test -c /dev/uinput
    test ! -e /dev/watchdog0
    zcat /proc/config.gz | grep -qx 'CONFIG_WATCHDOG_SYSFS=y'
    insmod /qcom-wdt.ko
    test -d /sys/module/qcom_wdt
    test ! -e /dev/watchdog0
    rmmod qcom_wdt
    test ! -d /sys/module/qcom_wdt
    echo 'R3 OK: FUSE, uinput, watchdog module load and unload (no hardware)'
fi
for f in /storage.sh /init /serial.sh /sshd.sh /usb.sh;do sh -n "$f"; done
ip link set lo up
ip -6 address replace fe80::7250/64 dev lo
dropbearkey -t ed25519 -f /etc/dropbear/host >/dev/null
dropbear -F -E -s -j -k -l lo -r /etc/dropbear/host -p 22 -P /run/dropbear-usb.pid >/run/ssh.log 2>&1 &
server=$!
sleep 2
kill -0 "$server"
test -s /run/dropbear-usb.pid
for i in $(seq 1 8); do
    (
        for n in 1 2 3 4;do
            dd if=/dev/zero bs=128K count=12 2>/dev/null |gzip|gunzip|wc -c >"/run/t$i"
            test "$(cat "/run/t$i")" -eq 1572864 || exit 1
        done
        echo ok >"/run/ok$i"
    ) &
done
for n in $(seq 1 100);do
    [ "$(ls /run/ok* 2>/dev/null|wc -l)" -lt 8 ] || break
    sleep 1
done
test "$(ls /run/ok*|wc -l)" = 8
test "$(cat /sys/kernel/rcu_stall_count)" = 0
kill "$server"
trap - EXIT
echo "PASS: ARM64, 8 CPUs, UHID, HIDP, IPv6, loopback Dropbear, gzip, RCU"
poweroff -f
CHECK
chmod +x vm/selftest
cp vm.cpio vm/check.cpio
(cd vm; {
    printf 'selftest\nuhid-check\nexpected-release\n'
    if test "$revision" = r3; then printf 'qcom-wdt.ko\n'; fi
} |cpio -o --quiet -H newc) >>vm/check.cpio
gzip -n -c vm/check.cpio >vm/check.gz

# The board-specific printk patch mirrors records to this fixed RAM region.
# QEMU needs a corresponding mapping and reservation. Its virt board has no
# SM7250 TLMM registers. Skip these two physical-device initcalls only in QEMU.
qemu-system-aarch64 -machine virt,gic-version=3,dumpdtb=vm/virt.dtb -cpu cortex-a76 -smp 8 -m 3072M \
    -nic none -nodefaults -nographic -monitor none -serial stdio
fdtput -cp vm/virt.dtb /reserved-memory/ramlog@f3f00000
fdtput -t x vm/virt.dtb /reserved-memory '#address-cells' 2
fdtput -t x vm/virt.dtb /reserved-memory '#size-cells' 2
fdtput vm/virt.dtb /reserved-memory ranges
fdtput -t x vm/virt.dtb /reserved-memory/ramlog@f3f00000 reg 0 f3f00000 0 100000
cmdline='console=ttyAMA0 rdinit=/selftest initcall_blacklist=picasso_pinmux_init,tlmm_probe_addr panic=2'
if ! timeout 240 qemu-system-aarch64 -machine virt,gic-version=3 -cpu cortex-a76 -smp 8 -m 3072M \
    -dtb vm/virt.dtb -nic none -nodefaults -nographic -monitor none -serial stdio -no-reboot \
    -kernel Image -initrd vm/check.gz -append "$cmdline" >vm/serial.log 2>&1; then
    tail -20 vm/serial.log
    exit 1
fi
grep -E 'BOOTED:|PASS:|FAIL:|UHID OK:|R3 OK:|self-test failed|Kernel panic|failed to execute' vm/serial.log || :
if test "$revision" = r3; then grep -q '^R3 OK:' vm/serial.log; fi
grep -q '^UHID OK:' vm/serial.log
grep -q '^PASS:' vm/serial.log
grep -q 'reboot: Power down' vm/serial.log
echo 'QEMU test completed. Phone peripherals are outside this test.'
