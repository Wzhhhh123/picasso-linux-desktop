"""Exercise the rescue channel without a serial device or a private key."""
import base64
import contextlib
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import re
import secrets
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from picasso import cli, transport as tr
from picasso.artifacts import Stop


def host_pin():
    data = b"\0\0\0\x0bssh-ed25519\0\0\0\x20" + secrets.token_bytes(32)
    return "ssh-ed25519 " + base64.b64encode(data).decode("ascii")


class StagedSerialService(unittest.TestCase):
    """Keep the original root archive reproducible and apply the fix at stage."""
    def setUp(self):
        self.stage = (ROOT / "installer/noble-identity.sh").read_text(encoding="utf-8")
        self.transfer = (ROOT / "installer/noble-transfer.sh").read_text(encoding="utf-8")
        self.verify = (ROOT / "installer/noble-verify.sh").read_text(encoding="utf-8")

    def check_change(self, path, variable, target, old, new, marker):
        before = (ROOT / path).read_bytes()
        self.assertEqual(before.count(old), 1)
        after = before.replace(old, new)
        hashes = re.findall(r'echo "([a-f0-9]{64})  \$' + variable + r'"\|sha256sum -c -',
                            self.stage)
        self.assertEqual(hashes, [hashlib.sha256(data).hexdigest() for data in (before, after)])
        self.assertIn(f"{variable}=/{target}", self.stage)
        self.assertIn(target, self.transfer)
        self.assertIn(marker, after.decode("ascii"))
        self.assertIn(marker, self.verify)
        self.assertLess(self.stage.index(hashes[0]), self.stage.index("sed -i"))
        self.assertLess(self.stage.rindex("sed -i"), self.stage.index(hashes[1]))
        return after.decode("ascii")

    def test_loopback_still_key_only_and_no_forwarding(self):
        unit = self.check_change(
            "ubuntu/units/picasso-loopback.service", "unit",
            "etc/systemd/system/picasso-loopback.service",
            b"-s -j -k -p ", b"-s -j -k -K 8 -p ",
            "dropbear -F -E -s -j -k -K 8 -p 127.0.0.1:2224")
        self.assertEqual([line for line in unit.splitlines() if line.startswith("ExecStart=")], [
            "ExecStart=/usr/sbin/dropbear -F -E -s -j -k -K 8 -p 127.0.0.1:2224 "
            "-r /etc/dropbear/host -P /run/dropbear-local.pid"])

    def test_bridge_is_pinned_and_has_no_shell(self):
        relay = self.check_change(
            "ubuntu/lib/picasso-serial", "relay", "usr/local/sbin/picasso-serial",
            b"/usr/bin/nc -N 127.0.0.1 2224",
            b"/usr/bin/python3 -ISB /usr/local/lib/picasso-hw/serial-bridge.py",
            "/usr/bin/python3 -ISB /usr/local/lib/picasso-hw/serial-bridge.py")
        self.assertNotIn("/usr/bin/nc ", relay)
        helper = ROOT / "installer/noble-serial-bridge.py"
        digest = hashlib.sha256(helper.read_bytes()).hexdigest()
        self.assertIn(digest, self.stage)
        self.assertIn(digest, self.verify)
        self.assertIn("usr/local/lib/picasso-hw/serial-bridge.py", self.transfer)
        self.assertIn('server.connect(("127.0.0.1", 2224))', helper.read_text(encoding="utf-8"))
        self.assertNotRegex(relay, r"(?m)^\s*(?:exec\s+)?(?:/bin/)?(?:ba)?sh\b")
        self.assertIn("PICASSO-SSH)", relay)


