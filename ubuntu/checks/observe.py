#!/usr/bin/python3 -I
"""Stream numeric health snapshots over the caller's terminal. No log file.

The reader may save stdout on another computer. The only input-device
properties used here are bus type and SPI statistics. No account contents,
contacts, key presses, process names, device IDs or network addresses.
"""
import argparse
import importlib.util
import json
import os
from pathlib import Path
import subprocess as sp
import time

spec = importlib.util.spec_from_file_location("target", Path(__file__).with_name("system.py"))
target = importlib.util.module_from_spec(spec)
spec.loader.exec_module(target)
read = target.read
BAT = Path("/sys/class/power_supply/pm7250b-battery")
SENSORS = {
    "rcu_stalls": "/sys/kernel/rcu_stall_count",
    "ext4_errors": "/sys/fs/ext4/sda34/errors_count",
    "battery": BAT/"capacity", "current_ua": BAT/"current_now", "voltage_uv": BAT/"voltage_now",
    "aoss_mc": "/sys/class/thermal/thermal_zone0/temp",
    "light": "/sys/class/backlight/backlight/brightness",
}
IRQS = {"arch_timer": "timer", "984000.spi": "spi_irq", "gpu-irq": "gpu_irq",
        "dwc3": "usb_irq", "ufshcd": "ufs_irq", "qcom_geni_serial_uart1": "bt_irq"}


def counters(irq, soft):
    """Only show numeric fields with the full target set of CPU columns."""
    rows, others = irq.splitlines(), soft.splitlines()
    labels = ["CPU"+str(i) for i in range(8)]
    if not rows or not others or rows[0].split() != labels or others[0].split() != labels:
        return {}
    out = {}
    for line in rows[1:]:
        fields = line.split()
        if len(fields) < 10 or fields[-1] not in IRQS:
            continue
        if all(v.isdecimal() for v in fields[1:9]):
            numbers = list(map(int, fields[1:9]))
            key = IRQS[fields[-1]]
            out[key] = numbers if key == "timer" else sum(numbers)
    for line in others[1:]:
        fields = line.split()
        if len(fields) == 9 and fields[0] == "RCU:" and all(x.isdecimal() for x in fields[1:]):
            out["rcu"] = list(map(int, fields[1:]))
    return out


def number(path):
    try:
        return int(read(path))
    except ValueError:
        return None


def sample():
    t = time.monotonic()
    data = {"uptime": round(t, 2)}
    data.update(counters(read("/proc/interrupts"), read("/proc/softirqs")))
    data.update({key: number(path) for key, path in SENSORS.items()})
    data["spi"] = target.spi_counts()
    data["wlan_up"] = read("/sys/class/net/wlan0/operstate") == "up"
    data["charging"] = read(BAT/"status") == "Charging"
    data["bt_input_nodes"] = sum(read(f) == "0005" for f in
                                  Path("/sys/class/input").glob("event*/device/id/bustype"))
    for line in read("/proc/meminfo").splitlines():
        fields = line.split()
        if len(fields) >= 2 and fields[0] in ("MemAvailable:", "Dirty:", "Writeback:"):
            data[fields[0][:-1]+"_kb"] = int(fields[1])
    for line in read("/proc/stat").splitlines():
        if line.startswith("procs_blocked "):
            data["blocked"] = int(line.split()[1])
    data["heartbeat"] = target.fresh(read("/run/picasso-health"), int(time.monotonic()))
    return data


def gui_ping():
    """Use an unprivileged, read-only peer ping. Ignore output and error text."""
    start = time.monotonic()
    try:
        result = sp.run(["/usr/bin/gdbus", "call", "--session", "--timeout", "3",
                         "--dest", "org.gnome.Shell", "--object-path", "/org/gnome/Shell",
                         "--method", "org.freedesktop.DBus.Peer.Ping"],
                        cwd="/", user=1000, group=1000, extra_groups=(),
                        env={"PATH": "/usr/bin:/bin", "XDG_RUNTIME_DIR": "/run/user/1000",
                             "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus"},
                        stdin=sp.DEVNULL, stdout=sp.DEVNULL, stderr=sp.DEVNULL, timeout=4)
        if result.returncode == 0:
            return round(1000*(time.monotonic()-start), 1)
    except (OSError, sp.SubprocessError):
        pass
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seconds", type=int, default=900)
    parser.add_argument("--interval", type=int, default=5)
    parser.add_argument("--gui", action="store_true", help="Probe GNOME Shell's D-Bus response every 20 seconds")
    args = parser.parse_args()
    if not (10 <= args.seconds <= 43200 and 2 <= args.interval <= min(args.seconds, 60)):
        parser.error("Use 10–43200 seconds and an interval of 2–60 seconds")
    if (os.geteuid() or os.uname().release not in target.KERNELS or
            read("/sys/devices/soc0/soc_id") != "400" or not Path("/etc/picasso-ubuntu").is_file() or
            not target.mounted(read("/proc/self/mountinfo"), read("/sys/class/block/sda34/dev"))):
        raise SystemExit("Expected Ubuntu on picasso userdata")
    start = time.monotonic()
    next_ping = next_ring = 0.0
    while True:
        ts = time.monotonic()
        record = sample()
        if ts >= next_ping and args.gui:
            record["gnome_ms"] = gui_ping()
            next_ping = ts + 19
        if ts >= next_ring:
            try:
                record["events"] = target.ring_counts(target.command("dmesg"))
            except (OSError, sp.SubprocessError):
                record["events"] = None
            next_ring = ts + 59
        record["elapsed"] = round(ts-start, 2)
        print(json.dumps(record, separators=(",", ":")), flush=True)
        if ts-start >= args.seconds:
            break
        time.sleep(max(0, min(ts+args.interval, start+args.seconds) - time.monotonic()))


if __name__ == "__main__":
    main()
