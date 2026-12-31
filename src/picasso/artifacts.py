"""Pinned build inputs. All personal state and downloaded files stay outside git."""
from __future__ import annotations
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from urllib.parse import urlparse

BASE = Path(__file__).resolve().parents[2]
PRIVATE = BASE / ".local"
CACHE = PRIVATE / "cache"
ALPINE = "https://dl-cdn.alpinelinux.org/alpine/v3.25/"
RELEASE = "https://github.com/minhtritt1996/picasso-linux/releases/download/v2026.11.21-boot223/"
RAW = "https://codeload.github.com/"
INPUTS = {
    "linux-7.3.5.tar.xz": ("8f293f83d54f0b7b9be56863ebc5e4ea79d73e530b4ae55c572be97ef39f0990", "https://cdn.kernel.org/pub/linux/kernel/v7.x/linux-7.3.5.tar.xz"),
    "patches.tar.gz": ("19ab8eb0e276ce07fd656e1a54cf427412b5bfcafcb9f2d2f89a761564fd643c", RAW+"minhtritt1996/picasso-linux/tar.gz/11fe23fde1c57903c0395a119b8d0b91ade51a96"),
    "iio.tar.gz": ("af5edd307dcfa52dc3a242d13b7cc756e90a71640caf332efbad960e21649ae4", "https://distfiles.alpinelinux.org/distfiles/v3.25/iio-sensor-proxy-3.9.tar.gz"),
    "boot223.img": ("cfc8578624aaab58b984c798180395914909900c558ae5ddb6cd25a634be11d6", RELEASE+"boot-linux-auto.img"),
    "alpine.tar.gz": ("ec3045bc27d4fdb0a6f4405f7f8a71058477832225c03f853f062e949d442964", ALPINE+"releases/aarch64/alpine-minirootfs-3.25.1-aarch64.tar.gz"),
    "dropbear.apk": ("2ac576471d76d746379a13c23bfef1d4c88e57fd4ed5354b2187cadbe7322493", ALPINE+"main/aarch64/dropbear-2026.95-r0.apk"),
    "utmps.apk": ("a9ce20305ac2fd890979becc568f18759903736382bcf812435b1c06b3005e41", ALPINE+"main/aarch64/utmps-libs-0.1.3.4-r1.apk"),
    "skalibs.apk": ("2fc1050e751a5f302862205a12056bc802a6ddda95dd3d19ca6373677e4468a8", ALPINE+"main/aarch64/skalibs-libs-2.16.0.0-r0.apk"),
    "dock.zip": ("570c4f6ffffee71c13c6f97bc3beddf0f0edc3d0cef01dbc79473ffa3b2c92fb", "https://extensions.gnome.org/extension-data/dash-to-dockmicxgx.gmail.com.v111.shell-extension.zip"),
    "pd-mapper.tar.gz": ("1f1ffed1ec9f69589e0ba16f5e1d890f7fa77442892dcbfbed80e495b4339f11", RAW+"linux-msm/pd-mapper/tar.gz/34ae9570a7ab70850c84ba65bcc6994a73eabc79"),
}
BOOT_INPUTS = ("boot223.img", "alpine.tar.gz", "dropbear.apk", "utmps.apk", "skalibs.apk")

class Stop(RuntimeError):
    """An expected, user-visible refusal. Never resume a write after this."""

def require(ok, message):
    if not ok:
        raise Stop(message)

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()

def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for b in iter(lambda: f.read(1024*1024), b""):
            h.update(b)
    return h.hexdigest()

def atomic(path: Path, data: bytes):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("wb", dir=path.parent, delete=False) as f:
        temp = Path(f.name)
        try:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        except BaseException:
            f.close()
            temp.unlink(missing_ok=True)
            raise
    temp.replace(path)

def fetch(path, url, expected=None, *, refresh=False, limit=250_000_000):
    path = Path(path)
    require(urlparse(url).scheme == "https", "Only HTTPS sources are accepted")
    if path.is_file() and not refresh:
        require(path.stat().st_size <= limit and (not expected or digest(path) == expected),
                f"Unexpected cached file: {path.name}. Move it aside first.")
        return path
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    curl = shutil.which("curl.exe" if os.name == "nt" else "curl")
    require(curl, "Install curl and make it available in PATH")
    fd, name = tempfile.mkstemp(dir=path.parent, suffix=".part")
    os.close(fd)
    tmp = Path(name)
    try:
        candidates = [url]
        if url == RELEASE + "boot-linux-auto.img":
            candidates.append("https://api.github.com/repos/minhtritt1996/picasso-linux/releases/assets/774229171")
        if url == INPUTS["iio.tar.gz"][1]:
            candidates.append("https://gitlab.freedesktop.org/hadess/iio-sensor-proxy/-/archive/3.9/iio-sensor-proxy-3.9.tar.gz")
        if url.startswith(ALPINE):
            candidates += [url.replace("dl-cdn.alpinelinux.org", mirror)
                           for mirror in ("mirrors.tuna.tsinghua.edu.cn", "mirrors.aliyun.com")]
            if os.environ.get("PICASSO_MIRROR") == "tuna":
                candidates = [candidates[1],candidates[2],candidates[0]]
        for site in candidates:
            headers = ["-H","Accept: application/octet-stream"] if site.startswith("https://api.github.com/") else []
            r = subprocess.run([curl, "-q", *headers, "--proto", "=https", "--proto-redir", "=https",
                                "--connect-timeout", "12", "--max-time", "240", "--retry", "1",
                                "--max-filesize", str(limit), "-fsSL", "-o", str(tmp), site],
                               stdin=subprocess.DEVNULL, stderr=subprocess.PIPE)
            if r.returncode == 0 and 0 < tmp.stat().st_size <= limit and (not expected or digest(tmp) == expected):
                tmp.replace(path)
                return path
        raise Stop(f"Download or checksum failed for {path.name}. Source: {url}")
    finally:
        tmp.unlink(missing_ok=True)

def pinned(name: str, cache=CACHE):
    expected, url = INPUTS[name]
    return fetch(cache / name, url, expected)
