"""State transitions for installation. A RAM trial never implies consent to writes."""
from __future__ import annotations
import getpass
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import time
import uuid
from .artifacts import (BASE, PRIVATE, CACHE, BOOT_INPUTS, INPUTS, Stop, atomic, digest, pinned, require)
from . import boot, noble, packages
from .transport import (BACKUP, STATE, RAM, UFS, Remote, boot_once, check_file, executable,
                        fastboot_identity, load, make_key, public, run, save)

INST = BASE/"installer"
BUILD = "/run/picasso-build"
UUID = r"[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}"

def parse_values(out):
    values={}
    for line in out.splitlines():
        k,sep,v=line.partition("=")
        require(sep and k not in values and re.fullmatch(r"[a-z_]+",k), "Invalid device report")
        values[k]=v
    return values

def valid_report(info):
    require(info["layout"]=="picasso-128-ufs","Wrong UFS layout")
    for key in ("boot_id","part","boot_part"):
        require(re.fullmatch(UUID,info[key]) and uuid.UUID(info[key]).int!=0, f"Invalid {key}")
    require(info["part"] != info["boot_part"], "Duplicate partition ID")
    require(re.fullmatch("[0-9a-f]{64}",info["boot_hash"]), "Invalid boot digest")
    require(0<=int(info["battery"])<=100 and -40000<int(info["temp"])<110000, "Bad sensor report")
    require(2000000<=int(info["voltage_uv"])<=4800000,"Missing or invalid battery voltage")
    return info

def report(remote,state,*,same_boot=False):
    require("unit" in state, "Start with trial to bind this installation to one fastboot device")
    text=remote.text("sh -s -- "+state["installer"],data=boot.script("probe.sh"),timeout=100)
    info=valid_report(parse_values(text))
    require(info["installer"]==state["installer"],"Wrong installer")
    for key in ("part","boot_part","boot_hash"):
        require(key not in state or state[key]==info[key], f"Device or boot changed ({key})")
    if same_boot:
        require(state["boot_id"]==info["boot_id"], "Phone rebooted. RAM stage expired.")
        check_file(BACKUP,info["boot_hash"],134217728)
        require(int(info["memory"])>=6600000, "Only the tested 8 GiB RAM model can install")
        require(int(info["battery"])>=50 and 0<int(info["temp"])<55000,
                "Charge to at least 50% and let the phone cool below 55 C")
        require(3600000<int(info["voltage_uv"])<=4450000,
                "Battery voltage outside the installation range. Check the battery and USB power.")
    return info

def prepare(ram_only=False, *, ubuntu=False):
    executable("ssh")
    system = "ubuntu" if ubuntu else "alpine"
    if STATE.exists():
        status=load()
        require(status.get("system","alpine")==system and
                (not ubuntu or status.get("release")==noble.TAG),
                "Use the same OS and release as before, or unpack a separate fresh installer directory.")
        check_file(RAM,status["trial_sha"])
        public()
    else:
        require(not BACKUP.exists() and not UFS.exists() and not RAM.exists(),"Preserve the existing .local folder")
        pub=make_key()
        status={"installer":secrets.token_hex(16), "system":system}
        if ubuntu:
            status["release"]=noble.TAG
        for item in BOOT_INPUTS:
            print("Checking",item,flush=True)
            pinned(item)
        status["trial_sha"]=boot.build(RAM,pub,status["installer"])
        save(status)
    print("Trial image verified. Keep .local private and backed up.")
    print("Selected desktop:", "Ubuntu 24.04 LTS / picasso r3" if ubuntu else "Alpine 3.25 / boot223")
    if ubuntu:
        if not ram_only:
            noble.assets()
        return
    if not ram_only:
        for name in INPUTS:
            if name not in BOOT_INPUTS:
                print("Checking",name,flush=True)
                pinned(name)
        packages.get_indexes()

