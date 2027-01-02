#!/usr/bin/python3 -ISB
"""Pace replies on one systemd-accepted USB SSH socket, before Dropbear runs."""
import os
import socket
import struct
import sys

# Linux asm-generic/socket.h, including ARM64. Bytes per second, per connection.
SO_MAX_PACING_RATE = getattr(socket, "SO_MAX_PACING_RATE", 47)
RATE = 12 * 1024 * 1024


def pace(sock):
    if (sock.family not in (socket.AF_INET, socket.AF_INET6)
            or sock.type != socket.SOCK_STREAM
            or sock.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)
            or sock.getsockname()[1] != 22
            or sock.getsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, 16) != b"usb0\0"):
        return False
    sock.getpeername()  # Must be an established connection. Do not retain the address.
    value = struct.pack("=Q", RATE)
    sock.setsockopt(socket.SOL_SOCKET, SO_MAX_PACING_RATE, value)
    return sock.getsockopt(socket.SOL_SOCKET, SO_MAX_PACING_RATE, len(value)) == value


def main():
    if not sys.platform.startswith("linux") or os.geteuid() != 0:
        return 2
    try:
        # Never read from, write to, or change blocking mode on SSH's socket.
        with socket.socket(fileno=os.dup(0)) as sock:
            if pace(sock):
                return 0
    except (OSError, ValueError, AttributeError):
        pass
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
