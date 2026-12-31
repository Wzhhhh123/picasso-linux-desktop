#!/bin/bash
# Research only. No fastboot commands, no paired image and no phone access.
set -euo pipefail
test "$(id -u)" -ne 0 || { echo 'Use a normal Linux account.' >&2;exit 1; }
test "$(uname -sm)" = 'Linux x86_64'
umask 077
cd "$(dirname "$0")/.."
top=$PWD
case "$top" in *" "*) echo 'The Linux build needs a path without spaces.' >&2; exit 2;; esac
for cmd in python3 make patch tar gcc aarch64-linux-gnu-gcc flex bison bc xz; do
    command -v "$cmd" >/dev/null
done
jobs=${JOBS:-4}
[[ "$jobs" =~ ^[1-9][0-9]?$ ]]
work=$top/.local/research/r1
cache=$top/.local/cache
test ! -e "$work/linux-7.3.5" || { echo 'Keep or move your existing research build first.' >&2;exit 1; }
python3 -B tools/kernel-inputs.py
cd "$work"
tar xJf "$cache/linux-7.3.5.tar.xz"
tar xzf "$cache/patches.tar.gz" --strip-components=1 picasso-linux-11fe23fde1c57903c0395a119b8d0b91ade51a96/patches/linux
while IFS= read -r f || [ -n "$f" ];do
    case "$f" in ''|'#'*) continue ;; vendor/*.patch|picasso/*.patch) ;; *) exit 1 ;; esac
    patch -p1 --batch --forward -d linux-7.3.5 <"patches/linux/$f" >/dev/null
done <patches/linux/series
cd linux-7.3.5
patch -p1 --batch --forward <"$top/tools/kryo-silver.patch"
export ARCH=arm64 CROSS_COMPILE=aarch64-linux-gnu-
export KBUILD_BUILD_USER=picasso KBUILD_BUILD_HOST=builder KBUILD_BUILD_TIMESTAMP="2026-12-31 00:00:00 UTC"
export KBUILD_BUILD_VERSION=1
cp ../boot223.config .config
scripts/config --disable LOCALVERSION_AUTO --set-str LOCALVERSION "-picasso-r1" \
 --enable ARM64_ERRATUM_1286807 --enable ARM64_ERRATUM_2441007 \
 --disable HZ_1000 --enable HZ_250 --set-val NR_CPUS 8 \
 --enable BT_HIDP --enable UHID --enable ARM64_PSEUDO_NMI \
 --enable PREEMPT_DYNAMIC --disable PREEMPT --enable PREEMPT_LAZY \
 --disable BPF_JIT_DEFAULT_ON
sed -n 's/^config \(ARCH_[A-Z0-9_]*\)$/\1/p' arch/arm64/Kconfig.platforms >../families
test -s ../families
while IFS= read -r family; do
    case "$family" in ARCH_QCOM|ARCH_VEXPRESS) ;; *) scripts/config --disable "$family";; esac
done <../families
make -s olddefconfig
test "$(make -s kernelrelease)" = 7.3.5-picasso-r1
for f in ARCH_QCOM ARM64_ERRATUM_1286807 ARM64_ERRATUM_2441007 ARM64_WORKAROUND_REPEAT_TLBI_SYNC \
         PREEMPT_DYNAMIC PREEMPT_LAZY HZ_250 DRM_MSM DRM_MSM_DPU DRM_PANEL_XIAOMI_G7A_37_02_0A \
         BT_HIDP UHID EFI_STUB USB_CONFIGFS USB_CONFIGFS_NCM USB_CONFIGFS_ACM SCSI_UFS_QCOM \
         EXT4_FS ATH10K_SNOC BT_HCIUART_QCA USER_NS;do
    grep -qx "CONFIG_$f=y" .config || { echo "Missing $f";exit 1; }
done
diff -u ../boot223.config .config >../changes.diff || test $? = 1
nice -n 10 make -s -j"$jobs" Image qcom/sm7250-xiaomi-picasso.dtb
cp arch/arm64/boot/Image ../Image
cp arch/arm64/boot/dts/qcom/sm7250-xiaomi-picasso.dtb ../board.dtb
cp .config ../picasso.config
cd ..
sha256sum Image picasso.config board.dtb |tee SHA256SUMS
echo "Research files ready. Use bash tools/test-r1.sh from the project root for a VM check."