class UsbNetwork(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("pace", ROOT/"installer/noble-usb-pace.py")
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)

    def test_drop_in_and_hashes(self):
        stage = (ROOT / "installer/noble-identity.sh").read_text(encoding="utf-8")
        transfer = (ROOT / "installer/noble-transfer.sh").read_text(encoding="utf-8")
        verify = (ROOT / "installer/noble-verify.sh").read_text(encoding="utf-8")
        pace = "usr/local/lib/picasso-hw/usb-pace.py"
        conf = "etc/systemd/system/picasso-usb@.service.d/50-pace.conf"
        action = f"ExecStartPre=-/usr/bin/python3 -ISB /{pace}"
        data = (ROOT/"installer/noble-usb-pace.py").read_bytes()
        for path, contents in ((pace, data), (conf, ("[Service]\n"+action+"\n").encode())):
            digest = hashlib.sha256(contents).hexdigest()
            self.assertIn(digest, stage)
            self.assertIn(digest, verify)
            self.assertIn(path, transfer)
            self.assertIn(path, verify)
        for unit in ["picasso-usb.socket", "picasso-usb@.service"]:
            original = (ROOT/"ubuntu/units"/unit).read_bytes()
            self.assertIn(hashlib.sha256(original).hexdigest(), stage)
        self.assertIn("ExecStartPre=-/usr/bin/python3 -ISB $pace", stage)
        self.assertNotIn("ExecStart=/usr/bin/python3", stage)
        self.assertEqual(self.module.RATE, 12 * 1024 * 1024)

    def test_accepted_usb_ssh_only(self):
        import socket
        import struct
        from unittest.mock import Mock
        bind = 25
        with patch.object(socket, "SO_BINDTODEVICE", bind, create=True):
            for family, kind, listening, port, iface, accept in (
                (socket.AF_INET6, socket.SOCK_STREAM, 0, 22, b"usb0\0", True),
                (socket.AF_INET, socket.SOCK_STREAM, 0, 22, b"usb0\0", True),
                (socket.AF_INET6, socket.SOCK_STREAM, 1, 22, b"usb0\0", False),
                (socket.AF_INET, socket.SOCK_STREAM, 0, 2222, b"usb0\0", False),
                (socket.AF_INET, socket.SOCK_STREAM, 0, 22, b"wlan0\0", False),
                (socket.AF_INET, socket.SOCK_STREAM, 0, 2224, b"lo\0", False),
                (socket.AF_INET, socket.SOCK_DGRAM, 0, 22, b"usb0\0", False),
            ):
                fake = Mock()
                fake.family = family
                fake.type = kind
                fake.getsockname.return_value = ("", port)
                value = struct.pack("=Q", self.module.RATE)
                options = {socket.SO_ACCEPTCONN: listening, bind: iface,
                           self.module.SO_MAX_PACING_RATE: value}
                fake.getsockopt.side_effect = lambda level, opt, *size: options[opt]
                self.assertEqual(self.module.pace(fake), accept)
                if accept:
                    fake.setsockopt.assert_called_once_with(socket.SOL_SOCKET,
                                                            self.module.SO_MAX_PACING_RATE, value)
                else:
                    fake.setsockopt.assert_not_called()
                fake.recv.assert_not_called()
                fake.send.assert_not_called()

    @unittest.skipUnless(sys.platform.startswith("linux"), "Linux TCP option")
    def test_loopback_socket_unchanged(self):
        import socket
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            with socket.create_connection(listener.getsockname(), timeout=3) as client:
                accepted, _ = listener.accept()
                with accepted:
                    accepted.settimeout(3)
                    client.sendall(b"ok")
                    option = self.module.SO_MAX_PACING_RATE
                    before = accepted.getsockopt(socket.SOL_SOCKET, option, 8)
                    self.assertFalse(self.module.pace(accepted))
                    self.assertEqual(accepted.getsockopt(socket.SOL_SOCKET, option, 8), before)
                    self.assertEqual(accepted.recv(2), b"ok")


