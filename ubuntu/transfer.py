"""Resume a verified archive transfer to a root-only path on the existing OS."""
from pathlib import Path
import re
import hashlib
import time

INCOMING = "/var/lib/picasso/noble-incoming"
CHECK = r"""set -eu
umask 077
test "$(id -u)" = 0
test "$(uname -r)" = 7.3.5-00001-gfdb38e3cdc12-dirty
test "$(cat /sys/devices/soc0/soc_id)" = 400
test "$(tr -d '\000' </sys/firmware/devicetree/base/model)" = 'Xiaomi Redmi K30 5G'
test "$(blockdev --getsize64 /dev/sda34)" = 114936492032
grep -qx 'PARTNAME=userdata' /sys/class/block/sda34/uevent
grep -q '^/dev/sda34 / ext4 rw,' /proc/mounts
test "$(cat /etc/picasso-root)" = "picasso-ufs-$(blkid -s UUID -o value /dev/sda34)"
test ! -e /run/stopping
test "$(stat -c %u /var/lib/picasso)" = 0
test ! -L /var/lib/picasso
cd /var/lib/picasso
mkdir -pm700 noble-incoming
test ! -L noble-incoming
test "$(stat -c %u:%a noble-incoming)" = 0:700
cd noble-incoming
test "$(pwd -P)" = /var/lib/picasso/noble-incoming
"""


def upload(remote, path, expected, target, *, guard=""):
    path = Path(path)
    if (target not in ("root.tar.zst", "codex.deb", "cc.AppImage", "at-spi2-core.deb",
                       "desktop-update.json", "desktop-support.tar") or
            not re.fullmatch("[0-9a-f]{64}", expected) or path.is_symlink() or not path.is_file()):
        raise ValueError("Invalid transfer")
    size = path.stat().st_size
    if size <= 0 or size > 5*1024**3:
        raise ValueError("Unexpected file size")
    checksum = hashlib.sha256()
    with path.open("rb") as src:
        for buf in iter(lambda: src.read(1024*1024), b""):
            checksum.update(buf)
    if checksum.hexdigest() != expected:
        raise ValueError("Local SHA-256 mismatch")
    tmp = f"{target}.{expected}.part"
    command = CHECK + guard + "\n" + f"""test ! -L {target}
test ! -L {tmp}
test ! -e {tmp} || test -f {tmp}
test ! -e {target} || test -f {target}
"""
    if remote.text(command + f"if test -f {target}; then sha256sum {target}; fi", timeout=200).split()[:1] == [expected]:
        print("Already verified", target, flush=True)
        return
    start = int(remote.text(command + f"if test -f {tmp}; then stat -c %s {tmp}; else echo 0; fi"))
    if not 0 <= start <= size:
        raise ValueError("Bad remote transfer length")
    if start:
        h = hashlib.sha256()
        with path.open("rb") as src:
            remaining = start
            while remaining:
                chunk = src.read(min(remaining, 1024*1024))
                if not chunk:
                    raise RuntimeError("Source changed")
                h.update(chunk)
                remaining -= len(chunk)
        if remote.text(command + f"sha256sum {tmp}", timeout=200).split()[0] != h.hexdigest():
            raise RuntimeError("Partial transfer hash mismatch. Stop and inspect the staging file.")
    if start < size:
        free = int(remote.text(command + "df -Pk . | awk 'END{print $4}'")) * 1024
        if free < size-start+8*1024**3:
            raise RuntimeError("Insufficient space on userdata")
        print(f"Sending {target}, {start:,} of {size:,} bytes already present", flush=True)
        t0 = time.monotonic()
        write = command + f"""exec 9>transfer.lock
flock -n 9
touch {tmp}
test "$(stat -c %s {tmp})" = {start}
cat >>{tmp}
test "$(stat -c %s {tmp})" = {size}
"""
        with path.open("rb") as src:
            src.seek(start)
            remote.call(write, source=src, timeout=2700)
        print(f"Transfer took {time.monotonic()-t0:.1f}s, verifying SHA-256", flush=True)
    verified = remote.text(command + f"""exec 9>transfer.lock
flock -n 9
echo '{expected}  {tmp}' | sha256sum -c - >/dev/null
mv -T {tmp} {target}
sync
echo OK
""", timeout=300)
    if verified != "OK":
        raise RuntimeError("No commit receipt")
    print("Verified", target, size, expected, flush=True)