def inspect(state):
    require("installed" not in state and "write_attempt" not in state,"Use verify or consult recovery.md")
    r=Remote(state,pair=True)
    info=report(r,state)
    print("USB paired. Verified picasso and 128 GB layout.")
    print(f"Memory {int(info['memory'])//1024} MiB, battery {info['battery']}%, SoC {int(info['temp'])/1000:.1f} C.")
    print(f"Battery {int(info['voltage_uv'])/1000000:.3f} V. The gauge does not report cell temperature.")
    if not BACKUP.exists():
        with tempfile.NamedTemporaryFile(dir=PRIVATE,delete=False) as dest:
            tmp=Path(dest.name)
            try:
                r.call("cat /dev/sde55",sink=dest,timeout=240)
                dest.flush()
                os.fsync(dest.fileno())
                dest.close()
                check_file(tmp,info["boot_hash"],134217728)
                require(not BACKUP.exists(),"Boot backup already exists")
                tmp.replace(BACKUP)
            finally:
                dest.close()
                tmp.unlink(missing_ok=True)
    check_file(BACKUP,info["boot_hash"],134217728)
    atomic(BACKUP.with_suffix(".img.sha256"),(info["boot_hash"]+"  "+BACKUP.name+"\n").encode())
    if state.get("boot_id")!=info["boot_id"]:
        for k in ("staged","desktop_sha","filesystem","verified","ufs_key","touch"):
            state.pop(k,None)
    state.update({k:info[k] for k in ("part","boot_part","boot_hash","boot_id")})
    save(state)
    print("Read back and verified original-boot.img (128 MiB). This does not back up userdata.")
    try:
        boot.find_touch(BACKUP.read_bytes())
        print("Verified FW01 found in your backup.")
    except Stop:
        print("To install, supply your own matching --stock-boot or --touch-fw to stage.")

def firmware(args):
    if args.upstream_fw03:
        print("Using upstream FW03. Touch is unverified with this panel. Test before flashing.")
        return boot.upstream_files()[boot.FWDIR+boot.TOUCH]
    path=args.stock_boot or args.touch_fw or BACKUP
    require(path.is_file() and path.stat().st_size<=160*1024*1024, "Expected a boot image or raw touch blob")
    return boot.find_touch(path.read_bytes())

def send_tar(r,path,files,name):
    packages.archive(path,files)
    try:
        r.send(path,BUILD+"/"+name+".tar")
    finally:
        path.unlink(missing_ok=True)

