#!/usr/bin/python3 -I
"""Bounded startup recovery for the G7A 36 02 0c panel and FW01 only.

On some warm starts the panel reports 0x0c and the shared TDDI stays in
reset even after multiple SRAM downloads. The normal DRM DPMS sequence
re-prepares this panel and notifies the existing kernel touch driver.
Never manipulate registers, restart GNOME or reboot. No touch coordinates.
"""
import os
from pathlib import Path
import re
import stat
import subprocess as sp
import sys
import time

RUN = Path("/run/picasso-touch")
PENDING = RUN / "needs-on"
TRIED = RUN / "attempted"
SPI = Path("/sys/bus/spi/devices/spi0.0")
DISPLAY = "org.gnome.Mutter.DisplayConfig"
IDLE = "org.gnome.Mutter.IdleMonitor"
PATH = "/usr/sbin:/usr/bin:/sbin:/bin"
AGE_LIMIT = 105
PANEL = "panel-xiaomi-g7a ae94000.dsi.0: prepare: power mode "
TOUCH = "picasso-nvt-vendor spi0.0: "
FAILED = "boot crc flags 0x21: ilm file 0x58e87d07 read "
RESET = "normal run state 0xa0 after 5000 ms"
GAP = "still not scanning after the upload"
MISSING = (OSError, ValueError, sp.SubprocessError)


def read(path):
    try:
        return Path(path).read_text().strip()
    except (OSError, UnicodeError):
        return ""


def gate(log, now):
    """Return True only between failed uploads, False for success, None to wait."""
    if not 0 < now <= AGE_LIMIT:
        return False
    panel = None
    seq = 0
    for line in log.splitlines():
        if not ("picasso-nvt-vendor" in line or "panel-xiaomi-g7a" in line):
            continue
        stamp = re.fullmatch(r"\[\s*(\d+\.\d+)\] (.*)", line)
        if not stamp:
            continue
        ts, message = float(stamp[1]), stamp[2]
        if message.startswith(PANEL):
            if message != PANEL + "pm=0x0c err=0":
                return False
            panel, seq = ts, 0
        if not message.startswith(TOUCH):
            continue
        data = message[len(TOUCH):]
        if ("normal run state" in data and data != RESET) or "irq is live" in data:
            return False
        if panel is None or ts < panel:
            continue
        if data.startswith("boot crc flags"):
            # The bad readback changes between warm boots. Require a mismatch
            # for the expected FW01 image, not a particular corruption value.
            check = re.match(re.escape(FAILED) + r"(0x[0-9a-f]{1,8}), dlm file 0x8b987915 read ", data)
            if not check or int(check[1], 16) == 0x58e87d07:
                return False
            seq = 1
        elif data == RESET and seq == 1:
            seq = 2
        elif data == GAP and seq == 2:
            seq, when = 3, ts
        elif data == "controller reset pulsed" or seq == 3:
            seq = 0
    if seq == 3 and 0 <= now - when < 1.8:
        return True
    return None


def eligible():
    return (os.getuid() == 0 and os.uname().release == "7.3.5-picasso-r3" and
            Path("/etc/picasso-ubuntu").is_file() and Path("/etc/picasso-install").is_file() and
            read("/sys/devices/soc0/soc_id") == "400" and
            read("/sys/firmware/devicetree/base/model").rstrip("\0") == "Xiaomi Redmi K30 5G" and
            any(re.search(r" /ubuntu-noble / r[ow],", line) and " - ext4 /dev/sda34 rw," in line
                for line in read("/proc/self/mountinfo").splitlines()))


def decision():
    log = sp.check_output(["/usr/bin/dmesg", "--syslog", "--color=never"],
                          encoding="utf-8", errors="replace", timeout=2, stderr=sp.DEVNULL,
                          env={"PATH": PATH, "LC_ALL": "C"})
    return gate(log, time.monotonic())


