#!/usr/bin/python3 -I
"""Install a locally built Noble system next to the existing picasso root.

Run on the phone as root. No writes to block devices. No network operations.
All credentials stay on the same handset. This script never starts an app.
"""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import time
import subprocess as sp
import uuid

MODULES = ("hidp", "uhid", "qcom-wdt", "uinput", "fuse")
KERNEL = "7.3.5-00001-gfdb38e3cdc12-dirty"
STAGE = Path("/ubuntu-noble.stage")
DEST = Path("/ubuntu-noble")
INBOX = Path("/var/lib/picasso/noble-incoming")
ARCHIVE = INBOX / "root.tar.zst"
# Only the first offline image needs a delta. The original archive remains
# intact. An unrecognised local file must stop the *entire* update before writes.
FIRST_ARCHIVE = "c9999cef7e5bdcdac84214af0192e58bf3397842be5ebf5945314acab0c76be4"
UPDATE = {
    "lib/picasso-health": ("usr/local/sbin/picasso-health", 0o755,
        "7368ac4b22cf3a69a379afa31e332a15013cd7c3ca39973c11e4694ba16a4432"),
    "lib/picasso-watchdog": ("usr/local/sbin/picasso-watchdog", 0o755,
        "d1b4cd63a8fd87903fbc48447aff3f6b584b91504f7a3281342407436a2b10f6"),
    "lib/picasso-wifi-ssh": ("usr/local/sbin/picasso-wifi-ssh", 0o755,
        "276ec571ed8489b727ba7bc33188aa7c532b4e6c4cd5cd070a41a1af00ca4f2a"),
    "units/picasso-health.service": ("etc/systemd/system/picasso-health.service", 0o644,
        "97342d766393cc576d519c297b1c43cea18ff57f1dde70562a6d1426e1e6bbfd"),
    "units/picasso-watchdog.service": ("etc/systemd/system/picasso-watchdog.service", 0o644,
        "10788ddf3ff1b99fdbad70c808dd83f11347eaf3c7db54ffee458f1d3980f6eb"),
    "etc/gnome.defaults": ("etc/dconf/db/picasso.d/10-picasso", 0o644,
        "225af6f673db5d5f325c061f6d1c5767d2b825310ae0bd67d29d27ede7a949fc"),
    "checks/audio.py": ("usr/local/lib/picasso-checks/audio.py", 0o755,
        "31c86750ecc6fbc256e9b480f26002906b68fa7d993ab7dfc0c1b42a733509ab"),
    "checks/power.py": ("usr/local/lib/picasso-checks/power.py", 0o755, None),
    "checks/touch.py": ("usr/local/lib/picasso-checks/touch.py", 0o755, None),
    "checks/bluetooth.py": ("usr/local/lib/picasso-checks/bluetooth.py", 0o755, None),
    "checks/desktop.py": ("usr/local/lib/picasso-checks/desktop.py", 0o755, None),
    "checks/memory.py": ("usr/local/lib/picasso-checks/memory.py", 0o755, None),
    "checks/camera.py": ("usr/local/lib/picasso-checks/camera.py", 0o755,
        "5ee8ec57ff10b106cad524c903d65a98d9137618105f9cf3210f4dbed857961c"),
}
FIRMWARE = {
    "ath10k/WCN3990/hw1.0/firmware-5.bin": "fef6539e0127579536bc977be57a90d018b83f2931fedc3a8870fbe38d6c4127",
    "qcom/a620_zap.elf": "3f66fb69f504995464fff9240c5c16d1f18467cc7d656969f8e087902fee8838",
    "qcom/a620_zap.mbn": "3f66fb69f504995464fff9240c5c16d1f18467cc7d656969f8e087902fee8838",
    "qcom/a620_zap.b00": "ec9b9d5a67456384809624b14a00d15d36297e5f2e75728504cd872bc95e0947",
    "qcom/a620_zap.b01": "567db69308a867d37830a401f86d6e00fd1ae17243516dce40bae5f499de6664",
    "qcom/a620_zap.b02": "5a4de8ad881b57d64c3697b1078ce012fb47300d914a32c50522da762e2f2bd8",
    "qcom/a620_zap.mdt": "0fbefcb9b7c7141bbbd619744d72ff0ccdfd901cd48acf74401d0dd164283045",
    "qcom/a630_sqe.fw": "57eece0d8032b0ab2467d856c304ce22f502ae8d4b2f8169b9d1ca890ceb463c",
    "qcom/a650_gmu.bin": "df79fa8482fcc7587bb239b9c9e2b24bce4729893b990fe3f82b30da8175b01c",
    "qcom/a650_sqe.fw": "7db957e3d06bfc14998b3cd6eb6e076206446f897bd1224f19b14c365e7d5013",
}
TOUCH = {
    "01": "a428d4f87b90d6990396975c82773078fc43fde40a981507b63998513fe27912",
    "03": "ba2101484a3632f366a1a94e029b246ed12394c9f51ab59c75042ac286816ba8",
}


