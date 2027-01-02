"""Local-only, synthetic network fixtures for the optional Wi-Fi probe."""
import contextlib
import importlib.machinery
import importlib.util
import io
import json
import ipaddress
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch


file = Path(__file__).resolve().parents[1] / "bin/picasso-wifi-check"
loader = importlib.machinery.SourceFileLoader("wifi_check", str(file))
spec = importlib.util.spec_from_loader(loader.name, loader)
probe = importlib.util.module_from_spec(spec)
loader.exec_module(probe)


def network(addr="172.17.0.5", mask=24, peer="172.17.0.1"):
    return ([dict(dev="wlan0", protocol="dhcp", dst="default", gateway=peer)],
            [dict(ifname="wlan0", flags=["UP"], addr_info=[dict(local=addr, prefixlen=mask)])])


class WifiProbe(unittest.TestCase):
    def test_iproute2_unfiltered_default_includes_device(self):
        routes, addresses = network()
        data = {"nmcli": "a" * 32, "route": json.dumps(routes), "address": json.dumps(addresses)}
        def output(cmd, *args):
            if cmd.endswith("nmcli"):
                return data["nmcli"]
            if "route" in args:
                self.assertEqual(args, ("-4", "-j", "route", "show", "default"))
                return data["route"]
            self.assertEqual(args[-4:], ("dev", "wlan0", "scope", "global"))
            return data["address"]
        with patch.object(probe, "output", side_effect=output), patch.object(Path, "read_text", return_value="up\n"):
            self.assertEqual(probe.current()[1:], probe.select(routes, addresses))
            del routes[0]["dev"]
            data["route"] = json.dumps(routes)
            with self.assertRaises(ValueError):
                probe.current()

    def test_valid(self):
        for prefix in ("10.240.0", "172.16.0", "172.31.0", "192.168.0"):
            self.assertEqual(probe.select(*network(prefix+".2", 24, prefix+".1")),
                             (ipaddress.IPv4Interface(prefix+".2/24"), ipaddress.IPv4Address(prefix+".1")))

    def test_rejects_nonlocal_or_special_gateway(self):
        for gateway in ("172.17.0.0", "172.17.0.255", "172.17.0.5", "172.17.1.1", "192.168.1.1", "192.0.2.1"):
            self.assertIsNone(probe.select(*network(peer=gateway)))
        for addr, mask, peer in (("172.17.0.5", 8, "172.17.0.1"), ("192.0.2.5", 24, "192.0.2.1"),
                                 ("127.0.0.8", 8, "127.0.0.1"), ("169.254.11.2", 16, "169.254.11.1")):
            self.assertIsNone(probe.select(*network(addr, mask, peer)))

    def test_rejects_wrong_route_or_interface(self):
        routes, devices = network()
        for r, d in ((routes*2, devices), (routes, devices*2), (routes, []), ([], devices)):
            self.assertIsNone(probe.select(r, d))
        for key, val in (("dev", "usb0"), ("protocol", "static"), ("dst", "10.0.0.0/8")):
            self.assertIsNone(probe.select([{**routes[0], key: val}], devices))
        for key, val in (("ifname", "tun0"), ("flags", []), ("addr_info", devices[0]["addr_info"]*2)):
            self.assertIsNone(probe.select(routes, [{**devices[0], key: val}]))

    def test_bound_and_stop_on_change(self):
        local = probe.select(*network())
        start = ("first", *local)
        for changed in (("second", *local), ("first", *probe.select(*network(peer="172.17.0.9")))):
            with patch.object(probe, "current", side_effect=[start, start, changed]), \
                 patch.object(probe.time, "sleep") as wait, patch.object(subprocess, "run") as run, \
                 contextlib.redirect_stdout(io.StringIO()) as log, self.assertRaises(SystemExit):
                run.return_value.returncode = 0
                probe.check(3)
            self.assertEqual(log.getvalue(), "replies 1/1\n")
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0], ["/usr/bin/ping", "-n", "-I", "wlan0", "-t", "1", "-s",
                                                     "0", "-c", "1", "-W", "1", "172.17.0.1"])
            wait.assert_called_once_with(20)

    def test_no_retry_loop(self):
        with patch.object(probe, "current", return_value=("first", *probe.select(*network()))), \
             patch.object(probe.time, "sleep") as wait, patch.object(subprocess, "run") as run, \
             contextlib.redirect_stdout(io.StringIO()) as log:
            run.return_value.returncode = 1
            self.assertEqual(probe.check(3), 0)
            self.assertEqual(run.call_count, 3)
            self.assertEqual(wait.call_count, 2)
            self.assertTrue(log.getvalue().endswith("replies 0/3\n"))
            run.return_value.returncode = 2
            with self.assertRaises(SystemExit):
                probe.check(3)
            self.assertEqual(run.call_count, 4)


if __name__ == "__main__":
    unittest.main()
