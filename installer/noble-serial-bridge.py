#!/usr/bin/python3 -ISB
"""Pace opaque SSH bytes on the USB ACM console. No command parsing or storage."""
import os
import select
import socket
import time

# Some USB serial receivers lose data on bursts much smaller than one SSH
# window. Limit only the phone-to-PC side. A new small reply can start at once.
BURST = 1024
INTERVAL = 0.006
BUFFER = 32768
IDLE = 28.0


def relay(server, rx=0, tx=1):
    """Bound both queues. Drain the server's final bytes, then release the tty."""
    server.setblocking(False)
    old_rx = os.get_blocking(rx)
    old_tx = os.get_blocking(tx)
    try:
        os.set_blocking(rx, False)
        os.set_blocking(tx, False)
        to_tty = bytearray()
        to_server = bytearray()
        eof = False
        next_write = 0.0
        deadline = time.monotonic() + IDLE
        while not eof or to_tty:
            now = time.monotonic()
            if now >= deadline:
                return
            reads, writes = [], []
            wait = deadline - now
            if not eof:
                if len(to_tty) < BUFFER:
                    reads.append(server)
                if len(to_server) < BUFFER:
                    reads.append(rx)
                if to_server:
                    writes.append(server)
            if to_tty:
                if now >= next_write:
                    writes.append(tx)
                else:
                    wait = min(wait, next_write - now)
            readable, writable, _ = select.select(reads, writes, [], wait)
            moved = False
            if server in readable:
                try:
                    data = server.recv(BUFFER - len(to_tty))
                    if data:
                        to_tty.extend(data)
                        moved = True
                    else:
                        eof = True
                except BlockingIOError:
                    pass
            if not eof and rx in readable:
                try:
                    data = os.read(rx, BUFFER - len(to_server))
                    if not data:
                        return
                    to_server.extend(data)
                    moved = True
                except BlockingIOError:
                    pass
            if not eof and server in writable:
                try:
                    n = server.send(to_server)
                    if n <= 0:
                        return
                    del to_server[:n]
                    moved = True
                except BlockingIOError:
                    pass
            if tx in writable:
                try:
                    n = os.write(tx, to_tty[:BURST])
                    if n <= 0:
                        return
                    del to_tty[:n]
                    next_write = time.monotonic() + INTERVAL
                    moved = True
                except BlockingIOError:
                    pass
            if moved:
                deadline = time.monotonic() + IDLE
    finally:
        os.set_blocking(rx, old_rx)
        os.set_blocking(tx, old_tx)


def main():
    if not os.isatty(0) or not os.isatty(1):
        return 2
    try:
        if os.ttyname(0) != "/dev/ttyGS0" or os.ttyname(1) != "/dev/ttyGS0":
            return 2
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
            server.settimeout(4.0)
            server.connect(("127.0.0.1", 2224))
            relay(server)
    except OSError:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
