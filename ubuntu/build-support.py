"""Build a small offline package set from verified Ubuntu ARM64 packages."""
import argparse
import hashlib
import io
from pathlib import Path
import re
import tarfile

MANIFEST = Path(__file__).with_name("desktop-support.txt")
PACKAGE_COUNT = 14


def build(cache, listing=MANIFEST):
    files = {}
    for line in listing.read_text(encoding="ascii").splitlines():
        checksum, relative = line.split()
        if not re.fullmatch(r"pool/main/[a-z0-9+.-]+/[a-z0-9+.-]+/([a-zA-Z0-9~_.+-]+_arm64\.deb)", relative):
            raise ValueError("Invalid arm64 package path")
        name = relative.split("/")[-1]
        path = cache / name
        if (name in files or path.is_symlink() or not path.is_file() or
                not 0 < path.stat().st_size < 2**22 or len(files) >= PACKAGE_COUNT):
            raise ValueError("Expected verified local package: " + name)
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != checksum:
            raise ValueError("SHA-256 mismatch: " + name)
        files[name] = data
    if len(files) != PACKAGE_COUNT:
        raise ValueError("Incomplete package set")
    raw = io.BytesIO()
    with tarfile.open(mode="w", fileobj=raw, format=tarfile.USTAR_FORMAT) as archive:
        for name, blob in sorted(files.items()):
            entry = tarfile.TarInfo(name)
            entry.size = len(blob)
            entry.mode = 0o644
            entry.mtime = 0
            archive.addfile(entry, io.BytesIO(blob))
    return raw.getvalue()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("cache", type=Path, help="Directory containing the .deb files in desktop-support.txt")
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    package = build(args.cache)
    with args.output.open("xb") as dest:
        dest.write(package)
    print(hashlib.sha256(package).hexdigest(), args.output.name)
