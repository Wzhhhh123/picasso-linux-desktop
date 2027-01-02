#!/usr/bin/python3 -I
"""Passively compare BlueZ connections with kernel HID devices. No keystrokes."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import time

HCI = "/org/bluez/hci0"
ADAPTER = "org.bluez.Adapter1"
DEVICE = "org.bluez.Device1"
INPUT = "org.bluez.Input1"
HID = "00001124-0000-1000-8000-00805f9b34fb"
ROLES = ("keyboard", "mouse")
BT_ADDR = re.compile(r"^([0-9A-F]{2}:){5}[0-9A-F]{2}$")


def identity(text):
    addr = str(text).strip().upper()
    if BT_ADDR.fullmatch(addr) and addr not in ("00:00:00:00:00:00", "FF:FF:FF:FF:FF:FF"):
        return addr
    return None


def udev(node):
    return subprocess.check_output(["udevadm", "info", "--query=property", "--path", str(node)],
                                   text=True, timeout=3, stderr=subprocess.DEVNULL)


def kernel_roles(sysfs=Path("/sys/class/input"), query=udev):
    """Only the device's bus type, unique ID and udev classification are used."""
    by_address = {}
    for node in sysfs.glob("event[0-9]*"):
        dev = node / "device"
        try:
            if (dev/"id/bustype").read_text().strip().lower() != "0005":
                continue
            address = identity((dev/"uniq").read_text())
            if not address:
                continue
            tags = set(query(node).splitlines())
            for role in ROLES:
                if "ID_INPUT_" + role.upper() + "=1" in tags:
                    by_address.setdefault(address, set()).add(role)
        except (OSError, subprocess.SubprocessError, UnicodeError):
            # A hot-unplugged device or a missing udev record cannot count.
            continue
    return by_address


def match(objects, inputs):
    """Only count ready, bonded input devices that also exist in sysfs."""
    adapter = objects.get(HCI, {}).get(ADAPTER, {})
    powered = bool(adapter.get("Powered"))
    result = {name: set() for name in ROLES}
    for path, interfaces in objects.items():
        device = interfaces.get(DEVICE, {})
        # On Noble's BlueZ a bonded BR/EDR HID that reconnects by itself
        # can have ServicesResolved=false throughout a working session.
        # Require its classic HID UUID AND Input1 AND the matching kernel
        # event role below, in addition to the live D-Bus connection.
        classic = (INPUT in interfaces and device.get("Bonded") and
                   HID in {str(v).lower() for v in device.get("UUIDs", ())})
        if (not powered or not path.startswith(HCI + "/dev_") or device.get("Adapter") != HCI or
                not all(device.get(key) for key in ("Connected", "Paired")) or
                not (device.get("ServicesResolved") or classic) or
                device.get("Blocked") or not device.get("Bonded", True)):
            continue
        address = identity(device.get("Address", ""))
        if address:
            for role in inputs.get(address, set()):
                if role in result:
                    result[role].add((str(path), address))
    return powered, result


class Observer:
    def __init__(self, wanted):
        self.wanted = set(wanted)
        self.persistent = {}
        self.first = self.last = None
        self.lost = set()
        self.count = self.power_drops = 0
        self.gap = False
        self.powered = False
        self.present = {}

    def disconnected(self, path):
        self.lost.add(str(path))

    def add(self, now, snapshot):
        self.powered, self.present = snapshot
        if self.last is not None and not 0 <= now-self.last <= 5:
            self.gap = True
        if self.first is None:
            self.first = now
            self.persistent = {role: set(values) for role, values in self.present.items()}
        for role, devices in self.persistent.items():
            devices.intersection_update(self.present[role])
        self.last = now
        self.count += 1
        if not self.powered:
            self.power_drops += 1

    def result(self, seconds):
        elapsed = self.last-self.first
        continuous = {k: any(item[0] not in self.lost for item in v) for k, v in self.persistent.items()}
        steady = (bool(self.wanted) and seconds >= 30 and elapsed >= seconds and not self.gap and
                  self.power_drops == 0 and all(continuous[role] for role in self.wanted))
        return dict(powered=self.powered, samples=self.count, seconds=round(elapsed, 1),
                    present={k: bool(v) for k, v in self.present.items()}, sampling_gap=self.gap,
                    continuous=continuous if seconds else None,
                    result="stable" if steady else "inconclusive" if seconds else "snapshot")


def observe(wanted, seconds):
    import dbus
    from dbus.mainloop.glib import DBusGMainLoop
    from gi.repository import GLib
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SystemBus()
    # Pin the current unique name. Do not activate BlueZ or access another adapter.
    owner = bus.get_name_owner("org.bluez")
    manager = dbus.Interface(bus.get_object(owner, "/", introspect=False),
                             "org.freedesktop.DBus.ObjectManager")
    observer = Observer(wanted)

    def changed(interface, fields, invalid, path=None):
        if interface == DEVICE and (any(k in fields and not fields[k] for k in
                                      ("Connected", "Paired", "Bonded", "ServicesResolved")) or
                                    fields.get("Blocked") or "Connected" in invalid):
            observer.disconnected(path)
        if path == HCI and interface == ADAPTER and ("Powered" in invalid or
                ("Powered" in fields and not fields["Powered"])):
            observer.power_drops += 1

    def removed(path, interfaces):
        if DEVICE in interfaces or INPUT in interfaces:
            observer.disconnected(path)
        if path == HCI and ADAPTER in interfaces:
            observer.power_drops += 1

    bus.add_signal_receiver(changed, signal_name="PropertiesChanged", bus_name=owner,
                            dbus_interface="org.freedesktop.DBus.Properties", path_keyword="path")
    bus.add_signal_receiver(removed, signal_name="InterfacesRemoved", bus_name=owner,
                            dbus_interface="org.freedesktop.DBus.ObjectManager")
    context = GLib.MainContext.default()

    def pump():
        for _ in range(512):
            if not context.pending():
                return
            context.iteration(False)
        observer.gap = True

    while True:
        pump()
        snapshot = match(manager.GetManagedObjects(timeout=3), kernel_roles())
        pump()
        observer.add(time.monotonic(), snapshot)
        remaining = seconds - (observer.last - observer.first)
        if remaining <= 0:
            break
        time.sleep(min(1.5, remaining))
    pump()
    return observer.result(seconds)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--seconds", type=int, default=0, help="Observe for 30 to 600 seconds")
    parser.add_argument("--require", choices=(*ROLES, "both"), default="both")
    args = parser.parse_args()
    if args.seconds and not 30 <= args.seconds <= 600:
        parser.error("Use 30 to 600 seconds or omit --seconds for a snapshot")
    if (Path("/sys/firmware/devicetree/base/model").read_bytes().rstrip(b"\0") != b"Xiaomi Redmi K30 5G"
            or Path("/sys/devices/soc0/soc_id").read_text().strip() != "400"
            or "894000.serial" not in Path("/sys/class/bluetooth/hci0").resolve().parts):
        raise SystemExit("Expected the picasso UART Bluetooth controller")
    try:
        report = observe(ROLES if args.require == "both" else [args.require], args.seconds)
    except Exception:
        # Never include bus object paths, identifiers or remote device names.
        raise SystemExit("BlueZ or input state unavailable. No result.") from None
    print(json.dumps(report, sort_keys=True))
    if not report["powered"] or report["result"] == "inconclusive":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
