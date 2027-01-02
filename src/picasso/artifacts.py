"""Pinned build inputs. All personal state and downloaded files stay outside git."""
from __future__ import annotations
import hashlib
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from http.client import HTTPException
import threading
import time
from urllib.request import Request, HTTPRedirectHandler, build_opener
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

# Transfer sizes for the large, SHA-256 pinned inputs. The digest remains
# authoritative. Signed-release redirect URLs live only in this process.
LARGE_INPUTS = {
    INPUTS["boot223.img"][0]: 22_358_016,
    INPUTS["linux-7.3.5.tar.xz"][0]: 162_459_524,
    "a91d5a93010193712d346d761372b7c9db6dfcf093893161c64ca107f05914f2": 29_936_675,
    "be179215950e1c96131a7162ba186b6fffef2b49d6944915d8ada365e7f59989": 104_909_320,
    "d4ff99652f15abe1568dbf296e83f65ed5098fdb70950005725a44de2df73965": 526_147_590,
}

class SecureRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        require(urlparse(newurl).scheme=="https","Unencrypted download redirect refused")
        return super().redirect_request(req,fp,code,msg,headers,newurl)

class DownloadLocal(threading.local):
    @property
    def opener(self):
        if not hasattr(self,"_opener"):
            self._opener=build_opener(SecureRedirect())
        return self._opener

_downloader=DownloadLocal()

def retrieve(path, url, limit):
    """Use the system HTTPS settings, reject oversized or truncated files."""
    require(urlparse(url).scheme=="https","HTTPS required")
    headers={"User-Agent":"PicassoLinux-SourceFetcher/1","Accept-Encoding":"identity"}
    if url.startswith("https://api.github.com/"):
        headers["Accept"]="application/octet-stream"
    try:
        with _downloader.opener.open(Request(url,headers=headers),timeout=30) as res:
            if res.status!=200 or urlparse(res.url).scheme!="https":
                return False
            length=int(res.headers.get("Content-Length","-1"))
            if length>limit or length==0 or length < -1:
                return False
            used=0
            with path.open("wb") as dest:
                while True:
                    part=res.read(min(limit-used+1,256*1024))
                    if not part:break
                    used+=len(part)
                    if used>limit:return False
                    dest.write(part)
        return used>0 and length in (-1,used)
    except (OSError,HTTPException,Stop,ValueError):
        return False

CHUNK = 2*1024*1024
MAX_RANGED = 960_000_000  # Includes the compressed Ubuntu desktop.

class RangeCache:
    """Keep complete HTTP ranges across interruptions, never signed URLs.
    Each record has a local integrity check for resuming. Only the pinned
    whole-file digest is trusted when moving the download into place.
    """
    def __init__(self, dest, expected, size, chunk=CHUNK):
        require(len(expected)==64 and all(c in "0123456789abcdef" for c in expected),
                "Invalid download digest")
        require(0 < size <= MAX_RANGED and 0 < chunk <= 8*1024*1024, "Invalid cache size")
        self.dir = dest.parent / f".{expected}.{chunk}.parts"
        self.chunk, self.size = chunk, size
        self.dir.mkdir(mode=0o700,exist_ok=True)
        require(self.dir.resolve()==self.dir.absolute() and not self.dir.is_symlink(),
                "Use a regular local download cache")
        self.saved = 0

    def path(self, pos):
        require(0<=pos<self.size and pos%self.chunk==0, "Invalid range offset")
        return self.dir / f"{pos:09d}.part"

    def read(self, pos):
        p = self.path(pos)
        n = min(self.chunk,self.size-pos)
        if not p.is_file() or p.is_symlink() or p.stat().st_size!=n+32:
            return None
        b = p.read_bytes()
        if len(b)==n+32 and hashlib.sha256(b[32:]).digest()==b[:32]:
            self.saved += 1
            return b[32:]
        return None

    def put(self,pos,data):
        require(len(data)==min(self.chunk,self.size-pos), "Incomplete cached range")
        atomic(self.path(pos),hashlib.sha256(data).digest()+data)
        self.saved += 1

    def discard(self):
        for pos in range(0,self.size,self.chunk):
            p = self.path(pos)
            if p.is_file() and not p.is_symlink():
                p.unlink(missing_ok=True)
        try:
            self.dir.rmdir()
        except OSError:
            pass  # Do not erase other contents.
        self.saved = 0

