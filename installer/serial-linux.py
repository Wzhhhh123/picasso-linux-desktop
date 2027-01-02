#!/usr/bin/env python3
"""SSH ProxyCommand for the paired Ubuntu UFS serial server. Linux only."""
import fcntl
import os
from pathlib import Path
import select
import sys
import termios
import time
import tty


def pick_port(base=Path("/sys/class/tty")):
    matches = []
    for port in base.glob("ttyACM*"):
        for parent in port.resolve().parents:
            if (parent/"idVendor").exists() and (parent/"idProduct").exists():
                if ((parent/"idVendor").read_text().strip() == "1d6b" and
                        (parent/"idProduct").read_text().strip() == "0104"):
                    matches.append(port.name)
                break
    if len(matches) != 1:
        raise RuntimeError("Connect exactly one Picasso USB serial device.")
    return Path("/dev") / matches[0]


def send(fd, data):
    while data:
        if not select.select([], [fd], [], 8)[1]:
            raise RuntimeError("Serial write timeout")
        chunk = os.write(fd, data)
        if chunk <= 0:
            raise RuntimeError("Serial disconnected")
        data = data[chunk:]


def receive(fd, size, timeout):
    if timeout <= 0 or not select.select([fd], [], [], timeout)[0]:
        return b""
    data = os.read(fd, size)
    if not data:
        raise RuntimeError("Serial link closed")
    return data


def start(fd):
    before = time.monotonic()
    report = b""
    while time.monotonic()-before < 10 and len(report) < 16384:
        send(fd, b"PICASSO-STATUS\n")
        end = time.monotonic()+1.0
        while time.monotonic() < end and len(report) < 16384:
            report += receive(fd, 2048, end-time.monotonic())
            if b"SSH running" in report:
                break
        if b"SSH running" in report:
            break
    if not all(s in report for s in (b"Redmi K30 5G / picasso Ubuntu Linux",
                                     b"Active root: PICASSO_LINUX / Ubuntu ext4", b"SSH running")):
        raise RuntimeError("The installed Ubuntu serial server is not ready.")
    send(fd, b"PICASSO-SSH\n")
    # Consume exactly the control line. Preserve even a coalesced SSH banner.
    end = time.monotonic()+10
    line = bytearray()
    for _ in range(4096):
        b = receive(fd, 1, end-time.monotonic())
        if not b:
            break
        line.extend(b)
        if b == b"\n":
            if line.strip() == b"BEGIN-SSH":
                return
            line.clear()
    raise RuntimeError("No serial SSH handshake")


def bridge(fd):
    previous = termios.tcgetattr(fd)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        tty.setraw(fd)
        termios.tcflush(fd, termios.TCIFLUSH)
        start(fd)
        while True:
            for source in select.select([fd, 0], [], [])[0]:
                part = os.read(source, 4096)
                if not part:
                    return
                send(1 if source == fd else fd, part)
    finally:
        termios.tcsetattr(fd, termios.TCSANOW, previous)


if __name__ == "__main__":
    try:
        fd = os.open(pick_port(), os.O_RDWR | os.O_NOCTTY | os.O_NOFOLLOW)
        try:
            bridge(fd)
        finally:
            os.close(fd)
    except (RuntimeError, OSError, termios.error) as error:
        sys.exit("Picasso serial: " + str(error))