def stage(state,args):
    require("boot_id" in state and not any(k in state for k in ("write_attempt","installed","staged")),
            "Use inspect in a fresh RAM session first")
    check_file(BACKUP,state["boot_hash"],134217728)
    ubuntu = state.get("system") == "ubuntu"
    require(not getattr(args,"ubuntu",False) or ubuntu,"Use prepare --ubuntu in a fresh installer directory")
    if ubuntu:
        require(state.get("release")==noble.TAG, "Use the prepared edition of this installer")
        require(not args.upstream_fw03 and not args.refresh, "Ubuntu supports only FW01 and pinned release inputs")
    fw=firmware(args)
    if ubuntu:
        files=noble.sources(fw)
        inputs=noble.assets()
    r=Remote(state)
    report(r,state,same_boot=True)
    state["filesystem"]=str(uuid.uuid4())
    state["touch"]="FW01" if boot.sha(fw)==boot.FW01 else "FW03"
    options={"system":"ubuntu","r3_image":inputs["Image"].read_bytes()} if ubuntu else {}
    state["desktop_sha"]=boot.build(UFS,public(),state["installer"],fw,state["part"]+" "+state["filesystem"],**options)
    save(state)
    if ubuntu:
        pin = noble.assemble(r,state,inputs,files)
        atomic(PRIVATE/"ufs.hosts",("picasso-ufs "+pin+"\n").encode())
        state.update(ufs_key=pin,staged=state["boot_id"])
        save(state)
        print("Ubuntu prepared in RAM. Storage is still read-only. Back up all files before install.")
        return
    index=packages.get_indexes(refresh=args.refresh)
    # Check every fixed input before starting the potentially long RAM build.
    sources={phase:packages.source_files(phase) for phase in packages.PHASES}
    sources["desktop"]["firmware/novatek/"+boot.TOUCH.replace("03",state["touch"][-2:])]=fw
    for name in ("stage","install","job"):
        r.send(INST/(name+".sh"),"/run/"+name+".sh")
    r.send(BASE/"overlay/sbin/picasso-stability","/run/tune.sh")
    with tempfile.TemporaryDirectory(dir=PRIVATE) as d:
        tar=Path(d)/"send.tar"
        for phase in packages.PHASES:
            def step(op,timeout=90):
                return r.text("sh /run/stage.sh "+state["installer"]+" "+state["boot_id"]+" "+phase+" "+op,
                              timeout=timeout)
            print("Assembling",phase,"in RAM",flush=True)
            step("new")
            send_tar(r,tar,sources[phase],"source")
            send_tar(r,tar,index,"index")
            plan=step("open",180)
            selected=packages.selection(plan,index)
            paths=packages.downloads(selected)
            groups=list(packages.batches(paths))
            for i,b in enumerate(groups,1):
                print(f"  USB batch {i}/{len(groups)}",flush=True)
                send_tar(r,tar,b,"batch")
                step("unpack",240)
            print(step("packages",1800),flush=True)
            if phase=="sdk":
                print("Compiling the helpers and HID modules. Keep USB connected.",flush=True)
                print(step("compile",3600),flush=True)
            else:
                pin=boot.key_line(step("configure "+str(int(time.time())),600))
                atomic(PRIVATE/"ufs.hosts",("picasso-ufs "+pin+"\n").encode())
                state["ufs_key"]=pin
    state["staged"]=state["boot_id"]
    save(state)
    print("RAM stage ready. No disk writes yet. Back up all data before install.")

def confirm(phrase):
    require(sys.stdin.isatty() and sys.stdout.isatty(), "Interactive terminal required. No unattended disk writes.")
    require(input("Type exactly "+phrase+" to proceed:\n> ")==phrase, "Cancelled")

def password(who):
    p=getpass.getpass("New "+who+" password (hidden, at least 10 characters): ")
    require(10<=len(p)<=128 and p.isprintable() and ":" not in p, "Invalid password")
    require(getpass.getpass("Repeat "+who+" password: ")==p,"Passwords differ")
    return p

