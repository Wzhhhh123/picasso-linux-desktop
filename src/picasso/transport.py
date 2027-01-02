"""USB-only first pairing and SSH. No fallback to a LAN address."""
from __future__ import annotations
import json
from contextlib import contextmanager
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess as sp
import sys
import time
from .artifacts import BASE, PRIVATE, Stop, atomic, digest, require, sha
from .boot import key_line

STATE = PRIVATE / "device.json"
KEY = PRIVATE / "client"
BACKUP = PRIVATE / "original-boot.img"
RAM = PRIVATE / "trial.img"
UFS = PRIVATE / "desktop.img"

@contextmanager
def operation_lock(*, preparing=False):
    """Protect a pairing from concurrent state transitions across terminals."""
    if preparing:
        PRIVATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(PRIVATE.is_dir() and not PRIVATE.is_symlink(),
            "Run prepare in a private directory first. Never share .local.")
    if os.name!="nt":
        require(PRIVATE.stat().st_uid==os.getuid(),"Wrong owner of .local")
    path=PRIVATE/"operation.lock"
    require(not path.is_symlink() and (not path.exists() or path.is_file()),
            "Expected a local installer lock file")
    # Never unlink a lock while other processes may be opening it. Closing
    # this descriptor releases the OS lock, including after a crashed client.
    with path.open("a+b") as f:
        try:
            if os.name=="nt":
                import msvcrt
                f.seek(0)
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f.fileno(),fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise Stop("Cannot lock .local. Wait for any other installer or health check to exit.") from e
        yield

def run(args, *, timeout=60, data=None, source=None, sink=None):
    r = sp.run([str(x) for x in args], stdin=source if source is not None else
               (sp.DEVNULL if data is None else None), input=data,
               stdout=sp.PIPE if sink is None else sink, stderr=sp.PIPE,timeout=timeout)
    if r.returncode:
        details = (r.stderr or b"").decode("utf8","replace")[-650:].strip()
        raise Stop(f"{Path(args[0]).name} exited with code {r.returncode}. {details}")
    return r.stdout or b""

def executable(name):
    f = shutil.which(name)
    if name=="fastboot" and not f:
        local = PRIVATE / "platform-tools" / ("fastboot.exe" if os.name=="nt" else "fastboot")
        f = local if local.is_file() else None
    require(f, f"Install {name} in PATH")
    return str(f)

def save(state):
    atomic(STATE,(json.dumps(state,indent=2,sort_keys=True)+"\n").encode())

def require_verified_desktop(state):
    """An earlier trial cannot authorize add-ons after an attempted boot write."""
    expected = state.get("desktop_sha")
    require(state.get("installed") and expected and state.get("verified")==state.get("tested")==expected,
            "Verify the installed desktop first")
    if state.get("flash_attempt") or state.get("flashed"):
        require(state.get("flash_attempt") and state.get("flashed") and state.get("readback")==expected,
                "Run verify after flashing boot to check the running desktop and read back the image")

def load():
    require(STATE.is_file(),"Run prepare first. Keep the generated .local directory private.")
    state = json.loads(STATE.read_text(encoding="utf8"))
    require(isinstance(state,dict) and state.get("system","alpine") in ("alpine","ubuntu"),
            "Unknown system in device.json")
    require(re.fullmatch("[a-f0-9]{32}",state["installer"]), "Invalid local state")
    require(KEY.is_file() and not KEY.is_symlink(), "Pairing key missing")
    for k in ("part","boot_id","boot_part","filesystem","test_boot_id","staged"):
        if k in state:
            require(isinstance(state[k],str) and re.fullmatch("[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}",state[k]),
                    "Invalid ID for "+k)
    for k in ("trial_sha","desktop_sha","boot_hash","unit","verified","tested","readback"):
        if k in state:
            require(isinstance(state[k],str) and re.fullmatch("[a-f0-9]{64}",state[k]),"Invalid hash for "+k)
    for k in ("installed","write_attempt","flashed","flash_attempt"):
        require(k not in state or state[k] is True, "Invalid local state for "+k)
    return state

def public():
    pub = key_line(KEY.with_suffix(".pub").read_text(encoding="utf8"))
    derived = key_line(run([executable("ssh-keygen"),"-y","-f",KEY]).decode())
    require(derived == pub,"Wrong .local keypair")
    return pub

def make_key():
    PRIVATE.mkdir(mode=0o700,parents=True,exist_ok=True)
    require(not PRIVATE.is_symlink(),"Use a private, non-symlink .local folder")
    if os.name!="nt":
        require(PRIVATE.stat().st_uid == os.getuid(),"Wrong owner of .local")
        PRIVATE.chmod(0o700)
    if not KEY.exists():
        require(not KEY.with_suffix(".pub").exists() and not STATE.exists(),"Do not replace an existing pairing")
        run([executable("ssh-keygen"),"-q","-t","ed25519","-N","","-C","picasso-usb","-f",KEY])
    return public()