def dbus(dest, method, *args):
    path = "/" + dest.replace(".", "/") + ("/Core" if dest == IDLE else "")
    # Use GNOME's session as the unprivileged user, without shell commands,
    # environment from the profile or supplementary groups.
    return sp.check_output(["/usr/bin/gdbus", "call", "--session", "--timeout", "3",
                            "--dest", dest, "--object-path", path, "--method", method, *args],
                           user=1000, group=1000, extra_groups=(), cwd="/", text=True,
                           stdin=sp.DEVNULL, stderr=sp.DEVNULL, timeout=5,
                           env={"PATH": PATH, "LC_ALL": "C", "XDG_RUNTIME_DIR": "/run/user/1000",
                                "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus"}).strip()


def set_power(level):
    dbus(DISPLAY, "org.freedesktop.DBus.Properties.Set", DISPLAY, "PowerSaveMode", f"<int32 {level}>")


def screen_on():
    nodes = list(Path("/sys/class/drm").glob("card*-DSI-1"))
    return (len(nodes) == 1 and read(nodes[0] / "dpms") == "On" and
            int(read("/sys/class/backlight/backlight/brightness")) > 0)


def back_on():
    """Also used by ExecStopPost in case the main process was interrupted."""
    if not PENDING.exists():
        return True
    for _ in range(2):
        try:
            set_power(0)
            time.sleep(.65)
            if screen_on():
                PENDING.unlink(missing_ok=True)
                return True
        except MISSING:
            pass
    return False


def quiet():
    # Wait for the existing GNOME session. Never power up a blank display.
    if not (screen_on() and
            all(read(f) == "0" for f in [SPI / "statistics/errors", SPI / "statistics/timedout",
                "/sys/kernel/rcu_stall_count", "/sys/fs/ext4/sda34/errors_count"]) and
            not Path("/run/picasso-recovery-request").exists()):
        return False
    idle = re.fullmatch(r"\(uint64 (\d+),\)", dbus(IDLE, IDLE + ".GetIdletime"))
    return (idle and int(idle[1]) >= 4000 and
            dbus(DISPLAY, "org.freedesktop.DBus.Properties.Get", DISPLAY, "PowerSaveMode") == "(<0>,)" and
            read(SPI / "state") == "state=0xa0 irq=0 reports=0 contacts=0")


def cycle():
    TRIED.touch(mode=0o600, exist_ok=False)
    PENDING.touch(mode=0o600, exist_ok=False)
    print("G7A 0x0c and FW01 stalled at 0xa0. One DPMS off/on request.", flush=True)
    try:
        set_power(3)
        time.sleep(1)
    finally:
        if not back_on():
            raise RuntimeError("Display did not acknowledge DPMS on")
    for _ in range(6):
        time.sleep(2)
        if re.fullmatch(r"state=0xa3 irq=\d+ reports=\d+ contacts=\d+", read(SPI / "state")):
            print("FW01 scanning at 0xa3 after panel preparation.", flush=True)
            return True
    return False


def recover():
    if TRIED.exists() or PENDING.exists():
        return True
    while time.monotonic() < AGE_LIMIT:
        action = decision()
        if action is False:
            print("No startup panel recovery required.")
            return True
        if action:
            try:
                if quiet() and decision() is True:
                    return cycle()
            except MISSING:
                if TRIED.exists():
                    raise
        time.sleep(.45)
    print("No safe startup recovery window. Check the panel and touch status.")
    return True


def main(argv):
    if not eligible() or argv not in ([], ["--ensure-on"]):
        return 2
    st = RUN.lstat()
    if st.st_uid or not stat.S_ISDIR(st.st_mode) or st.st_mode & 0o077:
        return 2
    return 0 if (back_on() if argv else recover()) else 1


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (RuntimeError, OSError, ValueError, sp.SubprocessError) as err:
        sys.exit("Startup panel recovery stopped (" + type(err).__name__ + ").")
