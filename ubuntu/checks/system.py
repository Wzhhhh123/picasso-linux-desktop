#!/usr/bin/python3 -I
"""Read-only, anonymous boot checks for the Ubuntu picasso target.

Never starts a service or writes to a block device. A PASS for an entry
point does not mean the physical device was exercised.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess as sp
import sys

KERNELS = ("7.3.5-00001-gfdb38e3cdc12-dirty", "7.3.5-picasso-r3")
GATES = ("picasso-early.service", "picasso-usb.service", "picasso-usb.socket",
         "picasso-loopback.service", "picasso-serial.service", "ssh.service",
         "picasso-watchdog.service", "picasso-health.service",
         "NetworkManager.service", "gdm.service", "picasso-powerkey.service")
RADIOS = ("picasso-radio.service", "picasso-adsp.service", "picasso-bt-prepare.service",
          "picasso-video.service", "iio-sensor-proxy.service", "bluetooth.service")
MATCH = {
    "gpu": r"hangcheck detected gpu lockup|gpu fault|gmu fault|gpu recovery",
    "kernel": r"BUG: soft lockup|hard LOCKUP on cpu|watchdog: BUG|blocked for more than|"
              r"rcu: .*detected stalls|kernel panic|rcu: .*starved for|Synchronous External Abort",
    "storage": r"EXT4-fs error|I/O error, dev sda|ufshcd.*(fatal error|abort command|reset and restore)",
    "touch": r"(picasso-nvt-vendor spi0\.0|geni_spi 984000\.spi|spi_master spi0|spi_controller spi0)"
             r".*(SPI transfer timed out|failed to (cancel(/abort)?|abort) m_cmd|DMA (TX|RX) RESET failed|"
             r"failed to transfer one message|controller timed out)",
    "firmware": r"remoteproc[0-9]+: (crash detected|handling crash)|fatal error received",
    "wlan_deauth": r"wlan0: deauthenticated",
    "wlan_timeout": r"ath10k.*failed to install key.*-110",
}


def read(path):
    try:
        return Path(path).read_text().strip()
    except (OSError, UnicodeError):
        return ""


def command(*args, timeout=7):
    return sp.check_output(args, stderr=sp.DEVNULL, stdin=sp.DEVNULL, encoding="utf8",
                           errors="replace", timeout=timeout, env={"PATH": "/usr/sbin:/usr/bin:/sbin:/bin",
                           "LANG": "C", "SYSTEMD_COLORS": "0", "SYSTEMD_PAGER": ""}).strip()


def ring_counts(log):
    return {name: sum(bool(re.search(pattern, line, re.I)) for line in log.splitlines())
            for name, pattern in MATCH.items()}


def mounted(mountinfo, dev):
    """Require our subdirectory on the expected volume, not a RAM or alternate root."""
    for line in mountinfo.splitlines():
        left, sep, right = line.partition(" - ")
        fields = left.split()
        if sep and len(fields) >= 6 and fields[4] == "/":
            return bool(fields[2] == dev and fields[3] == "/ubuntu-noble" and
                        "rw" in fields[5].split(",") and right.split()[:2] == ["ext4", "/dev/sda34"])
    return False


def unit_set():
    services = (*GATES, *RADIOS)
    raw = command("systemctl", "show", "--no-pager", "-p", "Id", "-p", "ActiveState", *services)
    parsed = {}
    for block in raw.split("\n\n"):
        data = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
        key = data.get("Id")
        if key in services:
            parsed[key] = data.get("ActiveState") == "active"
    return {unit: bool(parsed.get(unit)) for unit in services}


def watchdog(active, proc=Path("/proc")):
    if not active:
        return False
    pid = command("systemctl", "show", "picasso-watchdog.service", "-p", "MainPID", "--value")
    if not pid.isdigit() or int(pid) < 2:
        return False
    try:
        return (Path("/sys/class/watchdog/watchdog0/device/driver").resolve().name == "qcom_wdt"
                and any(os.readlink(link) == "/dev/watchdog0" for link in (proc/pid/"fd").iterdir()))
    except OSError:
        return False


def fresh(record, now):
    try:
        data = json.loads(record)
        return (data["action"] == "none" and 0 <= now - int(data["uptime_s"]) <= 30
                and data["rcu_stalls"] == 0 and not data["frozen_cpus"])
    except (ValueError, TypeError, KeyError):
        return False


def guards(block=Path("/sys/class/block")):
    parts = [p for p in block.glob("sd*[0-9]") if re.fullmatch(r"sd[a-f]\d+", p.name)]
    names = {p.name for p in parts}
    return ({"sda23", "sda33", "sda34", "sde33", "sde47", "sde48", "sde55", "sdf2", "sdf3", "sdf4", "sdf5"}
            <= names and all(read(p/"ro") == ("0" if p.name == "sda34" else "1") for p in parts))


def spi_counts(device=Path("/sys/bus/spi/devices/spi0.0")):
    """Cumulative numeric counters only. Do not touch the controller's state register."""
    if device.resolve().parent.parent.parent.name != "984000.spi":
        return {}
    names = ("transfers", "errors", "timedout", "transfer_bytes_histo_32-63", "transfer_bytes_histo_64-127")
    values = {key: read(device/"statistics"/key) for key in names}
    if any(not x.isascii() or not x.isdecimal() for x in values.values()):
        return {}
    return {key: int(x) for key, x in values.items()}


