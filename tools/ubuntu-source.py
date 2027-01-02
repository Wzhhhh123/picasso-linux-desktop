#!/usr/bin/env python3
"""Locate and verify the exact Ubuntu sources corresponding to this rootfs.

No root privileges, phone access, unpacking or execution. Use source package
names (columns 3 and 4 in packages.tsv). See docs/sources.md.
"""
from __future__ import annotations
import argparse
from collections import Counter
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from picasso.artifacts import CACHE, Stop, digest, fetch, require
from picasso.noble import RELEASE, TAG

INDEX = "ubuntu-sources.tsv"
INDEX_SHA256 = "fb229fc5d7deb122d96feb4f799c6d5d098104a241d630488ff8b2ecaf58ac74"
SNAPSHOT = "https://snapshot.ubuntu.com/ubuntu/"
CURRENT = "20270101T040000Z"
HISTORIC = "20260601T000000Z"
MIRRORS = ("https://archive.ubuntu.com/ubuntu/", "https://ports.ubuntu.com/ubuntu-ports/")
HEADER = "package\tversion\tpocket\tcomponent\tbytes\tsha256\tpath"


def read_index(path):
    require(path.is_file() and not path.is_symlink() and path.stat().st_size < 500000 and
            digest(path) == INDEX_SHA256, "Use the unmodified " + TAG + " " + INDEX)
    rows = path.read_text(encoding="ascii").splitlines()
    require(len(rows) == 2189 and rows[0] == HEADER, "Index format or size mismatch")
    result = {}
    counts = Counter()
    seen = set()
    for row in rows[1:]:
        pkg, version, pocket, component, length, sha, name = row.split("\t")
        require(re.fullmatch(r"[a-z0-9][a-z0-9.+-]+", pkg) and
                re.fullmatch(r"[a-zA-Z0-9+.~:-]+", version) and
                pocket in ("noble", "noble-updates", HISTORIC) and
                component in ("main", "universe") and
                re.fullmatch(r"[a-f0-9]{64}", sha) and 0 < int(length) < 600_000_000,
                "Invalid package details")
        require(name not in seen and ".." not in name and
                re.fullmatch("pool/" + component + r"/[a-z0-9+.-]+/" + re.escape(pkg) +
                             "/" + re.escape(pkg) + r"_[a-zA-Z0-9_.~+-]+", name),
                "Unsafe or duplicate source path")
        seen.add(name)
        if name.endswith(".dsc"):
            counts[pkg] += 1
        result.setdefault(pkg, []).append((version, pocket, int(length), sha, name))
    require(len(result) == 703 and all(counts[pkg] == 1 for pkg in result), "Missing source control file")
    return result


def urls(pocket, path):
    snapshot = SNAPSHOT + (HISTORIC if pocket == HISTORIC else CURRENT) + "/"
    # The historical fwupd source may have been removed from the live pool.
    bases = (snapshot, *MIRRORS) if pocket == HISTORIC else (*MIRRORS, snapshot)
    return [base + path for base in bases]


def local_file(folder, record):
    """Restrict every lookup to the requested source directory."""
    dest = folder / record[-1]
    require(dest.resolve() == dest and dest.resolve().is_relative_to(folder) and not dest.is_symlink(),
            "Use a local source directory without links")
    return dest


def verify_local(folder, record):
    version, _, size, sha, path = record
    dest = local_file(folder, record)
    require(dest.is_file() and dest.stat().st_size == size and digest(dest) == sha,
            "Missing or incorrect local source " + path)
    print("Verified", version, path, flush=True)


def acquire(folder, record):
    version, pocket, size, sha, path = record
    dest = local_file(folder, record)
    for url in urls(pocket, path):
        try:
            fetch(dest, url, sha, size=size if size >= 8 * 1024**2 else None, limit=size)
        except Stop:
            if dest.exists():
                raise
            continue
        verify_local(folder, record)
        return
    raise Stop("No mirror returned the pinned source file " + path)


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("names", nargs="*", help="Ubuntu source package name, e.g. tar or glibc")
    cli.add_argument("--all", action="store_true", help="all 703 source packages (about 3.37 GiB)")
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--urls", action="store_true", help="print checksums and URLs without downloading sources")
    mode.add_argument("--verify-local", action="store_true",
                      help="check sources under --out without any network access. Requires --index")
    cli.add_argument("--index", type=Path, help="local " + INDEX + " from the release")
    cli.add_argument("--out", type=Path, default=CACHE / TAG / "source")
    args = cli.parse_args(argv)
    if bool(args.names) == args.all:
        cli.error("Provide package names OR --all")
    if args.verify_local and args.index is None:
        cli.error("Use --index with --verify-local")
    file = args.index
    if file is None:
        file = fetch(CACHE / TAG / INDEX, RELEASE + INDEX, INDEX_SHA256, limit=500000)
    entries = read_index(file)
    names = sorted(entries) if args.all else sorted(set(args.names))
    require(all(name in entries for name in names), "Unknown source name. Check column 3 of packages.tsv")
    folder = args.out.expanduser().resolve()
    for name in names:
        for record in entries[name]:
            if args.verify_local:
                verify_local(folder, record)
            elif args.urls:
                version, pocket, size, sha, path = record
                print(name, version, size, sha, *urls(pocket, path), sep="\t")
            else:
                acquire(folder, record)
    if args.verify_local:
        print("Checked", len(names), "source packages,", sum(len(entries[n]) for n in names), "files")


if __name__ == "__main__":
    try:
        main()
    except (Stop, ValueError, OSError) as exc:
        sys.exit(str(exc))