def need(ok, reason):
    if not ok:
        raise SystemExit(reason)


def out(*args):
    return sp.check_output(args, text=True, timeout=30).strip()


def digest(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024*1024), b""):
            h.update(block)
    return h.hexdigest()


def regular(file):
    return not file.is_symlink() and file.is_file() and file.stat().st_uid == 0


def replace_private(path, data, mode, gid=0):
    """Publish only a fully written root-owned file, including on a retry."""
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=".picasso-", delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fchown(f.fileno(), 0, gid)
            os.fchmod(f.fileno(), mode)
            os.fsync(f.fileno())
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def put(path, data, mode):
    need(path.resolve() == path and STAGE in path.parents, "Unexpected destination")
    path.parent.mkdir(parents=True, exist_ok=True)
    need(not path.exists() or regular(path), "Not a regular root file")
    replace_private(path, data, mode)


def duplicate(path, mode=0o600):
    src = Path("/") / path
    need(regular(src) and src.stat().st_size > 0, "Missing system file " + path)
    put(STAGE / path, src.read_bytes(), mode)


def preflight(install, expected, part):
    need(os.geteuid() == 0 and os.uname().release == KERNEL, "Wrong OS or privileges")
    need(Path("/sys/firmware/devicetree/base/model").read_bytes().rstrip(b"\0") == b"Xiaomi Redmi K30 5G",
         "Unexpected device")
    need(Path("/sys/devices/soc0/soc_id").read_text().strip() == "400", "Expected SM7250")
    need(Path("/etc/alpine-release").is_file() and not Path("/etc/picasso-ubuntu").exists(), "Start from Alpine")
    need(re.fullmatch("[0-9a-f]{32}", install) and Path("/etc/picasso-install").read_text().strip() == install,
         "Wrong installer")
    need(not DEST.exists() and not DEST.is_symlink(), "An Ubuntu install already exists. No changes made.")
    need(not Path("/run/stopping").exists(), "Shutdown in progress")
    need(re.search(r"^/dev/sda34 / ext4 rw,", Path("/proc/mounts").read_text(), re.M), "Unexpected root")
    info = Path("/sys/class/block/sda34/uevent").read_text().splitlines()
    need("PARTNAME=userdata" in info and "PARTUUID="+part in info and str(uuid.UUID(part)) == part,
         "Unexpected userdata")
    need(out("blockdev", "--getsize64", "/dev/sda34") == "114936492032", "Expected 128 GB layout")
    need(out("blkid", "-s", "UUID", "-o", "value", "/dev/sda34") == expected and
         str(uuid.UUID(expected)) == expected, "Wrong ext4 volume")
    need(Path("/etc/picasso-root").read_text().strip() == "picasso-ufs-"+expected, "Unexpected root marker")
    need(INBOX.resolve() == INBOX and INBOX.stat().st_uid == 0 and INBOX.stat().st_mode & 0o077 == 0,
         "Staging path must be private")
    storage_health()


def storage_health():
    need(Path("/sys/kernel/rcu_stall_count").read_text().strip() == "0", "Reboot before proceeding after an RCU stall")
    need(Path("/sys/fs/ext4/sda34/errors_count").read_text().strip() == "0", "Inspect ext4 errors before continuing")


