#!/usr/bin/python3 -I
"""Test transient disconnection handling on a new, private D-Bus.

Run with /usr/bin/python3 -I tests/bluetooth-bus.py on a Linux machine with
python3-dbus and python3-gi. The real system bus and input nodes are unused.
"""
import importlib.util
from pathlib import Path
import subprocess as sp
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import patch
import time

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

DBusGMainLoop(set_as_default=True)
src = Path(__file__).resolve().parents[1]/"checks/bluetooth.py"
spec = importlib.util.spec_from_file_location("check_bt", src)
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)
ADDR = "02:00:00:01:02:03"
PATH = bt.HCI+"/dev_"+ADDR.replace(":", "_")
OM = "org.freedesktop.DBus.ObjectManager"


class Device(dbus.service.Object):
    @dbus.service.signal("org.freedesktop.DBus.Properties", signature="sa{sv}as")
    def PropertiesChanged(self, interface, changed, invalidated):
        pass


class Manager(dbus.service.Object):
    @dbus.service.signal(OM, signature="oas")
    def InterfacesRemoved(self, path, interfaces):
        pass

    @dbus.service.method(OM, in_signature="", out_signature="a{oa{sa{sv}}}")
    def GetManagedObjects(self):
        self.calls += 1
        if self.calls == 5:
            if self.scenario == "interruption":
                # Disconnected and reconnected before the next poll.
                self.device.PropertiesChanged(bt.DEVICE, {"Connected": False}, [])
                self.device.PropertiesChanged(bt.DEVICE, {"Connected": True}, [])
            elif self.scenario == "removed":
                self.InterfacesRemoved(PATH, [bt.DEVICE])
        return {bt.HCI: {bt.ADAPTER: {"Powered": True}},
                PATH: {bt.DEVICE: {"Address": ADDR, "Connected": True, "ServicesResolved": True,
                                   "Paired": True, "Bonded": True, "Adapter": dbus.ObjectPath(bt.HCI)}}}


def serve(location, scenario):
    if not location.startswith("unix:path=/tmp/picasso-bt-test-"):
        raise SystemExit("Private test bus required")
    bus = dbus.bus.BusConnection(location)
    name = dbus.service.BusName("org.bluez", bus=bus, do_not_queue=True)
    manager = Manager(name, "/")
    manager.scenario, manager.calls = scenario, 0
    manager.device = Device(name, PATH)
    print("READY", flush=True)
    loop = GLib.MainLoop()
    GLib.timeout_add_seconds(15, loop.quit)
    loop.run()


def finish(process):
    process.terminate()
    try:
        process.wait(timeout=3)
    except sp.TimeoutExpired:
        process.kill()
        process.wait()


def check(scenario):
    with tempfile.TemporaryDirectory(prefix="picasso-bt-test-", dir="/tmp") as d:
        addr = "unix:path=" + d + "/bus"
        with sp.Popen(["dbus-daemon", "--session", "--nofork", "--nopidfile", "--print-address=1",
                       "--address=" + addr], stdout=sp.PIPE, text=True) as daemon:
            try:
                if not daemon.stdout.readline().strip().split(",")[0] == addr:
                    raise RuntimeError("No test bus")
                with sp.Popen([sys.executable, "-I", __file__, addr, scenario],
                              stdout=sp.PIPE, text=True) as server:
                    try:
                        if server.stdout.readline().strip() != "READY":
                            raise RuntimeError("Test service unavailable")
                        clock = SimpleNamespace(now=0.0)
                        def wait(seconds):
                            clock.now += seconds
                            time.sleep(.015)
                        fake = SimpleNamespace(monotonic=lambda: clock.now, sleep=wait)
                        with patch.object(dbus, "SystemBus", lambda: dbus.bus.BusConnection(addr)), \
                             patch.object(bt, "kernel_roles", return_value={ADDR: {"mouse"}}), \
                             patch.object(bt, "time", fake):
                            result = bt.observe(["mouse"], 30)
                        assert result["result"] == ("stable" if scenario == "stable" else "inconclusive")
                        assert result["present"]["mouse"] and result["samples"] == 21
                        assert ADDR not in str(result) and PATH not in str(result)
                        print("PASS", scenario)
                    finally:
                        finish(server)
            finally:
                finish(daemon)


if __name__ == "__main__":
    if len(sys.argv) == 3:
        serve(*sys.argv[1:])
    else:
        for scenario in ("stable", "interruption", "removed"):
            check(scenario)
