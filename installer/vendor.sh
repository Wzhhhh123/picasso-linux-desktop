#!/bin/sh
# Inside the fresh runtime chroot before userdata is ever made writable.
# Read firmware only from the phone's own verified vendor slice.
set -eu
umask 022
/bin/sh /setup/check-firmware.sh
layout=$(/usr/local/sbin/picasso-lp)
set -- $layout
test "$#" = 4
mkdir /mnt/picasso-vendor
dev=$(losetup -r --find --show --offset "$(($1*512))" --sizelimit "$(($2*512))" /dev/sda33)
cleanup() {
    umount /mnt/picasso-vendor 2>/dev/null || :
    losetup -d "$dev" 2>/dev/null || :
    rmdir /mnt/picasso-vendor 2>/dev/null || :
}
trap cleanup EXIT
test "$(blockdev --getro "$dev")" = 1
test "$(blkid -s LABEL -o value "$dev")" = vendor
test "$(blkid -s TYPE -o value "$dev")" = ext4
mount -t ext4 -o ro,noload,nodev,nosuid,noexec "$dev" /mnt/picasso-vendor
base=/mnt/picasso-vendor/firmware
test -d "$base" && test ! -L "$base" || exit 1
dest=/lib/firmware/qcom
mkdir -p "$dest"
for file in a620_zap.elf a620_zap.b00 a620_zap.b01 a620_zap.b02 a620_zap.mdt a650_gmu.bin a630_sqe.fw; do
    test -f "$base/$file" && test ! -L "$base/$file" || exit 1
    test "$(stat -c %s "$base/$file")" -lt 1048576
    install -m644 "$base/$file" "$dest/$file"
done
cd "$dest"
sha256sum -c - <<'FIRMWARE'
3f66fb69f504995464fff9240c5c16d1f18467cc7d656969f8e087902fee8838  a620_zap.elf
ec9b9d5a67456384809624b14a00d15d36297e5f2e75728504cd872bc95e0947  a620_zap.b00
567db69308a867d37830a401f86d6e00fd1ae17243516dce40bae5f499de6664  a620_zap.b01
5a4de8ad881b57d64c3697b1078ce012fb47300d914a32c50522da762e2f2bd8  a620_zap.b02
0fbefcb9b7c7141bbbd619744d72ff0ccdfd901cd48acf74401d0dd164283045  a620_zap.mdt
df79fa8482fcc7587bb239b9c9e2b24bce4729893b990fe3f82b30da8175b01c  a650_gmu.bin
57eece0d8032b0ab2467d856c304ce22f502ae8d4b2f8169b9d1ca890ceb463c  a630_sqe.fw
7db957e3d06bfc14998b3cd6eb6e076206446f897bd1224f19b14c365e7d5013  a650_sqe.fw
FIRMWARE
cp a620_zap.elf a620_zap.mbn
cd /
test -s /mnt/picasso-vendor/etc/sensors/config/sm7250_bmi26x_0.json
echo 'Read-only vendor check passed'