def install(state):
    require(state.get("staged") and state.get("staged")==state["boot_id"]
            and "write_attempt" not in state and "installed" not in state, "A fresh, successful RAM stage is required")
    require(uuid.UUID(state["filesystem"]).version==4 and re.fullmatch(UUID,state["filesystem"]),
            "Bad filesystem UUID")
    check_file(UFS,state["desktop_sha"])
    r=Remote(state)
    report(r,state,same_boot=True)
    ready=r.text("test -e /run/desktop-ready && test ! -e /run/install-started && "
                 "cat /run/picasso-build/root/setup/host.pub")
    require(boot.key_line(ready)==state["ufs_key"],"Staged host key changed")
    expected_phase = "ubuntu" if state.get("system")=="ubuntu" else "desktop"
    require(r.text("cat /run/picasso-build/phase")==expected_phase,"Staged operating system mismatch")
    if expected_phase=="ubuntu":
        require(state.get("release")==noble.TAG and state["touch"]=="FW01","Incompatible Ubuntu stage")
        for name in noble.TOOLS:
            require(r.text("sha256sum "+BUILD+"/root/setup/"+name).split()[0]==boot.sha(boot.script(name)),
                    "Ubuntu setup changed since staging")
    print("Selected system:", state.get("system","alpine"))
    print("WARNING: THIS ERASES ALL userdata (including Android files and apps) on this phone.")
    print("Target: Redmi K30 5G picasso /dev/sda34 114936492032 bytes. No rollback from the boot backup.")
    print("警告：将清空本机 userdata 全部数据。boot 备份无法恢复个人文件。")
    confirm("ERASE picasso userdata "+state["part"][-6:])
    user=password("picasso")
    root=password("root")
    require(user!=root,"Use different user and root passwords")
    report(r,state,same_boot=True)
    check_file(BACKUP,state["boot_hash"],134217728)
    check_file(UFS,state["desktop_sha"])
    for name in ("install.sh", "job.sh"):
        require(r.text("sha256sum /run/"+name).split()[0]==digest(INST/name),
                "The installer changed since staging")
    args=[state[k] for k in ("installer","boot_id","part","filesystem","boot_hash")]
    cmd="sh /run/job.sh start "+" ".join(args)+" erase-userdata-"+state["filesystem"]
    state["write_attempt"]=True
    save(state)
    print("Installing. Keep the phone powered. If USB disconnects, use status. Do not run install again.",flush=True)
    result=r.text(cmd,data=("root:"+root+"\npicasso:"+user+"\n").encode(),timeout=40)
    del root, user
    require(result=="started","Installation not acknowledged. Check status before doing anything else.")
    deadline=time.monotonic()+1800
    while time.monotonic()<deadline:
        if job_status(state,r,wait=True):
            return
    raise Stop("No final report yet. Keep the phone powered and use status.")

def job_status(state, remote=None, *,wait=False):
    """Observe only. Never submit another job, even if a first request was interrupted."""
    require(state.get("write_attempt"),"No installation was started")
    if state.get("installed"):
        print("Host record: userdata installed. Use verify on the running desktop.")
        return True
    r=remote if remote is not None else Remote(state)
    cmd=('set -eu; test "$(cat /proc/sys/kernel/random/boot_id)" = '+state["boot_id"]+
         '; test -f /run/picasso-job/state; ')
    if wait:
        cmd+=('for n in 1 2 3 4 5; do test "$(cat /run/picasso-job/state)" = working || break; sleep 2; done; ')
    current=r.text(cmd+'cat /run/picasso-job/state',timeout=32)
    if current=="working":
        print("Phone reports: working. Keep USB connected and do not reboot.",flush=True)
        return False
    require(current=="complete","Install did not finish. Do not reboot or retry. Read docs/recovery.md.")
    require(r.text("cat /run/install-complete")==state["filesystem"], "Completion marker mismatch")
    info=report(r,state)
    require(info["boot_id"]==state["boot_id"],"RAM session changed")
    state["installed"]=True
    save(state)
    print("Installation complete. Boot partition unchanged. Next: to-fastboot and test-boot.")
    return True

# The public summary is deliberately numeric. Reject extra fields so a raw
# diagnostic, device address or shell error cannot pass through as a sample.
COUNTERS = ("uptime","mem_mib","battery","soc_mc","rcu","ext","gpu","stuck",
            "deauth","wlan_timeout","bt_inputs","gnome")

def health_sample(raw):
    values=parse_values(raw)
    require(set(values)==set(COUNTERS)|{"boot_id"} and re.fullmatch(UUID,values["boot_id"]),
            "Unexpected fields in health report")
    for k in COUNTERS:
        require(re.fullmatch(r"-?[0-9]{1,12}" if k=="soc_mc" else r"[0-9]{1,12}",values[k]),
                "Invalid health counter")
    counts={k:int(values[k]) for k in COUNTERS}
    require(counts["gnome"] in (0,1) and counts["battery"]<=100 and -40000<counts["soc_mc"]<110000,
            "Unexpected health reading")
    return values["boot_id"],counts

