"""Download only packages selected by Alpine's own signed apk solver."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import io
import re
import tarfile
from pathlib import Path
from .artifacts import ALPINE, BASE, CACHE, Stop, fetch, pinned, require, sha
from . import boot

REPOS = ("main", "community")
PHASES = ("sdk", "desktop")
TOKEN = r"[a-zA-Z0-9][a-zA-Z0-9+_.~-]*"
ROW = re.compile(r"^\(\s*(\d+)/(\d+)\) (?:Installing|Upgrading|Downgrading) ("+TOKEN+
                 r") \((?:"+TOKEN+r" -> )?("+TOKEN+r")\)$")
ARCH = "aarch64"
INDEX = "APKINDEX.tar.gz"

def location(repo, filename):
    require(repo in REPOS and re.fullmatch(TOKEN,filename),"Invalid package name")
    return f"{repo}/{ARCH}/{filename}"

def get_indexes(cache=CACHE, *, refresh=False):
    out = {}
    for repo in REPOS:
        rel = location(repo,INDEX)
        out[rel] = fetch(cache/"repo"/rel, ALPINE+rel, refresh=refresh,limit=16_000_000)
    return out

def read_index(idx):
    with tarfile.open(idx,mode="r:gz",ignore_zeros=True) as t:
        members = [m for m in t if m.name=="APKINDEX" and m.isfile()]
        require(len(members)==1 and members[0].size<64*1024*1024,"Unexpected apk index format")
        data = t.extractfile(members[0]).read().decode("utf-8")
    for entry in data.split("\n\n"):
        fields = {l[0]:l[2:] for l in entry.splitlines() if len(l)>2 and l[1]==":"}
        if "P" in fields:
            yield fields["P"],fields["V"],int(fields["S"]),int(fields["I"])

def selection(plan,indexes):
    # Called after apk --no-network has accepted these indexes with Alpine keys.
    available = {}
    for repo in REPOS:
        for name,version,size,installed in read_index(indexes[location(repo,INDEX)]):
            available.setdefault((name,version),(repo,size,installed))
    result,amount,count = {},0,None
    for raw in plan.splitlines():
        if not raw.startswith("("):
            continue
        m = ROW.fullmatch(raw.strip())
        require(m, f"Unexpected apk simulation line {raw[:100]}")
        pos,total,name,version = m.groups()
        require(int(pos)==len(result)+1 and (count is None or count==int(total)),"Incomplete apk simulation")
        count = int(total)
        require((name,version) in available,"The mirror changed. Refresh both indexes.")
        repo,size,unpacked = available[(name,version)]
        rel = location(repo,f"{name}-{version}.apk")
        require(rel not in result and 0<size<=250_000_000 and 0<=unpacked<=1_500_000_000,
                "Unexpected package size or duplicate")
        result[rel] = size
        amount += unpacked
    require(count == len(result) and 0<len(result)<=2000 and "OK:" in plan,"Incomplete package selection")
    require(sum(result.values()) < 2_000_000_000 and amount<3_400_000_000, "Package set exceeds RAM budget")
    return result

def downloads(selected,cache=CACHE):
    def download(rel):
        expected = selected[rel]
        dest = cache/"repo"/rel
        if dest.is_file() and dest.stat().st_size != expected:
            raise Stop(f"Wrong size for cached {rel}. Move it aside first.")
        f = fetch(dest, ALPINE+rel, limit=expected)
        require(f.stat().st_size==expected, f"Incomplete package {rel}")
        return f
    print(f"Fetching {len(selected)} packages ({sum(selected.values())//1048576} MiB).",flush=True)
    paths = {}
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = {rel:pool.submit(download,rel) for rel in selected}
        for i,(rel,f) in enumerate(futures.items(),1):
            paths[rel] = f.result()
            if i%100==0 or i==len(futures):
                print(f"  {i}/{len(futures)} APKs",flush=True)
    return paths

def archive(out, files):
    """Build a plain tar with only normal files and predictable modes."""
    with tarfile.open(out,"w",format=tarfile.USTAR_FORMAT) as t:
        for name,src in sorted(files.items()):
            require(not name.startswith("/") and ".." not in name.split("/") and "\\" not in name,
                    "Unsafe archive path")
            item=tarfile.TarInfo(name)
            if isinstance(src,bytes):
                item.size=len(src)
                t.addfile(item,io.BytesIO(src))
            else:
                require(src.is_file() and not src.is_symlink(), f"Unexpected input {name}")
                item.size=src.stat().st_size
                with src.open("rb") as f:
                    t.addfile(item,f)

def batches(paths, cap=48*1024*1024):
    group,total={},0
    for name,f in paths.items():
        size=f.stat().st_size
        if group and total+size>cap:
            yield group
            group,total={},0
        group[name]=f
        total+=size
    if group:
        yield group

# Ship only the reviewed support files. Editors, backups and personal files
# next to a script must never become part of the root filesystem or upload.
OVERLAY = {
    "apps": "app-start.sh browser.desktop cc-switch.desktop launcher.py open-web.py unpack.sh",
    "codex": "chatgpt.desktop codex-projects codex-terminal launcher.py maintenance.sh pin.py smoke-test.py xdg-open",
    "bin": "gnome-user picasso-firefox picasso-open-wifi picasso-rotation picasso-session picasso-wifi",
    "config": (
        "85-picasso-sensors.rules admin.rules firefox-esr-picasso.js gdm.conf gnome-env.sh gnome.settings "
        "inittab logind.conf NetworkManager.conf org.picasso.Rotation.service picasso-admin.desktop "
        "picasso.sudoers rc.xml rotation-autostart.desktop rotation.desktop xorg-fb.conf.in xorg-gpu.conf.in"
    ),
    "openssh": "00-picasso.conf dispatcher.sh openssh.py service.sh",
    "sbin": (
        "picasso-bluetooth picasso-bt-address picasso-control picasso-display picasso-lp "
        "picasso-modem-prepare picasso-modem-start picasso-network picasso-powerkey picasso-radio "
        "picasso-sensor-proxy picasso-sensors picasso-sensors-prepare picasso-serial picasso-shutdown "
        "picasso-sshd picasso-stability picasso-startup picasso-usb picasso-usb-link picasso-x11"
    ),
}

def overlay_files(*folders):
    root = BASE / "overlay"
    require(not root.is_symlink() and root.resolve()==root, "Use a regular overlay directory")
    files = {}
    for folder in folders:
        require(folder in OVERLAY, "Unknown overlay")
        for name in OVERLAY[folder].split():
            path = root / folder / name
            require(path.is_file() and not path.is_symlink() and path.resolve()==path,
                    f"Missing or linked overlay file: {folder}/{name}")
            files[folder+"/"+name] = path
    return files

def firmware_files(cache=CACHE):
    upstream = boot.upstream_files(cache)
    files = {}
    for part,expected in (("qcom/a650_sqe.fw","7db957e3d06bfc14998b3cd6eb6e076206446f897bd1224f19b14c365e7d5013"),
                          ("ath10k/WCN3990/hw1.0/firmware-5.bin","fef6539e0127579536bc977be57a90d018b83f2931fedc3a8870fbe38d6c4127")):
        content=upstream["lib/firmware/"+part]
        require(sha(content)==expected,"Unexpected upstream GPU or WLAN file")
        files[part]=content
    return files

def source_files(phase,cache=CACHE):
    require(phase in PHASES, "Unknown package phase")
    files={"alpine.tar.gz":pinned("alpine.tar.gz",cache),
           "packages.txt":BASE/"installer"/(phase+".txt")}
    tokens=files["packages.txt"].read_text().split()
    require(tokens and all(re.fullmatch(TOKEN,x) for x in tokens),"Invalid package list")
    if phase=="sdk":
        for name in ("iio.tar.gz","pd-mapper.tar.gz","patches.tar.gz","linux-7.3.5.tar.xz"):
            files["build/"+name]=pinned(name,cache)
        for name in ("build.sh","modules.sh","bootloader.c","gpu-check.c","paint.h","shell.c",
                     "wallpaper.c","iio-early-claim.patch"):
            files["build/"+name]=BASE/"support"/name
    else:
        for relative,path in overlay_files("sbin","bin","openssh","config").items():
            files["setup/overlay/"+relative]=path
        for name in ("configure.sh","vendor.sh","check-firmware.sh","transfer.sh"):
            files["setup/"+name]=BASE/"installer"/name
        files["setup/dock.zip"]=pinned("dock.zip",cache)
        for part,content in firmware_files(cache).items():
            files["firmware/"+part]=content
    return files
