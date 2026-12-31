"""Optional, private ARM64 GUI setup. No application payloads are in this repo."""
from __future__ import annotations
from pathlib import Path
import secrets
from .artifacts import BASE, CACHE, fetch, require, digest, Stop
from .transport import Remote

INPUTS={
    "base.tgz":("a91d5a93010193712d346d761372b7c9db6dfcf093893161c64ca107f05914f2",
                "https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/ubuntu-base-24.04.5-base-arm64.tar.gz"),
    "codex.deb":("d4ff99652f15abe1568dbf296e83f65ed5098fdb70950005725a44de2df73965",
                 "https://persistent.oaistatic.com/codex-app-prod/linux/deb/latest/chatgpt_arm64.deb"),
    "cc.AppImage":("be179215950e1c96131a7162ba186b6fffef2b49d6944915d8ada365e7f59989",
                   "https://github.com/farion1231/cc-switch/releases/download/v4.0.66/CC-Switch-v4.0.66-Linux-arm64.AppImage")
}
ALTERNATE={
    "cc.AppImage":"https://api.github.com/repos/farion1231/cc-switch/releases/assets/972688325",
    "base.tgz":"https://mirrors.tuna.tsinghua.edu.cn/ubuntu-cdimage/ubuntu-base/releases/24.04/release/ubuntu-base-24.04.5-base-arm64.tar.gz",
}

def resolve(name,local):
    checksum,url=INPUTS[name]
    if local:
        p=Path(local)
        require(p.is_file() and not p.is_symlink() and digest(p)==checksum, "Not the verified ARM64 "+name)
        return p
    dest=CACHE/"apps"/name
    try:
        return fetch(dest,url,checksum,limit=650_000_000)
    except Stop:
        if name not in ALTERNATE:
            raise Stop("The official latest link may have changed. See docs/apps.md. No unverified DEB will be run.")
        return fetch(dest,ALTERNATE[name],checksum,limit=650_000_000)

def install_apps(state,args):
    require(state.get("installed") and state.get("verified"), "Verify your installed GNOME desktop first")
    r=Remote(state,"ufs")
    r.call("set -eu; test ! -e /opt/picasso/ubuntu; test -S /run/user/1000/wayland-0; "
           "test $(df -Pk /opt |awk 'NR==2{print $4}') -gt 9500000; test $(cat /sys/kernel/rcu_stall_count) = 0")
    inputs={k:resolve(k,local) for k,local in [("base.tgz",None),("codex.deb",args.codex_deb),
                                               ("cc.AppImage",args.cc_appimage)]}
    for folder in ("apps","codex"):
        for f in (BASE/"overlay"/folder).iterdir():
            if f.is_file() and not f.name.startswith("."):
                inputs[folder+"/"+f.name]=f
    inputs["apps.sh"]=BASE/"installer/apps.sh"
    path="/var/lib/picasso/app-"+secrets.token_hex(8)
    r.call("set -eu; umask 077; mkdir "+path+"; mkdir "+path+"/apps "+path+"/codex")
    print("Uploading to the verified phone. Staging directory",path,flush=True)
    for name,p in inputs.items():
        dest=path+"/"+name
        require(all(c.isascii() and (c.isalnum() or c in "-._/") for c in name) and ".." not in name,
                "Unsafe app input")
        with p.open("rb") as source:
            r.call(f"set -eu; umask 077; cat >{dest}; echo '{digest(p)}  {dest}'|sha256sum -c -",
                   source=source,timeout=1200)
    # Run independently so a USB interruption cannot kill dpkg.
    mirror="tuna" if args.tuna else "ubuntu"
    cmd=f"cd {path} && chmod 755 apps.sh && (nohup setsid ./apps.sh {mirror} </dev/null >install.log 2>&1 &)"
    r.call(cmd)
    print("Installing via the phone's Internet connection. Do not reboot.",flush=True)
    print("If USB drops, use the status instructions in docs/apps.md.")
    print(r.text(f"cd {path}; for i in $(seq 1 900); do "
                 "if test -s status; then tail -8 install.log; test \"$(cat status)\" = ok || "
                 "{ tail -14 install.log >&2;exit 1; };exit 0;fi;sleep 4;done;exit 3",timeout=3700))