def transfer_accounts():
    dest = STAGE / "etc/shadow"
    need(regular(dest), "Missing shadow")
    entries = {}
    for row in Path("/etc/shadow").read_text().splitlines():
        parts = row.split(":")
        if parts[0] in ("root", "picasso"):
            secret = parts[1]
            need(secret.startswith(("$6$", "$y$", "!", "*")), "Unsupported account format")
            entries[parts[0]] = secret
    need(len(entries) == 2, "Both existing accounts are required")
    rows = []
    pending = set(entries)
    for row in dest.read_text().splitlines():
        parts = row.split(":")
        if parts[0] in entries:
            parts[1] = entries[parts[0]]
            pending.remove(parts[0])
        rows.append(":".join(parts))
    need(not pending, "Missing Linux user")
    replace_private(dest, ("\n".join(rows)+"\n").encode(), 0o640, gid=dest.stat().st_gid)


def unpack():
    # Limit bursts on the SM7250 storage path and leave CPU time to the
    # kernel, SSH and watchdog. Do not modify UFS voltage or thermal policy.
    command = ["nice", "-n", "12", "tar", "--extract", "--warning=no-timestamp",
               "--same-owner", "--same-permissions", "--numeric-owner", "--acls", "--xattrs",
               "--xattrs-include=*", "--file", "-", "--directory", str(STAGE)]
    units = 0
    with sp.Popen(["nice", "-n", "12", "zstd", "-dqc", str(ARCHIVE)], stdout=sp.PIPE) as decoder:
        with sp.Popen(command, stdin=sp.PIPE) as tar:
            try:
                while True:
                    start = time.monotonic()
                    block = decoder.stdout.read(1024*1024)
                    if not block:
                        break
                    units += 1
                    tar.stdin.write(block)
                    if units % 64 == 0:
                        os.sync()
                        print("Extracted", units, "MiB", flush=True)
                        storage_health()
                    time.sleep(max(0, 0.09 - (time.monotonic() - start)))
            finally:
                decoder.stdout.close()
                tar.stdin.close()
            need(tar.wait(timeout=90) == 0, "tar failed")
        need(decoder.wait(timeout=30) == 0, "zstd failed")
    os.sync()


def stage(args):
    need(not STAGE.exists() and not STAGE.is_symlink(), "Stage exists, inspect it before retrying")
    need(shutil.disk_usage("/").free > 9*1024**3, "Not enough free space")
    need(regular(ARCHIVE) and digest(ARCHIVE) == args.sha256, "Archive checksum mismatch")
    STAGE.mkdir(mode=0o700)
    print("Unpacking on userdata", flush=True)
    unpack()
    # Previous Noble images can have Ubuntu's package-created socket links.
    for rel in ("ssh.service.requires/ssh.socket", "sockets.target.wants/ssh.socket"):
        file = STAGE/"etc/systemd/system"/rel
        if file.is_symlink():
            need(os.readlink(file) == "/usr/lib/systemd/system/ssh.socket", "Unexpected SSH socket link")
            file.unlink()
    need((STAGE/"etc/picasso-ubuntu").is_file() and not (STAGE/"etc/picasso-install").exists(),
         "Expected a fresh Ubuntu build")
    need("VERSION_CODENAME=noble" in (STAGE/"usr/lib/os-release").read_text().splitlines(), "Expected Noble")
    need((STAGE/"usr/sbin/init").readlink() == Path("../lib/systemd/systemd"), "No systemd")
    need((STAGE/"etc/machine-id").stat().st_size == 0, "Non-blank machine ID in archive")
    for path, mode in (("etc/picasso-install", 0o600), ("etc/picasso-root", 0o644), ("etc/picasso-rtc", 0o644),
                       ("etc/machine-id", 0o644), ("root/.ssh/authorized_keys", 0o600), ("etc/dropbear/host", 0o600),
                       ("etc/ssh/ssh_host_ed25519_key", 0o600), ("etc/ssh/ssh_host_ed25519_key.pub", 0o644)):
        duplicate(path, mode)
    (STAGE/"root/.ssh").chmod(0o700)
    transfer_accounts()
    hw = STAGE / "usr/local/lib/picasso-hw"
    wanted = set()
    for mod in MODULES:
        file = STAGE / "usr/lib/modules" / KERNEL / "extra" / (mod+".ko")
        need(regular(file) and out("modinfo", "-F", "vermagic", str(file)).startswith(KERNEL+" "), "Module mismatch")
        symbols = (hw/(mod+".required")).read_text().splitlines()
        need(len(symbols) >= 5, "Missing module manifest")
        wanted.update(symbols)
    with open("/proc/kallsyms") as source:
        for row in source:
            name = row.split()[2]
            if name.startswith("__ksymtab_"):
                wanted.discard(name[10:])
    need(not wanted, "Missing module exports: " + ", ".join(sorted(wanted)[:4]))
    marker = "novatek/novatek_nt36672c_g7a_fw%s.bin" % args.touch
    fw = dict(FIRMWARE)
    fw[marker] = TOUCH[args.touch]
    for name, sha in fw.items():
        f = Path("/lib/firmware") / name
        need(regular(f) and digest(f) == sha, "Unexpected firmware " + name)
        put(STAGE/"usr/lib/firmware"/name, f.read_bytes(), 0o644)
    for name in ("var/log/journal", "var/log/gdm3", "var/cache/apt/archives/partial", "var/lib/apt/lists/partial"):
        (STAGE/name).mkdir(parents=True, exist_ok=True, mode=0o755)
    (STAGE/"var/log").chmod(0o755)
    (STAGE/"var/log/journal").chmod(0o2755)
    put(STAGE/"etc/picasso-archive", (args.sha256+"\n").encode(), 0o600)
    STAGE.chmod(0o755)
    print("PASS: firmware, module exports, installation identity and accounts", flush=True)


