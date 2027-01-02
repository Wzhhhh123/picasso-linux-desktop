#!/usr/bin/python3 -I
"""Controller check only. Never starts polling or accesses tags/secure elements."""
import argparse
import os
from pathlib import Path
import socket
import struct
import time


def irq():
    for row in Path("/proc/interrupts").read_text().splitlines():
        if row.strip().endswith("nxp-nci_i2c"):
            return sum(int(x) for x in row.split()[1:9])
    raise RuntimeError("Missing NXP NCI IRQ")


def attr(key, data):
    return struct.pack("HH", 4+len(data), key) + data + bytes(-len(data) % 4)


def query(family, cmd, payload, ack=False):
    flags = 5 if ack else 1
    header = struct.pack("IHHIIBBH", 20+len(payload), family, flags, 1, 0, cmd, 1, 0)
    with socket.socket(socket.AF_NETLINK, socket.SOCK_RAW, 16) as s:
        s.settimeout(5)
        s.bind((0, 0))
        s.sendto(header+payload, (0, 0))
        reply, src = s.recvfrom(8192)
    if len(reply) < 20 or src[0] != 0:
        raise RuntimeError("Invalid netlink reply")
    size, kind, _, seq, _ = struct.unpack_from("IHHII", reply)
    if seq != 1 or size > len(reply):
        raise RuntimeError("Invalid header")
    if kind == 2:
        error = -struct.unpack_from("i", reply, 16)[0]
        if error:
            raise OSError(error, os.strerror(error))
        return {}
    if kind != family or ack:
        raise RuntimeError("Unexpected family")
    result = {}
    pos = 20
    while pos+4 <= size:
        n, key = struct.unpack_from("HH", reply, pos)
        if n < 4 or pos+n > size:
            raise RuntimeError("Invalid attributes")
        result[key] = reply[pos+4:pos+n]
        pos += (n+3) & ~3
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--cycle", action="store_true", help="Power on the idle controller and immediately power down")
    args = parser.parse_args()
    if not Path("/sys/class/nfc/nfc0").exists():
        raise SystemExit("No NFC controller")
    family = struct.unpack("H", query(16, 3, attr(2, b"nfc\0"))[1])[0]
    target = attr(1, struct.pack("I", 0))
    status = query(family, 1, target)
    if status[2].rstrip(b"\0") != b"nfc0":
        raise SystemExit("Unexpected device")
    enabled = status[12][0]
    protocols = struct.unpack("I", status[3])[0]
    print("nfc0 supported protocols mask=%#x powered=%d" % (protocols, enabled))
    if enabled:
        if args.cycle:
            raise SystemExit("Already powered, leaving it alone")
        return
    first = irq()
    time.sleep(2)
    second = irq()
    print("NXP cold IRQ delta:", second-first)
    if second != first:
        raise SystemExit("Unexpected cold IRQ activity")
    if args.cycle:
        query(family, 2, target, ack=True)
        try:
            if query(family, 1, target)[12][0] != 1:
                raise SystemExit("Controller failed to power on")
        finally:
            query(family, 3, target, ack=True)
        before = irq()
        time.sleep(2)
        if query(family, 1, target)[12][0] != 0 or irq() != before:
            raise SystemExit("Controller did not return to idle")
        print("PASS controller on, off and idle. No RF discovery or card operations.")


if __name__ == "__main__":
    main()