def check_file(p, expected, n=None):
    require(p.is_file() and not p.is_symlink() and (n is None or p.stat().st_size==n) and
            digest(p)==expected, f"Missing or modified {p.name}, stopped")

def fastboot_identity(state, *, flash=False):
    tool = executable("fastboot")
    rows = run([tool,"devices"],timeout=12).decode("ascii","replace").strip().splitlines()
    require(len(rows)==1 and re.fullmatch(r"[A-Za-z0-9._-]+\s+fastboot\s*",rows[0]),
            "Connect exactly one unlocked phone in bootloader fastboot mode")
    serial = rows[0].split()[0]
    tag = sha(serial.encode())
    require(state.get("unit",tag)==tag,"The fastboot phone changed")
    args = [tool,"-s",serial]
    def var(key):
        r = sp.run([*args,"getvar",key],stdin=sp.DEVNULL,stdout=sp.PIPE,stderr=sp.STDOUT,timeout=12)
        text = r.stdout.decode("ascii","replace")
        fields = re.findall(r"(?m)^\s*(?:\(bootloader\)\s*)?"+re.escape(key)+r":\s*(\S+)\s*$",text)
        require(r.returncode==0 and len(fields)==1, f"Cannot verify fastboot {key}")
        return fields[0]
    for key, expected in (("product","picasso"),("unlocked","yes"),("is-userspace","no")):
        require(var(key)==expected, f"Unexpected fastboot {key}, need {expected}")
    if flash:
        require("unit" in state,"First boot the trial image")
        require(int(var("partition-size:boot"),0) == 134217728,"Boot size mismatch")
        require(var("battery-soc-ok") == "yes","Bootloader reports insufficient battery for flashing")
    return args, tag

def boot_once(state, persistent=False):
    path, field = (UFS,"desktop_sha") if persistent else (RAM,"trial_sha")
    check_file(path,state[field])
    args,unit = fastboot_identity(state)
    if "unit" not in state:
        require(not persistent,"Trial device missing")
        state["unit"] = unit
        save(state)
    print("Temporarily starting", path.name, flush=True)
    run([*args,"boot",path],timeout=150)

def parse_report(report, install_id):
    report = report.replace("\r","")
    require("Redmi K30 5G / picasso RAM Linux" in report and "SSH running" in report and
            "Active root:" not in report, "Not in the temporary installer")
    tags = set(re.findall(r"(?m)^Installer ([0-9a-f]{32})$",report))
    require(tags == {install_id},"The running trial image belongs to a different installation")
    keys = set(re.findall(r"(?m)^(ssh-ed25519 [a-zA-Z0-9+/]{68})(?: |$)",report))
    require(len(keys)==1,"Missing or ambiguous host key on the USB serial port")
    return key_line(keys.pop())

def linux_link(need_key):
    import termios
    import select
    import tty
    def physical(location):
        for p in location.resolve().parents:
            if (p/"idVendor").exists() and (p/"idProduct").exists():
                if (p/"idVendor").read_text().strip()=="1d6b" and (p/"idProduct").read_text().strip()=="0104":
                    return p
        return None
    links = [(p, physical(p)) for p in Path("/sys/class/net").glob("*")
             if (p/"address").read_text().strip()=="02:00:00:00:00:01" and physical(p)]
    require(len(links)==1,"Connect exactly one Picasso NCM adapter (host MAC 02:00:00:00:00:01)")
    net,device = links[0]
    idx = socket.if_nametoindex(net.name)
    if not need_key:
        return idx,""
    ports = [p for p in Path("/sys/class/tty").glob("ttyACM*") if physical(p)==device]
    require(len(ports)==1,"No matching ACM port. Check USB permissions and drivers.")
    fd = os.open("/dev/"+ports[0].name,os.O_RDWR|os.O_NONBLOCK|os.O_NOCTTY)
    try:
        old = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            termios.tcflush(fd,termios.TCIFLUSH)
            report = bytearray()
            until = time.monotonic()+14
            while time.monotonic()<until and len(report)<16384:
                os.write(fd,b"PICASSO-STATUS\n")
                time.sleep(.4)
                if select.select([fd],[],[],.4)[0]:
                    report.extend(os.read(fd,4096))
                    if b"SSH running" in report and b"ssh-ed25519 " in report:
                        break
            return idx, report.decode("ascii","replace")
        finally:
            termios.tcsetattr(fd,termios.TCSANOW,old)
    finally:
        os.close(fd)

