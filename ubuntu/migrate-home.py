#!/usr/bin/python3 -I
"""Restartable, local migration of selected files as the unprivileged desktop user."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import time

MIB = 1024**2
CHUNK = MIB // 4
EXCLUDE = {"SingletonLock", "SingletonSocket", "SingletonCookie", "Cache", "GPUCache",
           "Code Cache", "GrShaderCache", "DawnGraphiteCache", "DawnWebGPUCache", "Crashpad"}
MARKER = ".picasso-migrated"
SCRATCH = ".picasso-copy-v2"


class Stop(RuntimeError):
    pass


class Conflict(Stop):
    """A byte comparison failed. Keep both files and never repair implicitly."""


def need(ok, reason):
    if not ok:
        raise Stop(reason)


def info(path):
    try:
        return path.lstat()
    except FileNotFoundError:
        return None


def identity(s):
    return s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns


def directory_sync(path):
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def inputs(apps, vpn):
    for entry in ("Projects", "Documents", "Desktop", "Downloads", "Music", "Pictures", "Videos",
                  "Templates", "Public", ".gitconfig", ".ssh", ".local/share/keyrings", ".local/share/fonts",
                  ".config/gtk-3.0/bookmarks", ".config/gtk-4.0/bookmarks", ".config/ibus"):
        yield Path(entry), Path(entry), False
    base = Path(".local/share/picasso-apps")
    if apps:
        codex = Path(".local/share/picasso-codex/home")
        for entry in (".codex", ".config/Codex", ".local/state/codex"):
            yield codex / entry, Path(entry), True
        app = base / "cc-switch-4.0.66"
        yield app, app, False
        for entry in (".cc-switch", ".config/com.ccswitch.desktop", ".local/share/com.ccswitch.desktop"):
            yield base / "cc-switch-home" / entry, Path(entry), True
    if vpn:
        app = base / "ikuuu-0.19.0"
        yield app, app, False
        yield base / "ikuuu-vpn-home/.local/share/iKuuuVPN", Path(".local/share/iKuuuVPN"), True
        for size in ("128x128", "256x256", "512x512"):
            icon = Path(f".local/share/icons/hicolor/{size}/apps/org.ikuuu.vpn.png")
            yield icon, icon, False


def kernel_guard():
    need(not Path("/run/stopping").exists(), "Shutdown in progress")
    for path in ("/sys/kernel/rcu_stall_count", "/sys/fs/ext4/sda34/errors_count"):
        need(Path(path).read_text().strip() == "0", "Kernel stall or filesystem error. Stop and inspect.")


class Migration:
    """Never follow a link during the walk or modify the old home.

    Compare existing files byte for byte. After a power loss only an explicitly
    accepted, verified prefix from the old copytree implementation can be
    replaced. Preserve that inode in the private work directory before replacing.
    """
    def __init__(self, old, new, *, uid, guard, rate=6, verify=False, legacy=False, inspect=False):
        self.old, self.new = old, new
        self.uid, self.guard, self.rate = uid, guard, rate
        need(not (legacy and (inspect or verify)), "Read-only and repair options cannot be combined")
        self.inspect, self.verify, self.legacy = inspect, verify or inspect, legacy
        self.missing_dirs = set()
        self.pending = dict(missing_files=0, missing_links=0, resumable_parts=0,
                            legacy_prefixes=0, conflicts=0, bytes_left=0)
        self.work = new / SCRATCH
        self.device = old.stat().st_dev
        self.written = self.compared = self.copied = self.existing = self.skipped = 0
        self.next_check = self.last_report = 0
        self.last_node = 0
        need(old != new and old not in new.parents and new not in old.parents, "Overlapping homes")
        for root in (old, new):
            need(root.resolve(strict=True) == root and self.our_dir(root), "Unexpected home")

    def our_dir(self, path):
        data = path.lstat()
        return stat.S_ISDIR(data.st_mode) and data.st_uid == self.uid and data.st_dev == self.device

    def progress(self, force=False):
        now = time.monotonic()
        if force or now >= self.next_check:
            self.guard()
            if not self.verify:
                need(shutil.disk_usage(self.new).free >= 512*MIB, "Too little space on userdata")
            self.next_check = now + 3
        if force or now - self.last_report >= 20:
            print("Copied=%d reused=%d written_MiB=%d compared_MiB=%d skipped=%d" %
                  (self.copied, self.existing, self.written//MIB, self.compared//MIB, self.skipped), flush=True)
            self.last_report = now

    def pace(self, start, size):
        if self.rate:
            time.sleep(max(0, size / (self.rate*MIB) - (time.monotonic() - start)))
        self.progress()

    def mkdir(self, path):
        if info(path) is None:
            if self.inspect:
                self.missing_dirs.add(path)
                return  # A missing parent also makes its descendants absent.
            need(not self.verify, "Missing destination directory")
            path.mkdir(mode=0o700)
            directory_sync(path.parent)
        need(self.our_dir(path), "Unsafe directory at destination")

    def parents(self, root, relative, create):
        need(not relative.is_absolute() and ".." not in relative.parts and relative.parts, "Unsafe relative path")
        cur = root
        for name in relative.parts[:-1]:
            cur /= name
            if create:
                self.mkdir(cur)
            elif info(cur) is None:
                return False
            else:
                need(self.our_dir(cur), "Unsafe source parent")
        return True

    def checked(self, path, *, multiple=False):
        data = path.lstat()
        need(stat.S_ISREG(data.st_mode) and data.st_uid == self.uid and data.st_dev == self.device
             and (multiple or data.st_nlink == 1), "Unexpected file type, owner or link")
        return data

    @staticmethod
    def reader(path, observed):
        f = os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb", buffering=0)
        if identity(os.fstat(f.fileno())) != identity(observed):
            f.close()
            raise Stop("File changed while opening")
        return f

    def compare(self, src, path, data, length):
        if data.st_size > length:
            raise Conflict("Destination longer than source")
        src.seek(0)
        with self.reader(path, data) as existing:
            remaining = data.st_size
            while remaining:
                start = time.monotonic()
                block = existing.read(min(CHUNK, remaining))
                if not block or block != src.read(len(block)):
                    raise Conflict("Different contents. Both files left in place.")
                remaining -= len(block)
                self.compared += len(block)
                self.pace(start, len(block))
            need(identity(os.fstat(existing.fileno())) == identity(data), "Destination changed")
        need(identity(path.lstat()) == identity(data), "Destination replaced")

    def existing_copy(self, dst, part, saved):
        # If interrupted between link and unlink, two names can refer to a single inode.
        data = self.checked(dst, multiple=True)
        twin = None
        if data.st_nlink == 2:
            for possible in (part, saved):
                if info(possible) and identity(possible.lstat()) == identity(data):
                    twin = possible
        need(data.st_nlink == 1 or twin is not None, "Unexpected destination hard link")
        return data, twin

    def inspect_regular(self, source, src, original, dst, part, saved):
        """Inventory interrupted copies, with no filenames or contents in the report."""
        counts = self.pending
        length = original.st_size
        short = False
        try:
            if info(dst) is not None:
                data, twin = self.existing_copy(dst, part, saved)
                self.compare(source, dst, data, length)
                if data.st_size == length:
                    self.existing += 1
                    return
                need(twin != part, "Unexpected incomplete publication")
                if info(saved) is not None:
                    need(twin == saved, "Different legacy backup already exists")
                short = True
            offset = 0
            if info(part) is not None:
                data = self.checked(part)
                self.compare(source, part, data, length)
                offset = data.st_size
                counts["resumable_parts"] += 1
            elif not short:
                counts["missing_files"] += 1
            if short:
                counts["legacy_prefixes"] += 1
            counts["bytes_left"] += length - offset
        except Conflict:
            counts["conflicts"] += 1
        finally:
            need(identity(src.lstat()) == identity(original) == identity(os.fstat(source.fileno())),
                 "Source changed during inspection")

    def regular(self, src, dst, original):
        name = hashlib.sha256(os.fsencode(dst.relative_to(self.new))).hexdigest()
        part, saved = self.work / (name+".part"), self.work / (name+".legacy")
        dstinfo = info(dst)
        with self.reader(src, original) as source:
            if self.inspect:
                self.inspect_regular(source, src, original, dst, part, saved)
                return
            if dstinfo is not None:
                data, twin = self.existing_copy(dst, part, saved)
                self.compare(source, dst, data, original.st_size)
                if data.st_size == original.st_size:
                    need(identity(src.lstat()) == identity(original), "Source changed during comparison")
                    if not self.verify and twin == part:
                        part.unlink()
                        directory_sync(self.work)
                    if not self.verify and (data.st_mode & 0o7777) != (original.st_mode & 0o777):
                        with self.reader(dst, dst.lstat()) as target:
                            os.fchmod(target.fileno(), original.st_mode & 0o777)
                            os.fsync(target.fileno())
                    self.existing += 1
                    return
                need(not self.verify and self.legacy and twin != part,
                     "Short legacy file. Inspect before enabling --resume-legacy-prefix.")
                # Retain the incomplete original across any later interruptions.
                if info(saved) is None:
                    os.link(dst, saved, follow_symlinks=False)
                    directory_sync(self.work)
                dstinfo = dst.lstat()
                need(dstinfo.st_nlink == 2 and identity(saved.lstat()) == identity(dstinfo)
                     and (dstinfo.st_ino, dstinfo.st_size, dstinfo.st_mtime_ns)
                     == (data.st_ino, data.st_size, data.st_mtime_ns), "Legacy backup mismatch")
            need(not self.verify, "Missing destination file")
            if info(part) is not None:
                prev = self.checked(part)
                self.compare(source, part, prev, original.st_size)
                if not prev.st_mode & stat.S_IWUSR:
                    with self.reader(part, prev) as target:
                        os.fchmod(target.fileno(), 0o600)
                        prev = os.fstat(target.fileno())
                mode = os.O_WRONLY | os.O_APPEND
            else:
                source.seek(0)
                prev = None
                mode = os.O_WRONLY | os.O_CREAT | os.O_EXCL
            fd = os.open(part, mode | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
            try:
                if prev is not None:
                    need(identity(os.fstat(fd)) == identity(prev), "Partial copy changed")
                offset = source.tell()
                unsynced = 0
                while offset < original.st_size:
                    started = time.monotonic()
                    block = source.read(min(CHUNK, original.st_size - offset))
                    need(block, "Unexpected end of source")
                    view = memoryview(block)
                    while view:
                        count = os.write(fd, view)
                        need(count > 0, "Short write")
                        view = view[count:]
                    offset += len(block)
                    unsynced += len(block)
                    self.written += len(block)
                    if unsynced >= 8*MIB:
                        os.fdatasync(fd)
                        unsynced = 0
                    self.pace(started, len(block))
                need(identity(src.lstat()) == identity(original) == identity(os.fstat(source.fileno())),
                     "Source changed. Close applications and inspect the staged copy.")
                if hasattr(os, "listxattr"):
                    for key in os.listxattr(source.fileno()):
                        if key.startswith("user."):
                            os.setxattr(fd, key, os.getxattr(source.fileno(), key))
                os.fchmod(fd, original.st_mode & 0o777)
                os.utime(fd, ns=(original.st_atime_ns, original.st_mtime_ns))
                os.fsync(fd)
                ready = os.fstat(fd)
                need(ready.st_size == original.st_size and ready.st_nlink == 1
                     and identity(ready) == identity(part.lstat()), "Incomplete staged file")
            finally:
                os.close(fd)
        if dstinfo is None:
            os.link(part, dst, follow_symlinks=False)  # fail if another file appeared
            directory_sync(dst.parent)
            part.unlink()
        else:
            need(identity(dst.lstat()) == identity(dstinfo) == identity(saved.lstat()), "Legacy file changed")
            os.replace(part, dst)
            directory_sync(dst.parent)
        directory_sync(self.work)
        self.copied += 1

    def walk(self, src, dst, app, top=False):
        if self.rate:
            time.sleep(max(0, self.last_node + .01 - time.monotonic()))
            self.last_node = time.monotonic()
        self.progress()
        data = src.lstat()
        kind = data.st_mode
        need(data.st_dev == self.device, "Refused a nested filesystem")
        if (src == self.old/"Downloads/squashfs-root" and data.st_uid == 0 and stat.S_ISDIR(kind)
                and not os.access(src, os.R_OK | os.X_OK)):
            self.skipped += 1
            return
        if stat.S_ISDIR(kind):
            need(data.st_uid == self.uid, "Unexpected owner of source directory")
            self.mkdir(dst)
            for child in sorted(src.iterdir()):
                # IBus recreates its session bus address and PID on every login.
                # It cannot be reused on a different desktop, even on the same phone.
                # Codex regenerates executable dispatch symlinks and lock files
                # under its private tmp/ on launch (even for --version).
                if ((app and child.name in EXCLUDE) or child == self.old / ".config/ibus/bus"
                        or (app and child == self.old / ".local/share/picasso-codex/home/.codex/tmp")):
                    self.skipped += 1
                    continue
                self.walk(child, dst/child.name, app)
            need(identity(src.lstat()) == identity(data), "Directory changed during copy")
        elif stat.S_ISREG(kind):
            need(data.st_uid == self.uid, "Unexpected owner of source file")
            self.regular(src, dst, data)
        elif stat.S_ISLNK(kind) and not top:
            need(data.st_uid == self.uid, "Unexpected link owner")
            value = os.readlink(src)
            target = info(dst)
            if target is not None:
                need(stat.S_ISLNK(target.st_mode) and target.st_uid == self.uid, "Symlink conflict")
                if os.readlink(dst) != value:
                    if self.inspect:
                        self.pending["conflicts"] += 1
                        return
                    raise Stop("Symlink conflict")
                self.existing += 1
            elif self.inspect:
                self.pending["missing_links"] += 1
            else:
                need(not self.verify, "Missing symbolic link")
                os.symlink(value, dst)
                directory_sync(dst.parent)
                self.copied += 1
        elif top:
            raise Stop("Unexpected top-level item")
        else:
            self.skipped += 1

    def run(self, apps=False, vpn=False):
        self.progress(True)
        marker = self.new / MARKER
        receipt = ("v2 apps=%d vpn=%d\n" % (apps, vpn)).encode()
        done = info(marker)
        if info(self.work):
            need(self.our_dir(self.work) and not self.work.stat().st_mode & 0o077, "Unsafe work directory")
        if done is not None:
            self.checked(marker, multiple=True)
            if done.st_nlink != 1:
                need(done.st_nlink == 2 and self.our_dir(self.work)
                     and identity((self.work/"complete.tmp").lstat()) == identity(done), "Unexpected receipt link")
            need(done.st_size <= 64 and marker.read_bytes() in (b"", receipt),
                 "Existing migration used different options")
            self.verify = True
        if not self.verify:
            self.mkdir(self.work)
        for relative, target, app in inputs(apps, vpn):
            src, dst = self.old / relative, self.new / target
            if not self.parents(self.old, relative, False) or info(src) is None:
                continue
            self.parents(self.new, target, True)
            self.walk(src, dst, app, top=True)
        self.progress(True)
        if self.inspect:
            self.pending["missing_dirs"] = len(self.missing_dirs)
            incomplete = any(self.pending.values())
            blocked = bool(self.pending["conflicts"] or self.pending["legacy_prefixes"]
                           or done and incomplete)
            report = dict(self.pending, existing=self.existing, skipped=self.skipped,
                          receipt=done is not None, review_required=blocked)
            print(json.dumps(report, sort_keys=True), flush=True)
            return report
        if not self.verify:
            # Prepare the receipt before publishing its name. A torn receipt must
            # never be mistaken for the empty legacy completion marker.
            draft = self.work / "complete.tmp"
            if info(draft):
                self.checked(draft)
            fd = os.open(draft, os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW, 0o600)
            try:
                need(os.write(fd, receipt) == len(receipt), "Cannot write migration receipt")
                os.fsync(fd)
            finally:
                os.close(fd)
            os.link(draft, marker, follow_symlinks=False)
            directory_sync(self.new)
            draft.unlink()
            directory_sync(self.work)
        print("Verified existing migration." if self.verify else "Migration finished. Originals retained.")


def main():
    import fcntl
    import pwd
    p = argparse.ArgumentParser()
    p.add_argument("--apps", action="store_true")
    p.add_argument("--local-vpn", action="store_true")
    p.add_argument("--rate", type=int, choices=range(1, 12), default=6, help="MiB/s")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--inspect", action="store_true",
                       help="Read-only counts of identical, missing, partial and conflicting copies")
    group.add_argument("--verify-only", action="store_true")
    group.add_argument("--resume-legacy-prefix", action="store_true")
    a = p.parse_args()
    need(os.getuid() == os.geteuid() == 1000 and pwd.getpwuid(1000).pw_name == "picasso", "Must run as picasso")
    os.umask(0o077)
    old = Path(pwd.getpwuid(1000).pw_dir)
    new = Path("/ubuntu-noble.stage/home/picasso")
    need(old.parent == Path("/home") and Path("/etc/alpine-release").is_file()
         and Path("/ubuntu-noble.stage/etc/picasso-ubuntu").is_file()
         and not Path("/ubuntu-noble").exists(), "Wrong installation")
    lock = os.open(new, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        result = Migration(old, new, uid=1000, guard=kernel_guard, rate=a.rate, inspect=a.inspect,
                           verify=a.verify_only, legacy=a.resume_legacy_prefix).run(a.apps, a.local_vpn)
        if a.inspect and result["review_required"]:
            raise SystemExit(2)
    finally:
        os.close(lock)


if __name__ == "__main__":
    try:
        main()
    except Stop as exc:
        raise SystemExit(str(exc))
    except OSError as exc:
        # Logs shared with a developer must never contain private filenames.
        raise SystemExit(f"Migration stopped with OS error {exc.errno}. Inspect locally.")