def touch_scanning(status):
    """An evdev node exists even while the controller is stuck in reset."""
    match = re.fullmatch(r"state=0x([a-fA-F0-9]{2}) irq=\d+ reports=\d+ contacts=\d+", status)
    return bool(match and 0xa3 <= int(match.group(1), 16) <= 0xaf)


def inspect():
    units = unit_set()
    uptime = int(float(read("/proc/uptime").split()[0]))
    ring = ring_counts(command("dmesg"))
    spi = spi_counts()
    checks = {
        "kernel": os.uname().release in KERNELS and read("/proc/1/comm") == "systemd",
        "root": mounted(read("/proc/self/mountinfo"), read("/sys/class/block/sda34/dev")),
        "other_partitions_readonly": guards(),
        "ext4_clean": read("/sys/fs/ext4/sda34/errors_count") == "0",
        "rcu_clear": read("/sys/kernel/rcu_stall_count") == "0",
        "watchdog_open": watchdog(units["picasso-watchdog.service"]),
        "heartbeat": fresh(read("/run/picasso-health"), uptime),
        "wayland_socket": Path("/run/user/1000/wayland-0").is_socket(),
        "usb_interface": read("/run/interface") == "usb0" and Path("/sys/class/net/usb0").exists(),
        "serial_node": Path("/dev/ttyGS0").is_char_device(),
        "spi_clean": bool(spi and spi["transfers"] > 0 and not spi["errors"] and not spi["timedout"]),
        # Only the patched version serializes the diagnostic read with the IRQ.
        "touch_scanning": (touch_scanning(read("/sys/bus/spi/devices/spi0.0/state"))
                           if os.uname().release == "7.3.5-picasso-r3" else
                           bool(re.search(r"picasso-nvt-vendor spi0\.0: normal run state 0xa3\b",
                                          command("dmesg"), re.I))),
        "kernel_warnings_clear": not any(ring[k] for k in ("kernel", "storage", "gpu", "firmware", "touch")),
        "thermal": read("/sys/class/thermal/thermal_zone0/type") == "aoss0-thermal"
                   and 0 < int(read("/sys/class/thermal/thermal_zone0/temp")) < 55000,
        "power": read("/sys/class/power_supply/pm7250b-battery/health") == "Good",
    }
    ready = {name: Path(path).exists() for name, path in {
        "wifi": "/sys/class/net/wlan0", "bt": "/sys/class/bluetooth/hci0",
        "uhid": "/dev/uhid", "dsp": "/dev/fastrpc-adsp", "audio": "/dev/snd/controlC0",
        "render": "/dev/dri/renderD128", "cameras": "/dev/media0", "nfc": "/sys/class/nfc/nfc0",
    }.items()}
    return {"uptime_s": uptime, "checks": checks, "nodes": ready, "units": units, "messages": ring,
            "spi": spi}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--all", action="store_true", help="Require all radio and media services and device nodes")
    opts = p.parse_args()
    if (os.geteuid() or read("/sys/firmware/devicetree/base/model").rstrip("\0") != "Xiaomi Redmi K30 5G"
            or read("/sys/devices/soc0/soc_id") != "400" or not Path("/etc/picasso-ubuntu").exists()):
        sys.exit("Run with sudo on Ubuntu for picasso")
    try:
        report = inspect()
    except (OSError, sp.SubprocessError, ValueError, IndexError):
        sys.exit("Incomplete device or service data. No result.")
    print(json.dumps(report, sort_keys=True))
    if (not all(report["checks"].values()) or not all(report["units"][k] for k in GATES)
        or opts.all and (not all(report["units"].values()) or not all(report["nodes"].values()))):
        sys.exit(2)


if __name__ == "__main__":
    main()
