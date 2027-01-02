#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the built r3 driver's own report decoder against synthetic frames.

No phone access, no event injection. Requires a trusted kernel source tree.
"""
import argparse
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
DEFAULT = HERE.parent / ".local/research/r3/linux-7.3.5"


def decoder(src):
    if "INPUT_MT_DIRECT | INPUT_MT_DROP_UNUSED" not in src:
        raise ValueError("Driver no longer uses the expected direct contact protocol")
    lines = []
    for key in ("NVT_MAX_FINGERS", "NVT_POINT_DATA_LEN", "NVT_WRITE_CHUNK"):
        definitions = re.findall("^#define[ \t]+" + key + r"[ \t]+.*$", src, re.M)
        if len(definitions) != 1:
            raise ValueError(key)
        lines.extend(definitions)
    start = src.index("static void nvt_report_touch(")
    end = src.index("\nstatic int nvt_fetch_report(", start)
    return "\n".join(lines) + "\n" + src[start:end]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tree", type=Path, default=DEFAULT, help="trusted, patched Linux r3 tree")
    parser.add_argument("--arm64", action="store_true", help="static arm64 binary in qemu-aarch64")
    args = parser.parse_args()
    src = args.tree / "drivers/input/touchscreen/picasso-nvt-vendor.c"
    text = decoder(src.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory(prefix="nvt-test-") as folder:
        tmp = Path(folder)
        (tmp / "decoder.h").write_text(text, encoding="utf-8")
        binary = str(tmp / "check")
        cc = ["aarch64-linux-gnu-gcc", "-static"] if args.arm64 else ["gcc"]
        subprocess.run([*cc, "-std=c11", "-D_GNU_SOURCE", "-O2", "-Wall", "-Wextra", "-Werror",
                        "-I", tmp, "-o", binary, HERE/"test-nvt.c"], check=True, timeout=90)
        run = [shutil.which("qemu-aarch64") or "qemu-aarch64-static"] if args.arm64 else []
        subprocess.run([*run, binary], check=True, timeout=60)


if __name__ == "__main__":
    main()
