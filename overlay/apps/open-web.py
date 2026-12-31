#!/usr/bin/python3 -I
"""Forward only web links to the desktop. Never interpret a shell command."""
import socket, sys
if len(sys.argv)!=2:sys.exit(2)
raw=sys.argv[1].encode('utf-8')
if len(raw)>16384 or not raw.lower().startswith((b'https://',b'http://')):sys.exit(3)
with socket.socket(socket.AF_UNIX,socket.SOCK_SEQPACKET) as sock:
    sock.settimeout(5)
    sock.connect('/run/web.sock')
    sock.sendall(raw)
    sys.exit(0 if sock.recv(8)==b'OK' else 4)