def usb_link(need_key):
    if os.name=="nt":
        ps = (BASE/"installer/pair.ps1").read_text(encoding="ascii")
        command = "& {\n"+ps+"\n}"+(" -NeedKey" if need_key else "")
        report = run([executable("powershell.exe"),"-NoLogo","-NoProfile","-NonInteractive","-Command",command],
                     timeout=42).decode("ascii","replace")
        matches = re.findall(r"(?m)^IFINDEX=([0-9]+)\s*$",report)
        require(len(matches)==1, "Windows did not find one NCM interface")
        return int(matches[0]),report
    return linux_link(need_key)

def ssh_options(hosts, alias, connect_timeout=8):
    require(hosts.is_file() and not hosts.is_symlink(), "Missing verified USB host key")
    known = hosts.as_posix()
    require(not any(x in known for x in ('"',"\n","\r","%","$")), "Move the project to a simpler path")
    return [executable("ssh"),"-F","none","-o","BatchMode=yes","-o","IdentityAgent=none",
            "-o","IdentitiesOnly=yes","-o","StrictHostKeyChecking=yes","-o","UpdateHostKeys=no",
            "-o","HostKeyAlias="+alias,"-o",'UserKnownHostsFile="'+known+'"',
            "-o","GlobalKnownHostsFile=none","-o","ConnectTimeout="+str(connect_timeout),
            "-o","ServerAliveInterval=10","-o","ServerAliveCountMax=5","-i",str(KEY)]


def serial_shell(state):
    """Allow a single interactive recovery session, never a write workflow."""
    require(state.get("system")=="ubuntu" and state.get("installed"),
            "Serial recovery requires a previously paired Ubuntu installation")
    require(re.fullmatch("[a-f0-9]{32}", state["installer"]), "Invalid installation ID")
    host = PRIVATE/"ufs.hosts"
    args = ssh_options(host, "picasso-ufs", 35)
    require(host.read_text(encoding="ascii").strip()=="picasso-ufs "+key_line(state["ufs_key"]),
            "Mismatched USB host key. No automatic pairing in serial mode.")
    if os.name == "nt":
        proxy = "pwsh.exe -NoLogo -NoProfile -NonInteractive -File ./serial.ps1"
        executable("pwsh.exe")
    else:
        proxy = "python3 -IB ./serial-linux.py"
        executable("python3")
    folder = BASE/"installer"
    bridge = folder/proxy.split()[-1]
    require(bridge.is_file() and not bridge.is_symlink() and folder.resolve()==folder,
            "Missing or linked serial bridge")
    args.extend(["-o", "ProxyCommand="+proxy])
    if sys.stdin.isatty() and sys.stdout.isatty():
        args.append("-t")
    args.extend(["root@picasso-ufs", 'test -s /etc/picasso-ubuntu && test -s /etc/picasso-root && '
                 'test "$(cat /etc/picasso-install)" = '+state["installer"]+' && exec /bin/bash -l'])
    return sp.call(args, cwd=folder)


class Remote:
    def __init__(self,state,mode="ram",*,pair=False):
        require(mode in ("ram","ufs") and (not pair or mode=="ram"),"Invalid transport")
        self.hosts = PRIVATE/(mode+".hosts")
        idx, report = usb_link(pair)
        require(0<idx<2**31,"Invalid NCM interface")
        alias = "picasso-"+mode
        if pair:
            pub = parse_report(report,state["installer"])
            atomic(self.hosts,(alias+" "+pub+"\n").encode())
        self.args = ssh_options(self.hosts,alias)+["root@fe80::7250%"+str(idx)]
        marker = "test \"$(cat /etc/picasso-install)\" = "+state["installer"]
        marker += " && test -e /run/picasso-ram-only" if mode=="ram" else " && test -f /etc/picasso-root"
        if mode == "ufs":
            marker += " && test -s /etc/picasso-ubuntu" if state.get("system") == "ubuntu" else " && test -e /etc/alpine-release"
        self.call(marker)
    def call(self,cmd,**kw):
        return run([*self.args,cmd],**kw)
    def text(self,cmd,**kw):
        return self.call(cmd,**kw).decode("utf8","replace").strip()
    def send(self,path,dest):
        require(re.fullmatch(r"/run/[a-zA-Z0-9._/-]+",dest) and ".." not in dest,"Bad upload path")
        expected = digest(path)
        msg = ("set -eu; umask 077; t=$(mktemp "+dest+".XXXXXXXX); trap 'rm -f \"$t\"' EXIT; "
               f"cat >\"$t\"; echo \"{expected}  $t\" |sha256sum -c - >/dev/null; mv -f \"$t\" {dest}")
        with path.open("rb") as f:
            self.call(msg,source=f,timeout=1200)
    def shell(self):
        return sp.call([*self.args])