def health(state, samples):
    require(state.get("installed") and state.get("tested") and state["tested"]==state["desktop_sha"],
            "Start your UFS desktop with test-boot first")
    require(1<=samples<=720,"Use 1 to 720 samples")
    trial=not (state.get("flash_attempt") or state.get("flashed"))
    previous_id=state.get("test_boot_id") if trial and state.get("verified") else None
    complete=False
    try:
        remote=Remote(state,"ufs")
        for i in range(samples):
            if state.get("system")=="ubuntu":
                raw=remote.text("sh -s -- ubuntu",data=boot.script("health.sh"),timeout=24)
            else:
                raw=remote.text("sh -s",data=boot.script("health.sh"),timeout=16)
            boot_id,data=health_sample(raw)
            print(f"{i+1}/{samples} "+" ".join(f"{k}={v}" for k,v in data.items()),flush=True)
            restarted=previous_id is not None and previous_id!=boot_id
            unhealthy=data["gnome"]!=1 or any(data[x] for x in ("rcu","gpu","stuck","ext"))
            if restarted or unhealthy:
                reason="Device restarted" if restarted else "Desktop or kernel warning"
                raise Stop(reason+". Save your work and see docs/recovery.md before verifying again.")
            previous_id=boot_id
            if i+1<samples:
                time.sleep(4 if state.get("system")=="ubuntu" else 10)
        complete=True
    except (OSError,TimeoutError) as e:
        raise Stop("USB observation interrupted. Check the cable and phone before continuing.") from e
    finally:
        # The phone's own system check can stop before sending any counters.
        if not complete and trial and state.pop("verified",None):
            save(state)
            print("Trial verification cleared. Investigate the interruption before running verify again.")

def verify(state,*,post=False):
    require(state.get("installed") and state.get("tested")==state["desktop_sha"],"Run test-boot first")
    # Discard the previous result before opening USB. A failed recheck must
    # not authorize a flash or an add-on from a stale desktop verification.
    checking_flash=post or state.get("flash_attempt") or state.get("flashed")
    if state.pop("readback" if checking_flash else "verified",None):
        save(state)
    require(not checking_flash or state.get("flash_attempt"),"No recorded boot write attempt")
    r=Remote(state,"ufs")
    args=[state[k] for k in ("filesystem","installer","part","boot_part")]
    require(all(re.fullmatch("[0-9a-f-]{32,36}",v) for v in args),"Bad local installation state")
    ubuntu=state.get("system")=="ubuntu"
    if ubuntu:
        require(state.get("release")==noble.TAG and state["touch"]=="FW01","Incompatible Ubuntu version")
    script="noble-verify.sh" if ubuntu else "verify.sh"
    info=parse_values(r.text("sh -s -- "+" ".join(args),data=boot.script(script),timeout=90 if ubuntu else 50))
    require(info.get("status")=="ufs-gnome-fd620" and re.fullmatch(UUID,info["boot_id"]),"Verification failed")
    require(info["boot_id"]!=state["boot_id"],"Still in the RAM installer")
    if checking_flash:
        require(state.get("flash_attempt") and info["boot_id"]!=state.get("test_boot_id"),
                "No new boot since flash")
        check_file(UFS,state["desktop_sha"])
        n=UFS.stat().st_size
        actual=r.text(f"head -c {n} /dev/sde55 | sha256sum").split()[0]
        require(actual==state["desktop_sha"],"The boot partition does not match the tested image")
        print("Boot partition read-back matches the tested image.")
        state["flashed"]=True
        state["readback"]=actual
    else:
        require(r.text("sha256sum /dev/sde55",timeout=80).split()[0]==state["boot_hash"],
                "Boot was changed outside this installer")
        state["verified"]=state["desktop_sha"]
        state["test_boot_id"]=info["boot_id"]
        state["battery"]=int(info["battery"])
    save(state)
    print("UFS, GNOME, FD620, touch controller, Wi-Fi and Bluetooth device nodes, SSH and sudo checks passed.")
    print(f"Uptime {info['uptime']} seconds. Test the actual screen, Wi-Fi and input devices yourself.")

