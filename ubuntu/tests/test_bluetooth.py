"""Only synthetic device properties and mocked time. No live input nodes or bus."""
from pathlib import Path
import tempfile
import importlib.util
import unittest

path = Path(__file__).resolve().parents[1]/"checks/bluetooth.py"
spec = importlib.util.spec_from_file_location("check_bt", path)
bt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bt)

A = "02:00:00:00:00:01"
B = "02:00:00:00:00:02"
C = "02:00:00:00:00:03"


def path_for(addr):
    return bt.HCI+"/dev_"+addr.replace(":", "_")


def sample(kb=A, mouse=B, *, enabled=True, **changes):
    obj = {bt.HCI: {bt.ADAPTER: {"Powered": enabled}}}
    inputs = {kb: {"keyboard"}, mouse: {"mouse"}}
    for addr in inputs:
        device = dict(Address=addr.lower(), Connected=True, Paired=True, Bonded=True, ServicesResolved=True,
                      Adapter=bt.HCI, Name="private-device")
        if addr == kb:
            device.update(changes)
        obj[path_for(addr)] = {bt.DEVICE: device}
    return bt.match(obj, inputs)


class Bluetooth(unittest.TestCase):
    def test_only_kernel_bluetooth_hid(self):
        with tempfile.TemporaryDirectory() as base:
            root = Path(base)
            hits = []
            for n, (kind, addr) in enumerate((("0005", A), ("0005", A.lower()), ("0003", B),
                                                ("0005", "not known"), ("0005", "00:00:00:00:00:00"))):
                dev = root / f"event{n}" / "device"
                (dev/"id").mkdir(parents=True)
                (dev/"id/bustype").write_text(kind+"\n")
                (dev/"uniq").write_text(addr+"\n")
            def tags(node):
                hits.append(node.name)
                return "ID_INPUT_KEYBOARD=1\n" if node.name == "event0" else "ID_INPUT_MOUSE=1\n"
            result = bt.kernel_roles(root, tags)
            self.assertEqual(result, {A: {"keyboard", "mouse"}})
            self.assertEqual(set(hits), {"event0", "event1"})

    def test_bluez_must_match(self):
        for change in (dict(Blocked=True), dict(ServicesResolved=False), dict(Paired=False),
                       dict(Connected=False), dict(Bonded=False), dict(Adapter="/org/bluez/hci1"),
                       dict(Address=C), dict(Address=""), dict(enabled=False)):
            self.assertFalse(sample(**change)[1]["keyboard"])
        self.assertEqual(sample()[1]["keyboard"], {(path_for(A), A)})
        self.assertEqual(bt.match({}, {A: {"mouse"}})[1]["mouse"], set())

    def test_continuous_and_private(self):
        o = bt.Observer(bt.ROLES)
        o.add(0, sample())
        r = o.result(0)
        self.assertEqual(r["result"], "snapshot")
        self.assertIsNone(r["continuous"])
        for t in range(1, 31):
            o.add(t, sample())
        r = o.result(30)
        self.assertEqual(r["result"], "stable")
        for name in (A, B, "private-device", "dev_02", "hci0"):
            self.assertNotIn(name, str(r))
        self.assertEqual(o.result(31)["result"], "inconclusive")

    def test_short_drop_replaced_device_or_service_gap(self):
        for event in ("lost", "changed", "gap", "power", "offline"):
            o = bt.Observer(bt.ROLES)
            for t in range(31):
                if event=="gap" and 3 <= t <= 10:
                    continue
                if event=="lost" and t==3:
                    o.disconnected(path_for(B))
                o.add(t, sample(mouse=C if event=="changed" and t>=10 else B,
                                enabled=not (t==10 and event=="power"),
                                Connected=not (t==10 and event=="offline")))
            self.assertEqual(o.result(30)["result"], "inconclusive", event)

    def test_mouse_only(self):
        o = bt.Observer(["mouse"])
        for t in range(31):
            o.add(t, sample(Connected=False))
        o.disconnected(path_for(A))
        self.assertEqual(o.result(30)["result"], "stable")
        self.assertFalse(o.result(30)["continuous"]["keyboard"])

    def test_classic_self_reconnect_needs_input_profile_bond_and_same_kernel_address(self):
        obj = {bt.HCI: {bt.ADAPTER: {"Powered": True}}}
        dev = dict(Address=A, Connected=True, Paired=True, Bonded=True,
                   ServicesResolved=False, Adapter=bt.HCI, UUIDs=[bt.HID])
        obj[path_for(A)] = {bt.DEVICE: dev, bt.INPUT: {}}
        self.assertEqual(bt.match(obj, {A: {"mouse"}})[1]["mouse"], {(path_for(A), A)})
        self.assertFalse(bt.match(obj, {B: {"mouse"}})[1]["mouse"])
        for k, v in (("Connected", False), ("Blocked", True), ("Bonded", False),
                     ("Paired", False), ("UUIDs", ["00001812"]), ("UUIDs", [])):
            obj[path_for(A)][bt.DEVICE] = {**dev, k: v}
            self.assertFalse(bt.match(obj, {A: {"mouse"}})[1]["mouse"])
        obj[path_for(A)] = {bt.DEVICE: dev}
        self.assertFalse(bt.match(obj, {A: {"mouse"}})[1]["mouse"])


if __name__ == "__main__":
    unittest.main()