def ranged(path, url, size, *, chunk=CHUNK, cache=None):
    """Bounded requests for slow release/CDN links. Check each HTTP range.
    Caller still has to verify the final SHA-256 before installing the file.
    """
    require(0 < chunk <= 8*1024*1024 and 0 < size <= MAX_RANGED, "Bad chunked input size")
    require(urlparse(url).scheme=="https","HTTPS required")
    errors=(OSError,HTTPException,Stop,ValueError)
    def block(uri,start):
        last=min(start+chunk,size)-1
        headers={"Accept":"application/octet-stream","Accept-Encoding":"identity",
                 "User-Agent":"PicassoLinux-SourceFetcher/1","Range":f"bytes={start}-{last}"}
        for attempt in range(3):
            try:
                request=Request(uri,headers=headers)
                with _downloader.opener.open(request,timeout=28) as res:
                    require(res.status==206 and urlparse(res.url).scheme=="https","No HTTPS range support")
                    require(res.headers.get("Content-Range")==f"bytes {start}-{last}/{size}",
                            "Wrong HTTP range or changed asset")
                    require(res.headers.get("Content-Encoding","identity").lower()=="identity",
                            "Unexpected content encoding")
                    payload=res.read(last-start+2)
                    require(len(payload)==last-start+1,"Incomplete HTTP range")
                    return res.url,payload
            except Stop:
                raise
            except errors:
                if attempt==2:raise
                time.sleep(1+attempt)
    try:
        if cache is not None:
            require(cache.size==size and cache.chunk==chunk,"Download cache size mismatch")
            cache.saved=0
        total=0
        with path.open("wb") as out, ThreadPoolExecutor(max_workers=3) as pool:
            blocks=range(0,size,chunk)
            if cache is None:
                it=iter(blocks)
            else:
                pending=[]
                for pos in blocks:
                    b=cache.read(pos)
                    if b is None:
                        pending.append(pos)
                    else:
                        out.seek(pos)
                        out.write(b)
                        total+=len(b)
                it=iter(pending)

            def received(pos,data):
                nonlocal total
                if cache is not None:
                    cache.put(pos,data)
                out.seek(pos)
                out.write(data)
                total+=len(data)
                if total//(20*1048576)!=(total-len(data))//(20*1048576) or total==size:
                    print(f"  {total//1048576}/{size//1048576} MiB received",flush=True)

            pos=next(it,None)
            if total:
                print(f"  {total//1048576} MiB recovered from local ranges",flush=True)
            if pos is not None:
                direct,first=block(url,pos)
                received(pos,first)
                current={}
                while True:
                    while len(current)<3:
                        off=next(it,None)
                        if off is None:break
                        current[pool.submit(block,direct,off)]=off
                    if not current:break
                    done,_=wait(current,return_when=FIRST_COMPLETED)
                    for fut in done:
                        pos=current.pop(fut)
                        _,data=fut.result()
                        received(pos,data)
        return total==size and path.stat().st_size==size
    except errors:
        # Fall back to ordinary curl or the next pinned URL, never to an
        # unverified file. Do not echo expiring CDN links from exceptions.
        return False


def fetch(path, url, expected=None, *, refresh=False, limit=250_000_000, size=None):
    path = Path(path)
    require(urlparse(url).scheme == "https", "Only HTTPS sources are accepted")
    require(not path.is_symlink(), "Refusing a linked download file")
    if size is not None:
        require(expected and 0 < size <= min(limit, MAX_RANGED), "Unexpected pinned input size")
    if path.is_file() and not refresh:
        require(path.stat().st_size <= limit and (size is None or path.stat().st_size == size)
                and (not expected or digest(path) == expected),
                f"Unexpected cached file: {path.name}. Move it aside first.")
        return path
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    curl = shutil.which("curl.exe" if os.name == "nt" else "curl")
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
        size=size or LARGE_INPUTS.get(expected)
        cache=None
        def accept():
            require(not size or tmp.stat().st_size == size, "Unexpected release file size")
            tmp.replace(path)
            if cache is not None:
                cache.discard()
            return path

        if size:
            require(size<=limit, "File larger than download limit")
            cache=RangeCache(path,expected,size)
            for attempt in range(3):
                for site in candidates:
                    if ranged(tmp,site,size,cache=cache):
                        if digest(tmp)==expected:
                            return accept()
                        # Never reuse ranges from an inconsistent whole file.
                        cache.discard()
                        cache=RangeCache(path,expected,size)
                if not cache.saved:
                    break
                if attempt<2:
                    print("  Range interrupted. Retrying missing data only.",flush=True)
                    time.sleep(2+attempt)
        for site in candidates:
            if retrieve(tmp,site,limit) and (not expected or digest(tmp)==expected):
                return accept()
        require(curl, "HTTPS download failed. Install curl for the fallback.")
        for site in candidates:
            headers = ["-H","Accept: application/octet-stream"] if site.startswith("https://api.github.com/") else []
            r = subprocess.run([curl, "-q", *headers, "--proto", "=https", "--proto-redir", "=https",
                                "--connect-timeout", "12", "--max-time", "240", "--retry", "1",
                                "--max-filesize", str(limit), "-fsSL", "-o", str(tmp), site],
                               stdin=subprocess.DEVNULL, stderr=subprocess.PIPE)
            if r.returncode == 0 and 0 < tmp.stat().st_size <= limit and (not expected or digest(tmp) == expected):
                return accept()
        raise Stop(f"Download or checksum failed for {path.name}. Source: {url}")
    finally:
        tmp.unlink(missing_ok=True)

def pinned(name: str, cache=CACHE):
    expected, url = INPUTS[name]
    return fetch(cache / name, url, expected)
