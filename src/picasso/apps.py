"""Optional, private ARM64 GUI setup. No application payloads are in this repo."""
from __future__ import annotations
from pathlib import Path
import secrets
from .artifacts import BASE, CACHE, fetch, require, digest, Stop
from .transport import Remote, require_verified_desktop
from .packages import overlay_files

INPUTS={
    "base.tgz":("a91d5a93010193712d346d761372b7c9db6dfcf093893161c64ca107f05914f2",
                "https://cdimage.ubuntu.com/ubuntu-base/releases/24.04/release/ubuntu-base-24.04.5-base-arm64.tar.gz"),
    "codex.deb":("d4ff99652f15abe1568dbf296e83f65ed5098fdb70950005725a44de2df73965",
                 "https://persistent.oaistatic.com/codex-app-prod/linux/deb/pool/main/c/chatgpt/chatgpt_26.1218.102019_arm64.deb"),
    "cc.AppImage":("be179215950e1c96131a7162ba186b6fffef2b49d6944915d8ada365e7f59989",
                   "https://github.com/farion1231/cc-switch/releases/download/v4.0.66/CC-Switch-v4.0.66-Linux-arm64.AppImage")
}
ALTERNATE={
    "codex.deb":"https://persistent.oaistatic.com/codex-app-prod/linux/deb/latest/chatgpt_arm64.deb",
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
        if dest.exists() or name not in ALTERNATE:
            raise
        try:
            return fetch(dest,ALTERNATE[name],checksum,limit=650_000_000)
        except Stop as error:
            raise Stop("Cannot fetch the verified ARM64 "+name+". See docs/apps.md. No unverified file will run.") from error

def install_apps(state,args):
    require_verified_desktop(state)
    ubuntu = state.get("system") == "ubuntu"
    if ubuntu:
        from . import noble, boot
        require(state.get("release")==noble.TAG and state.get("touch")=="FW01" and not args.tuna,
                "Ubuntu apps install offline. Use the matching installer without --tuna.")
    r=Remote(state,"ufs")
    if ubuntu:
        r.call('set -eu; test "$(uname -r)" = '+boot.R3_RELEASE+
               '; test -s /etc/picasso-ubuntu; test ! -e /usr/lib/chatgpt; '
               'test ! -e /usr/local/libexec/picasso/cc-switch; '
               'timeout 20 /usr/local/lib/picasso-checks/system.py --all >/dev/null')
    r.call("set -eu; test ! -e /opt/picasso/ubuntu; test -S /run/user/1000/wayland-0; "
           "test $(df -Pk /opt |awk 'NR==2{print $4}') -gt 9500000; test $(cat /sys/kernel/rcu_stall_count) = 0")
    inputs={k:resolve(k,local) for k,local in [("codex.deb",args.codex_deb),("cc.AppImage",args.cc_appimage)]}
    if ubuntu:
        inputs["apps.sh"]=BASE/"installer/noble-apps.sh"
    else:
        inputs["base.tgz"]=resolve("base.tgz",None)
        inputs.update(overlay_files("apps","codex"))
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
    if ubuntu:
        unit="picasso-"+path.split("/")[-1]
        r.call(f"cd {path} && chmod 700 apps.sh && systemd-run --quiet --unit={unit} "
               f"--working-directory={path} -p PrivateNetwork=yes "
               f"-p StandardOutput=append:{path}/install.log -p StandardError=inherit "
               f"/bin/bash {path}/apps.sh")
        print("Installing in an offline systemd service. Do not reboot. Unit:",unit,flush=True)
    else:
        mirror="tuna" if args.tuna else "ubuntu"
        cmd=f"cd {path} && chmod 755 apps.sh && (nohup setsid ./apps.sh {mirror} </dev/null >install.log 2>&1 &)"
        r.call(cmd)
        print("Installing via the phone's Internet connection. Do not reboot.",flush=True)
    print("If USB drops, use the status instructions in docs/apps.md.")
    print(r.text(f"cd {path}; for i in $(seq 1 900); do "
                 "if test -s status; then tail -8 install.log; test \"$(cat status)\" = ok || "
                 "{ tail -14 install.log >&2;exit 1; };exit 0;fi;sleep 4;done;exit 3",timeout=3700))
