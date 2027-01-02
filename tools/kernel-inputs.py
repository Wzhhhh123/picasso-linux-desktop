#!/usr/bin/env python3
"""Read the boot223 kernel config and verified sources. Never contact a phone."""
import argparse
import base64
from pathlib import Path
import secrets
import sys
import zlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"src"))
from picasso import boot
from picasso.artifacts import CACHE, PRIVATE, Stop, pinned, require, sha, atomic

def extract_config(kernel):
    tag=b"IKCFG_ST\x1f\x8b"
    require(kernel.count(tag)==1,"Unable to locate unique gzip IKCONFIG")
    gz=zlib.decompressobj(31)
    data=gz.decompress(kernel[kernel.index(tag)+8:],2_000_000)
    require(gz.eof and gz.unused_data.startswith(b"IKCFG_ED") and sha(data)==boot.CONFIG,
            "Configuration does not match the tested boot223 kernel")
    return data

def prepare(dest, *, ram=False):
    require(dest in {PRIVATE/"research/r1", PRIVATE/"research/r3"} and
            dest.resolve() == PRIVATE.resolve() / "research" / dest.name and not dest.is_symlink(),
            "Unexpected research directory")
    dest.mkdir(mode=0o700,parents=True,exist_ok=True)
    if not ram:
        pinned("linux-7.3.5.tar.xz")
        pinned("patches.tar.gz")
        _,parts,offsets,_=boot.unpack(pinned("boot223.img").read_bytes())
        boot.check_dtb(parts,offsets)
        data=extract_config(parts["Image"])
        atomic(dest/"boot223.config",data)
        print("Verified original config",sha(data))
    else:
        # No real client key or identifier is used in this network-less VM.
        raw=b"\0\0\0\x0bssh-ed25519\0\0\0\x20"+secrets.token_bytes(32)
        key="ssh-ed25519 "+base64.b64encode(raw).decode()
        archive=boot.ramdisk(key,secrets.token_hex(16),cache=CACHE)
        atomic(dest/"vm.cpio",archive)

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--ram",action="store_true",help="prepare an isolated QEMU initramfs")
    cli.add_argument("--revision",choices=("r1","r3"),default="r1")
    args=cli.parse_args()
    try:
        prepare(PRIVATE/"research"/args.revision,ram=args.ram)
    except (Stop,OSError,ValueError) as exc:
        sys.exit(str(exc))