class Options(unittest.TestCase):
    def test_only_ufs_installed(self):
        with patch.object(tr, "usb_link", side_effect=AssertionError), patch.object(tr.sp, "call", side_effect=AssertionError):
            for state in ({}, {"system":"alpine","installed":True}, {"system":"ubuntu"},
                          {"system":"ubuntu","installed":True,"installer":"malformed"}):
                with self.assertRaises(Stop):
                    tr.serial_shell(state)

    def test_no_repair_or_unpinned_fallback(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(tr, "PRIVATE", Path(tmp)), \
             patch.object(tr, "usb_link", side_effect=AssertionError), patch.object(tr, "executable", side_effect=str), \
             patch.object(tr.sp, "call", return_value=0) as call:
            state = dict(system="ubuntu", installed=True, installer=secrets.token_hex(16), ufs_key=host_pin())
            hosts = Path(tmp)/"ufs.hosts"
            with self.assertRaises(Stop):
                tr.serial_shell(state)
            wrong = "picasso-ufs "+host_pin()+"\n"
            hosts.write_text(wrong)
            with self.assertRaises(Stop):
                tr.serial_shell(state)
            self.assertEqual(hosts.read_text(), wrong)
            call.assert_not_called()
            hosts.write_text("picasso-ufs "+state["ufs_key"]+"\n")
            self.assertEqual(tr.serial_shell(state), 0)
            args = call.call_args.args[0]
            self.assertIn("HostKeyAlias=picasso-ufs", args)
            self.assertIn("StrictHostKeyChecking=yes", args)
            self.assertIn("BatchMode=yes", args)
            self.assertIn("UpdateHostKeys=no", args)
            self.assertEqual(call.call_args.kwargs["cwd"], ROOT/"installer")
            self.assertEqual(args[-2], "root@picasso-ufs")
            self.assertIn(state["installer"], args[-1])
            self.assertNotIn("fe80:", str(args))
            self.assertTrue(any(a.startswith("ProxyCommand=") and "serial" in a for a in args))

    def test_pair_excluded(self):
        with patch.object(cli, "serial_shell", side_effect=AssertionError), patch.object(cli, "load", return_value={}), \
             contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(cli.main(["ssh", "--serial", "--pair"]),1)
            with self.assertRaises(SystemExit):
                cli.main(["ssh", "--serial", "--ram"])


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux serial pacing fixture")
class SerialRelay(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("bridge", ROOT/"installer/noble-serial-bridge.py")
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)

    @contextlib.contextmanager
    def connected(self):
        import pty
        import socket
        import tty
        master, slave = pty.openpty()
        tty.setraw(slave)
        left, right = socket.socketpair()
        right.settimeout(4)
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        self.addCleanup(left.close)
        self.addCleanup(right.close)
        errors = []

        def exchange():
            try:
                self.module.relay(left, slave, slave)
            except Exception as e:
                errors.append(e)

        th = threading.Thread(target=exchange, daemon=True)
        th.start()
        try:
            yield master, right, th
        finally:
            right.close()
            th.join(3)
            self.assertFalse(th.is_alive())
            self.assertEqual(errors, [])
            self.assertTrue(os.get_blocking(slave))

    def test_idle_without_server_traffic(self):
        self.module.IDLE = 0.1
        with self.connected() as (_, _, worker):
            worker.join(1)
            self.assertFalse(worker.is_alive())

    def test_only_gadget_tty(self):
        with patch.object(self.module.os, "isatty", return_value=True), \
             patch.object(self.module.os, "ttyname", return_value="/dev/pts/2"), \
             patch.object(self.module.socket, "socket", side_effect=AssertionError):
            self.assertEqual(self.module.main(), 2)

    def test_binary_both_ways_and_final_drain(self):
        import time
        import socket
        import select
        payload = bytes(range(256))*520
        outgoing = b"\nPICASSO-SSH\n\xff" + payload
        incoming = b"SSH-2.0-test\r\n" + payload
        with self.connected() as (fd, peer, _):
            for i in range(0, len(outgoing), 1024):
                sent = outgoing[i:i+1024]
                self.assertEqual(os.write(fd, sent), len(sent))
                got = bytearray()
                while len(got) < len(sent):
                    part = peer.recv(len(sent)-len(got))
                    self.assertTrue(part)
                    got.extend(part)
                self.assertEqual(got, sent)
            started = time.monotonic()
            peer.sendall(incoming)
            peer.shutdown(socket.SHUT_WR)
            output = bytearray()
            while len(output) < len(incoming):
                self.assertTrue(select.select([fd], [], [], 4)[0])
                self.assertLess(time.monotonic()-started, 10)
                part = os.read(fd, 8192)
                self.assertTrue(part)
                output.extend(part)
            # Even a fast pseudo-terminal must not get a single unbounded burst.
            self.assertGreaterEqual(time.monotonic()-started,
                                    (len(incoming)//self.module.BURST-1)*self.module.INTERVAL)
            self.assertEqual(output, incoming)


@unittest.skipUnless(sys.platform.startswith("linux"), "Linux PTY fixture")
class SerialProtocol(unittest.TestCase):
    def setUp(self):
        spec = importlib.util.spec_from_file_location("serial_linux", ROOT/"installer/serial-linux.py")
        self.proxy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.proxy)

    def test_exact_device(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            tty = base/"class"
            tty.mkdir()
            with self.assertRaises(RuntimeError):
                self.proxy.pick_port(tty)
            for i in range(3):
                dev = base/str(i)
                dev.mkdir()
                (dev/"idVendor").write_text("1d6b")
                (dev/"idProduct").write_text("0104" if i else "0002")
                port = dev/"node"
                port.mkdir()
                (tty/("ttyACM"+str(i))).symlink_to(port)
                if i == 1:
                    self.assertEqual(self.proxy.pick_port(tty), Path("/dev/ttyACM1"))
            with self.assertRaises(RuntimeError):
                self.proxy.pick_port(tty)

    def test_coalesced_banner_and_wrong_os(self):
        import pty
        import select
        import tty
        for correct in [True, False]:
            master, slave = pty.openpty()
            seen = []
            tty.setraw(slave)
            banner = b"SSH-2.0-test\r\n" + bytes(range(256))
            def server():
                if not select.select([master], [], [], 4)[0]:
                    return
                seen.append(os.read(master, 64))
                if not correct:
                    os.write(master, b"RAM Linux\nSSH running\n")
                    return
                os.write(master, b"Redmi K30 5G / picasso Ubuntu Linux\nActive root: PICASSO_LINUX / Ubuntu ext4\n")
                os.write(master, b"SSH running\n\n")
                if select.select([master], [], [], 4)[0]:
                    seen.append(os.read(master, 64))
                    os.write(master, b"BEGIN-SSH\n"+banner)
            thread = threading.Thread(target=server)
            thread.start()
            try:
                if correct:
                    self.proxy.start(slave)
                    self.assertEqual(self.proxy.receive(slave, 2048, 2),banner)
                else:
                    with self.assertRaises(RuntimeError):
                        self.proxy.start(slave)
            finally:
                thread.join(5)
                os.close(master)
                os.close(slave)
            expected = [b"PICASSO-STATUS\n"] + ([b"PICASSO-SSH\n"] if correct else [])
            self.assertEqual(seen, expected)


if __name__=="__main__":
    unittest.main()
