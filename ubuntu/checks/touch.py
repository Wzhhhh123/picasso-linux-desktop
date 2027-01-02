#!/usr/bin/python3 -I
"""Passive type-B touchscreen test. Never grab devices or print positions."""
import argparse
import json
import os
from pathlib import Path
import select
import stat
import struct
import subprocess
import time

NAME = "NVTCapacitiveTouchScreen"
EVENT = struct.Struct("@llHHi")
EV_SYN, EV_ABS = 0, 3
SYN_REPORT, SYN_DROPPED = 0, 3
SLOT, TRACKING, X, Y = 0x2f, 0x39, 0x35, 0x36


class Contacts:
    """Require two distinct active contacts across reports and a full release."""
    def __init__(self):
        self.slot = self.frames = self.maximum = self.dual = self.longest = self.dropped = 0
        self.active = {}
        self.moved = set()
        self.ever_moved = set()
        self.contacts = set()
        self.passed = self.ready = False

    def accept(self, kind, code, value):
        if kind == EV_ABS:
            if code == SLOT:
                if not 0 <= value < 32:
                    raise ValueError("Invalid touch slot")
                self.slot = value
            elif code == TRACKING:
                if value < 0:
                    self.active.pop(self.slot, None)
                else:
                    self.active[self.slot] = value
            elif code in (X, Y) and self.slot in self.active:
                # Count updates per contact, never store the coordinate value.
                self.moved.add(self.active[self.slot])
        elif kind == EV_SYN and code == SYN_DROPPED:
            self.dropped += 1
            self.passed = False
            self.active.clear()
            self.moved.clear()
            self.ever_moved.clear()
            self.contacts.clear()
            self.ready = False
            self.dual = 0
        elif kind == EV_SYN and code == SYN_REPORT:
            self.frames += 1
            ids = set(self.active.values())
            count = len(ids)
            self.maximum = max(self.maximum, count)
            if ids != self.contacts:
                self.dual = 0
                self.ever_moved.clear()
                self.contacts = ids
            elif count >= 2:
                self.ever_moved.update(self.moved.intersection(ids))
            if count >= 2:
                self.dual += 1
                self.longest = max(self.longest, self.dual)
                self.ready |= self.dual >= 3 and len(self.ever_moved) >= 2
            elif not count:
                self.passed |= self.ready and not self.dropped
                self.ready = False
            self.moved.clear()

    def result(self):
        return dict(frames=self.frames, max_simultaneous=self.maximum, longest_multi_frames=self.longest,
                    released=not self.active, dropped=self.dropped, two_finger_motion=bool(self.passed and
                    not self.active and not self.dropped))


def check_tags(properties):
    tags = set(properties.splitlines())
    if "ID_INPUT_TOUCHSCREEN=1" not in tags or tags & {"ID_INPUT_MOUSE=1", "ID_INPUT_TOUCHPAD=1"}:
        raise RuntimeError("Expected a touchscreen, not an emulated mouse or touchpad")


def detect():
    if (Path("/sys/firmware/devicetree/base/model").read_bytes().rstrip(b"\0") != b"Xiaomi Redmi K30 5G"
            or Path("/sys/devices/soc0/soc_id").read_text().strip() != "400"):
        raise SystemExit("Expected picasso")
    devices = [entry for entry in Path("/sys/class/input").glob("event*")
               if (entry/"device/name").read_text().strip() == NAME and
               "984000.spi" in entry.resolve().parts]
    if len(devices) != 1:
        raise SystemExit("No unique Novatek SPI touchscreen")
    event = devices[0]
    check_tags(subprocess.check_output(["udevadm", "info", "--query=property", "--path", str(event)],
                                       timeout=4, text=True))
    major, minor = map(int, (event / "dev").read_text().split(":"))
    return Path("/dev/input") / event.name, os.makedev(major, minor)


def observe(fd, timeout):
    stream = Contacts()
    end = time.monotonic() + timeout
    while True:
        left = end - time.monotonic()
        if left <= 0 or not select.select([fd], [], [], left)[0]:
            break
        data = os.read(fd, 64 * EVENT.size)
        if not data or len(data) % EVENT.size:
            raise RuntimeError("Incomplete input reports")
        for _, _, kind, code, value in EVENT.iter_unpack(data):
            stream.accept(kind, code, value)
        if stream.passed and not stream.active:
            break
    return stream.result()


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seconds", type=int, default=0,
                   help="Optional 5-30 second test. Slide two fingers on the empty desktop, then release.")
    a = p.parse_args()
    if a.seconds and not 5 <= a.seconds <= 30:
        p.error("Use 5 to 30 seconds")
    node, device = detect()
    print("Novatek touchscreen detected. udev classification OK.", flush=True)
    if not a.seconds:
        return
    fd = os.open(node, os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if not stat.S_ISCHR(info.st_mode) or info.st_rdev != device:
            raise RuntimeError("Input node changed")
        report = observe(fd, a.seconds)
    finally:
        os.close(fd)
    print(json.dumps(report, sort_keys=True))
    if not report["two_finger_motion"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