def preserve_radio():
    for path in ("etc/NetworkManager/system-connections", "var/lib/bluetooth"):
        src = Path("/") / path
        if not src.is_dir():
            continue
        need(src.resolve() == src and src.stat().st_uid == 0, "Unexpected radio state")
        dest = STAGE/path
        dest.mkdir(mode=0o700, parents=True, exist_ok=True)
        dest.chmod(0o700)
        for item in src.rglob("*"):
            if item.is_symlink() or item.stat().st_uid != 0:
                continue
            target = dest/item.relative_to(src)
            if item.is_dir():
                target.mkdir(mode=0o700, parents=True, exist_ok=True)
            elif item.is_file() and item.stat().st_size < 1024*1024:
                put(target, item.read_bytes(), 0o600)
    if Path("/var/lib/NetworkManager/secret_key").is_file():
        duplicate("var/lib/NetworkManager/secret_key")


def convert_policy(legacy, mode):
    """Migrate just the original network UUID and one approved IPv4 address."""
    fields = legacy.split()
    need(len(fields) == 2 and mode in ("key", "password"), "Expected the two-field Alpine policy")
    profile, peer = fields
    try:
        profile_id = uuid.UUID(profile)
        client = ipaddress.IPv4Address(peer)
    except ValueError:
        raise SystemExit("Invalid Wi-Fi SSH policy") from None
    need(str(profile_id) == profile and profile_id.int != 0 and str(client) == peer
         and any(client in ipaddress.IPv4Network(network)
                 for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")),
         "Invalid Wi-Fi profile or non-LAN client")
    return f"{profile} {client} {mode}\n".encode("ascii")


def migrate_policy(mode):
    src = Path("/etc/ssh/picasso-wifi")
    dst = STAGE / "etc/ssh/picasso-wifi"
    if mode == "off":
        need(not dst.exists() and not dst.is_symlink(), "Staged Wi-Fi SSH policy already exists. Review it.")
        return
    need(not Path("/etc/ssh/picasso-disabled").exists() and regular(src) and src.stat().st_nlink == 1
         and src.stat().st_mode & 0o077 == 0 and 0 < src.stat().st_size <= 128,
         "Review disabled, missing or insecure Alpine Wi-Fi SSH policy")
    data = convert_policy(src.read_text(), mode)
    need(not dst.is_symlink() and (not dst.exists() or regular(dst) and dst.read_bytes() == data),
         "Conflicting Wi-Fi SSH policy. Review it locally.")
    put(dst, data, 0o600)


def check_stage(args):
    need(STAGE.resolve() == STAGE and STAGE.stat().st_uid == 0, "Invalid stage")
    need(not STAGE.stat().st_mode & 0o022, "Writable staging root")
    for rel in ("etc/picasso-install", "etc/picasso-archive", "etc/picasso-root", "etc/picasso-ubuntu",
                "root/.ssh/authorized_keys", "etc/dropbear/host", "etc/ssh/ssh_host_ed25519_key"):
        path = STAGE / rel
        need(path.resolve() == path and regular(path) and path.stat().st_nlink == 1,
             "Unexpected or missing staged system file: " + rel)
    need((STAGE/"etc/picasso-install").read_text().strip() == args.install, "Stage identity mismatch")
    need((STAGE/"etc/picasso-archive").read_text().strip() == args.sha256, "Stage manifest mismatch")
    need((STAGE/"etc/picasso-root").read_text().strip() == "picasso-ufs-"+args.uuid, "Stage volume mismatch")
    need((STAGE/"etc/picasso-ubuntu").read_text().strip() == "picasso Ubuntu 24.04 LTS arm64 | boot223",
         "Unexpected Ubuntu build")
    need((STAGE/"root/.ssh/authorized_keys").read_bytes() == Path("/root/.ssh/authorized_keys").read_bytes(),
         "Paired key changed")
    need((STAGE/"etc/dropbear/host").read_bytes() == Path("/etc/dropbear/host").read_bytes(),
         "USB host identity changed")
    need((STAGE/"etc/ssh/ssh_host_ed25519_key").read_bytes() == Path("/etc/ssh/ssh_host_ed25519_key").read_bytes(),
         "Wi-Fi SSH host identity changed")
    need(not os.path.lexists(STAGE/"usr/sbin/policy-rc.d"), "Build not finalized")
    need(not any(len(row.split()) > 4 and (row.split()[4] == str(STAGE)
                                           or row.split()[4].startswith(str(STAGE)+"/"))
                 for row in Path("/proc/self/mountinfo").read_text().splitlines()), "A staging mount is active")

def read_update(expected):
    src = INBOX / "desktop-update.json"
    need(regular(src) and src.stat().st_nlink == 1 and not src.stat().st_mode & 0o077
         and 0 < src.stat().st_size < 512*1024, "Unexpected update bundle")
    raw = src.read_bytes()
    need(hashlib.sha256(raw).hexdigest() == expected, "Update bundle SHA-256 mismatch")
    files = json.loads(raw)
    need(isinstance(files, dict) and set(files) == set(UPDATE) | {"migrate-home.py"},
         "Unexpected update file list")
    for key, value in files.items():
        need(isinstance(value, str) and 0 < len(value) <= 65536 and "\x00" not in value,
             "Invalid update payload")
        if key.startswith("lib/") or key.endswith(".py"):
            compile(value, key, "exec")
        elif key.endswith(".service"):
            need(value.startswith("[Unit]\n") and "\n[Service]\n" in value, "Invalid service unit")
    return {key: value.encode("utf8") for key, value in files.items()}


def system_directory(path):
    data = path.stat()
    return data.st_uid == 0 and not data.st_mode & 0o022


def apply_update(files, *, write=False):
    pending = []
    for key, (rel, mode, old) in UPDATE.items():
        target = STAGE / rel
        need(target.resolve() == target, "Invalid staged path: " + rel)
        for directory in target.parents:
            if directory == STAGE:
                break
            need(system_directory(directory), "Unsafe update path")
        if old is None and not os.path.lexists(target):
            pending.append((target, files[key], mode))
            continue
        need(regular(target) and target.stat().st_nlink == 1 and target.stat().st_mode & 0o7777 == mode,
             "Invalid staged file: " + rel)
        actual = digest(target)
        if actual != hashlib.sha256(files[key]).hexdigest():
            need(actual == old, "Staged file has unexpected changes: " + rel)
            pending.append((target, files[key], mode))
    need(write or not pending, "Apply the desktop update before committing")
    for target, data, mode in pending:
        replace_private(target, data, mode)
    if write:
        apply_update(files)
        print("Verified desktop update. Replaced %d system files." % len(pending))


def verify_home(script, group):
    """The receipt is a hint only. Repeat the whole comparison without root."""
    marker = STAGE / "home/picasso/.picasso-migrated"
    need(marker.resolve() == marker and marker.is_file() and marker.stat().st_uid == 1000
         and marker.stat().st_size <= 64, "Finish migration and user verification first")
    apps, vpn = group in ("apps", "all"), group == "all"
    need(marker.read_bytes() in (b"", ("v2 apps=%d vpn=%d\n" % (apps, vpn)).encode()),
         "Migration receipt does not match requested scope")
    cmd = [sys.executable, "-I", "-", "--verify-only"]
    if apps:
        cmd.append("--apps")
    if vpn:
        cmd.append("--local-vpn")
    # No staging write permissions granted to root on behalf of the old user.
    # Send the exact verified program through stdin, never execute a home file.
    sp.run(cmd, input=script, user=1000, group=1000, extra_groups=(), cwd="/", check=True,
           env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"})


def commit(args):
    check_stage(args)
    need(args.wifi_ssh == "off" or args.wireless, "Wi-Fi SSH requires --wireless")
    if args.sha256 == FIRST_ARCHIVE or args.require_home:
        need(args.update_sha256, "Specify --update-sha256 from the local desktop update")
        files = read_update(args.update_sha256)
        apply_update(files)
    if args.sha256 == FIRST_ARCHIVE:
        for rel in ("usr/libexec/at-spi-bus-launcher", "usr/share/dbus-1/services/org.a11y.Bus.service",
                    "usr/libexec/evolution-source-registry", "usr/lib/systemd/user/evolution-source-registry.service",
                    "usr/bin/gnome-calendar", "usr/libexec/rtkit-daemon",
                    "usr/share/dbus-1/system-services/org.freedesktop.RealtimeKit1.service",
                    "usr/lib/aarch64-linux-gnu/girepository-1.0/Dbusmenu-0.4.typelib", "etc/dconf/db/picasso"):
            need(regular(STAGE / rel), "Finish offline desktop support installation")
    if args.require_home:
        verify_home(files["migrate-home.py"], args.require_home)
        storage_health()
    if args.wireless:
        preserve_radio()
    migrate_policy(args.wifi_ssh)
    transfer_accounts()
    sp.run(["chroot", str(STAGE), "/usr/bin/true"], check=True, timeout=15)
    os.sync()
    storage_health()
    need(not DEST.exists() and not DEST.is_symlink(), "Destination exists")
    STAGE.rename(DEST)
    os.sync()
    print("Ubuntu directory ready. The boot partition was not changed.", flush=True)


if __name__ == "__main__":
    os.umask(0o022)
    p = argparse.ArgumentParser()
    p.add_argument("phase", choices=("stage", "inspect", "refresh", "commit"))
    p.add_argument("install")
    p.add_argument("uuid")
    p.add_argument("part")
    p.add_argument("sha256")
    p.add_argument("touch", choices=TOUCH)
    p.add_argument("--wireless", action="store_true")
    p.add_argument("--wifi-ssh", choices=("off", "key", "password"), default="off",
                   help="Opt in to importing one trusted client's existing Alpine policy")
    p.add_argument("--require-home", choices=("files", "apps", "all"), nargs="?", const="all",
                   help="Recheck migrated files, application profiles, or both plus the local VPN files")
    p.add_argument("--update-sha256", help="Local SHA-256 of desktop-update.json")
    args = p.parse_args()
    need(args.phase == "commit" or not (args.wireless or args.require_home or args.wifi_ssh != "off"),
         "Radio, SSH and home options are only valid during commit")
    need(re.fullmatch("[0-9a-f]{64}", args.sha256), "Invalid SHA-256")
    need(not args.update_sha256 or re.fullmatch("[0-9a-f]{64}", args.update_sha256), "Invalid update hash")
    preflight(args.install, args.uuid, args.part)
    if args.phase == "inspect":
        check_stage(args)
        print("PASS: board, storage, installer, Ubuntu stage and paired host identities")
        for rel in ("home/picasso/.picasso-migrated", "usr/libexec/at-spi-bus-launcher",
                    "usr/local/bin/codex-desktop", "usr/local/bin/cc-switch", "usr/local/bin/ikuuu-vpn"):
            print(rel, "present" if (STAGE/rel).is_file() else "missing")
    elif args.phase == "refresh":
        need(args.sha256 == FIRST_ARCHIVE and args.update_sha256, "Expected first build and update hash")
        check_stage(args)
        apply_update(read_update(args.update_sha256), write=True)
        storage_health()
    elif args.phase == "stage":
        stage(args)
    else:
        commit(args)
