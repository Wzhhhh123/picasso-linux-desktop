from __future__ import annotations
import argparse
from contextlib import ExitStack
from pathlib import Path
import os
import subprocess
import sys
from .artifacts import Stop, require
from .transport import Remote, boot_once, load, operation_lock, serial_shell
from . import workflow as flow

PLAN = """Redmi K30 5G | picasso | 8 + 128 GB model with the verified stock partition layout
No device access in plan mode. No partition changes during prepare, trial, inspect or stage.
  1 prepare --ubuntu download pinned Ubuntu inputs, generate your USB key and RAM image
  2 trial            fastboot boot, one unlocked device only
  3 inspect          pair over USB, verify the layout, back up boot
  4 stage            assemble and check the prepared system in RAM
  5 install          ERASE userdata, create ext4 and copy the checked runtime
  6 to-fastboot      reboot to bootloader after successful install
  7 test-boot        temporary boot from the new root, no boot flash
  8 verify           check GNOME, GPU, SSH, input and filesystem
  9 to-fastboot      after saving your work, reboot into fastboot
 10 flash-boot       OVERWRITE boot with the tested image, reboot
 11 verify           read back boot and check the running desktop
The previous Alpine installer is still available with prepare (no --ubuntu).
Read README.md first. All private state is in .local/. Do not share it."""

def main(argv=None):
    parser=argparse.ArgumentParser(description="Redmi K30 5G picasso Linux desktop installer")
    sub=parser.add_subparsers(dest="command")
    sub.add_parser("plan",help="display the workflow, never contact a phone")
    prepare=sub.add_parser("prepare",help="create a private key pair and RAM boot image on the PC")
    prepare.add_argument("--ubuntu",action="store_true",help="Ubuntu 24.04 LTS ARM64 and the picasso r3 kernel")
    prepare.add_argument("--ram-only",action="store_true",help="skip desktop source downloads for now")
    sub.add_parser("trial",help="fastboot boot the read-only RAM environment")
    sub.add_parser("inspect",help="check phone and back up original boot to this PC")
    stage=sub.add_parser("stage",help="compile and assemble a clean desktop in RAM")
    stage.add_argument("--ubuntu",action="store_true",help="require a previously prepared Ubuntu installation")
    stage.add_argument("--refresh",action="store_true",help="refresh Alpine APK indexes before staging")
    fw=stage.add_mutually_exclusive_group()
    fw.add_argument("--stock-boot",type=Path,help="path to your original stock Android boot.img with verified FW01")
    fw.add_argument("--touch-fw",type=Path,help="path to your own raw FW01")
    fw.add_argument("--upstream-fw03",action="store_true",help="experimental boot223 FW03 panel instead of the tested FW01")
    sub.add_parser("install",help="DESTRUCTIVE: format only verified userdata after explicit confirmation")
    sub.add_parser("status",help="query a pending RAM install after reconnecting USB, never repeat writes")
    sub.add_parser("rescue",help="temporarily boot the original RAM installer for recovery only")
    sub.add_parser("to-fastboot",help="return to fastboot after install or verify")
    sub.add_parser("test-boot",help="temporarily boot the new desktop without flashing boot")
    sub.add_parser("verify",help="check UFS desktop or verify flash read-back")
    health=sub.add_parser("health",help="sample GNOME and kernel counters over the paired USB link")
    health.add_argument("--samples",type=int,default=1,help="1 to 720 samples, 4 seconds apart on Ubuntu or 10 on Alpine")
    sub.add_parser("flash-boot",help="DESTRUCTIVE: overwrite boot after successful test-boot and verify")
    ssh=sub.add_parser("ssh",help="open the paired USB shell")
    route=ssh.add_mutually_exclusive_group()
    route.add_argument("--ram",action="store_true",help="connect to the inspected RAM installer")
    route.add_argument("--serial",action="store_true",help="use the paired Ubuntu USB serial fallback without NCM")
    ssh.add_argument("--pair",action="store_true",help="pair a newly booted RAM rescue via its USB status port")
    sub.add_parser("camera", help="install the optional local still camera on verified Ubuntu, without opening sensors")
    apps=sub.add_parser("apps",help="optional local Codex and CC Switch ARM64 installation")
    apps.add_argument("--codex-deb",type=Path)
    apps.add_argument("--cc-appimage",type=Path)
    apps.add_argument("--tuna", action="store_true", help="use the TUNA Ubuntu Ports mirror")
    args=parser.parse_args(argv)
    cmd=args.command or "plan"
    if cmd=="plan":
        print(PLAN)
        return 0
    locks=ExitStack()
    try:
        require(sys.version_info>=(3,10),"Install Python 3.10 or newer")
        require(sys.platform.startswith(("win","linux")),"Supported hosts: Windows 11 and Linux")
        if os.name!="nt":
            os.umask(0o077)
        if cmd=="ssh":
            require(args.ram or not args.pair,"Only RAM rescue can pair over serial")
        if cmd!="ssh" or args.pair:
            locks.enter_context(operation_lock(preparing=cmd=="prepare"))
        if cmd=="prepare":
            flow.prepare(args.ram_only, ubuntu=args.ubuntu)
            return 0
        state=load()
        if cmd=="trial":
            require(not state.get("installed") and not state.get("write_attempt"),"See docs/recovery.md for rescue")
            boot_once(state)
        elif cmd=="inspect":
            flow.inspect(state)
        elif cmd=="stage":
            flow.stage(state,args)
        elif cmd=="install":
            flow.install(state)
        elif cmd=="status":
            flow.job_status(state)
        elif cmd=="rescue":
            require("unit" in state, "Use trial first")
            boot_once(state)
            print("Run ssh --ram --pair when the USB device appears. Do not run install.")
        elif cmd=="to-fastboot":
            flow.to_fastboot(state)
        elif cmd=="test-boot":
            flow.test_boot(state)
        elif cmd=="verify":
            flow.verify(state)
        elif cmd=="health":
            flow.health(state,args.samples)
        elif cmd=="flash-boot":
            flow.flash(state)
        elif cmd=="ssh":
            if args.serial:
                return serial_shell(state)
            return Remote(state,"ram" if args.ram else "ufs",pair=args.pair).shell()
        elif cmd=="camera":
            from .noble import install_camera
            install_camera(state)
        elif cmd=="apps":
            from .apps import install_apps
            install_apps(state,args)
        return 0
    except (Stop,ValueError,KeyError,OSError,subprocess.SubprocessError,EOFError) as exc:
        print("Stopped:",exc,file=sys.stderr)
        if cmd in ("install","flash-boot"):
            print("Do not retry a write blindly. See docs/recovery.md.",file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("Interrupted. Check the phone before doing anything else.",file=sys.stderr)
        return 130
    finally:
        locks.close()