def to_fastboot(state):
    require(state.get("installed") and not state.get("flash_attempt"),"No pending install")
    ubuntu=state.get("system")=="ubuntu"
    if state.get("tested"):
        require(state.get("verified")==state["desktop_sha"],"Run verify first")
        verify(state)
        require(state["battery"]>=50,"Recharge to at least 50%")
        r=Remote(state,"ufs")
        cmd="touch /run/request-bootloader && sync && /sbin/reboot"
        confirm("REBOOT picasso")
        if ubuntu:
            r.call('set -eu; test "$(cat /proc/sys/kernel/random/boot_id)" = '+state["test_boot_id"]+
                   '; test "$(uname -r)" = '+boot.R3_RELEASE+
                   '; test ! -e /run/systemd/reboot-param; test -z "$(dpkg --audit)"; '
                   'test -z "$(pgrep -x dpkg || :)"; test -z "$(pgrep -x apt || :)"; '
                   'sync; systemd-run --quiet --unit=picasso-to-bootloader --on-active=3s '
                   '/usr/bin/systemctl --no-block --reboot-argument=bootloader reboot', timeout=90)
            print("Reboot requested. Wait for FASTBOOT and do not interrupt shutdown.")
            return
    else:
        r=Remote(state)
        require(r.text("cat /run/install-complete")==state["filesystem"],"Wrong RAM session")
        cmd="sync && /run/built/picasso-bootloader"
        if ubuntu:
            require(r.text("cat /run/picasso-build/phase")=="ubuntu","Wrong staged system")
            cmd="sync && chroot /run/picasso-build/root /usr/local/lib/picasso-hw/picasso-bootloader"
    r.call("nohup setsid sh -c 'sleep 2; "+cmd+"' </dev/null >/dev/null 2>&1 &")
    print("Bootloader requested. Wait for FASTBOOT. Do not force power off during shutdown.")

def test_boot(state):
    require(state.get("installed") and not state.get("flash_attempt"),"Install userdata first")
    if state.get("system")=="ubuntu":
        require(state.get("release")==noble.TAG and state.get("touch")=="FW01","Incompatible Ubuntu version")
    check_file(BACKUP,state["boot_hash"],134217728)
    state.pop("verified",None)
    save(state)
    boot_once(state,True)
    state["tested"]=state["desktop_sha"]
    save(state)
    print("Temporary UFS boot only. Wait for the desktop, then run verify.")

def flash(state):
    if state.get("system")=="ubuntu":
        require(state.get("release")==noble.TAG and state.get("touch")=="FW01","Incompatible Ubuntu version")
    require(state.get("installed") and not state.get("flashed") and not state.get("flash_attempt")
            and state.get("verified")==state.get("tested")==state["desktop_sha"]
            and state.get("test_boot_id") and state.get("battery",0)>=50,
            "Require a successful temporary UFS boot, verify and at least 50% battery")
    check_file(BACKUP,state["boot_hash"],134217728)
    check_file(UFS,state["desktop_sha"])
    fastboot_identity(state,flash=True)
    print("This overwrites ONLY boot and reboots. Confirm touch, stability, USB SSH and backup first.")
    print("这将覆盖 boot 并重启，确认你已测试临时启动的桌面并另存原 boot 备份。")
    confirm("FLASH picasso boot "+state["desktop_sha"][:8])
    check_file(BACKUP,state["boot_hash"],134217728)
    check_file(UFS,state["desktop_sha"])
    args,_=fastboot_identity(state,flash=True)
    state.pop("readback",None)
    state["flash_attempt"]=True
    save(state)
    run([*args,"flash","boot",UFS],timeout=180)
    state["flashed"]=True
    save(state)
    run([*args,"reboot"],timeout=30)
    print("Boot written. Wait for GNOME and run verify again for read-back.")
