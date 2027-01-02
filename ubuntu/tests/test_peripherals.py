"""Only in-memory test signals and synthetic sysfs. No hardware or user input."""
from array import array
import contextlib
import importlib.util
import io
import os
from pathlib import Path
import random
import sys
import tempfile
from unittest.mock import Mock
import unittest

CHECKS = Path(__file__).resolve().parents[1] / "checks"


def load(name):
    spec = importlib.util.spec_from_file_location(name, CHECKS/(name+".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


power = load("power")
touch = load("touch")
desktop = load("desktop")
memory = load("memory")
if os.name == "posix":
    audio = load("audio")


class Memory(unittest.TestCase):
    def test_high_ram_and_range_crossing(self):
        regions = "80000000-11fffffff : System RAM\n  82000000-82000fff : Kernel code\n"
        regions += "120000000-27fffffff : System RAM\n"
        report = memory.summary("MemTotal:    7536640 kB\nMemAvailable:   64000 kB\n", "0-5,6,7", regions)
        self.assertEqual(report["mem_total_mib"],7360)
        self.assertTrue(report["linux_sees_more_than_6gib"])
        self.assertFalse(report["installed_capacity_inferred"])
        self.assertEqual(report["online_cpus"],8)
        self.assertEqual(report["physical_ranges"],{"ranges":2, "system_ram_mib":8192,
                                                     "above_4g_address_mib":6144})
        self.assertNotIn("80000000",str(report))

    def test_reference_value_and_hidden_ranges_inconclusive(self):
        for regions in ("", "00000000-00000000 : System RAM\n", "04000000-043fffff : reserved\n"):
            report = memory.summary(f"MemTotal: {5305*1024} kB\n","0-7",regions)
            self.assertFalse(report["linux_sees_more_than_6gib"])
            self.assertIsNone(report["physical_ranges"])

    def test_malformed_or_overlapping_ranges(self):
        for text in ("ffff-0000 : System RAM","1000-2fff : System RAM\n2000-4fff : System RAM",
                     "1111-2000 : System RAM", "bad line : System RAM"):
            with self.assertRaises(ValueError):
                memory.banks(text)
        for value in ("0-8","1-0","0,0","0-4,3-6",""):
            with self.assertRaises(ValueError):
                memory.count_online(value)


class Desktop(unittest.TestCase):
    def test_panel_geometry(self):
        spec = ("DSI-1", "manufacturer", "model", "private")
        modes = [("1", 1080, 2400, 120.0, 1.0, [1.0, 2.0], {"is-current": True})]
        physical = [(spec, modes, {"is-builtin": True})]
        for i, size in enumerate(([540,1200],[1200,540],[540,1200],[1200,540])):
            logical = [(0,0,2.0,i,True,[spec],{})]
            result = desktop.display_state(physical,logical)
            self.assertEqual(result["logical"],size)
            self.assertTrue(result["internal_panel"])
            self.assertNotIn("private",str(result))
        for other in ([], physical*2, [(spec, [], {})], [(spec, modes, {})]):
            self.assertFalse(desktop.display_state(other,logical)["internal_panel"])

    def test_menu_requires_the_winning_launcher(self):
        for name, record in desktop.APPS.items():
            app = Mock()
            app.should_show.return_value = True
            app.get_id.return_value = record[0]
            app.get_string.return_value = record[2]
            app.get_executable.return_value = "/usr/local/bin/" + record[1]
            def check(entry=app, icon=True, cmd=True):
                return desktop.visibility(entry, record, lambda p: cmd, lambda i: icon, [record[0]])
            self.assertTrue(all(check().values()))
            self.assertFalse(check(None)["visible"])
            self.assertFalse(check(cmd=False)["visible"])
            self.assertFalse(check(icon=False)["icon"])
            app.should_show.return_value = False
            self.assertFalse(check()["visible"])
            app.should_show.return_value = True
            app.get_executable.return_value = "/usr/bin/sh"
            self.assertFalse(check()["visible"])


class Touch(unittest.TestCase):
    def sequence(self, *, count=2, drop=False, release=True, motion=True, repeat_id=False):
        t = touch.Contacts()
        for frame in range(6):
            for slot in range(count):
                t.accept(touch.EV_ABS, touch.SLOT, slot)
                if not frame:
                    t.accept(touch.EV_ABS, touch.TRACKING, 41 if repeat_id else 41+slot)
                if motion or not frame:
                    t.accept(touch.EV_ABS, touch.X, 172+frame)
            t.accept(touch.EV_SYN, touch.SYN_REPORT, 0)
        if drop:
            t.accept(touch.EV_SYN, touch.SYN_DROPPED, 0)
        if release:
            for slot in range(count):
                t.accept(touch.EV_ABS, touch.SLOT, slot)
                t.accept(touch.EV_ABS, touch.TRACKING, -1)
                t.accept(touch.EV_SYN, touch.SYN_REPORT, 0)
        return t.result()

    def test_two_distinct_contacts_and_release(self):
        valid = self.sequence()
        self.assertEqual(valid, dict(frames=8, max_simultaneous=2, longest_multi_frames=6,
                                     released=True, dropped=0, two_finger_motion=True))
        self.assertNotIn("172", str(valid))
        self.assertNotIn("41", str(valid))

    def test_missing_data_never_passes(self):
        for item in (dict(count=1), dict(drop=True), dict(release=False), dict(motion=False),
                     dict(repeat_id=True)):
            self.assertFalse(self.sequence(**item)["two_finger_motion"])

    def test_touchscreen_tag(self):
        touch.check_tags("ID_INPUT_TOUCHSCREEN=1\n")
        for tags in ("", "ID_INPUT_TOUCHPAD=1", "ID_INPUT_TOUCHSCREEN=1\nID_INPUT_MOUSE=1"):
            with self.assertRaises(RuntimeError):
                touch.check_tags(tags)


class Power(unittest.TestCase):
    def test_charging_requires_both_indications(self):
        row = ("Charging", 3800000, -420000, 42)
        self.assertEqual(power.summarize([row]*7, 60)["result"], "net_inflow_observed")
        self.assertEqual(power.summarize([row]*7, 50)["result"], "inconclusive")
        self.assertEqual(power.summarize([row]*2, 120)["result"], "inconclusive")
        for ua in (0, -10, 540000):
            rows = [("Charging", 3800000, ua, 12+10*i) for i in range(7)]
            report = power.summarize(rows, 60)
            self.assertEqual(report["result"], "inconclusive")
            self.assertEqual(report["largest_gauge_step_pct"], 10)

    def test_mixed_and_full(self):
        lose = ("Discharging", 3700000, 290000, 36)
        gain = ("Charging", 3800000, -290000, 36)
        self.assertEqual(power.summarize([lose]*8, 70)["result"], "net_outflow_observed")
        self.assertEqual(power.summarize([lose]*6+[gain], 70)["result"], "inconclusive")
        self.assertEqual(power.summarize([("Full", 4300000, 30, 100)]*7, 60)["result"], "reported_full")

    def test_invalid_sample_and_no_writes(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            fields = dict(type="Battery", present="1", status="Charging", voltage_now="3900000",
                          current_now="-200000", capacity="46")
            for key, value in fields.items():
                (folder/key).write_text(value)
            self.assertEqual(power.sample(folder), ("Charging",3900000,-200000,46))
            self.assertEqual({i.name:i.read_text() for i in folder.iterdir()}, fields)
            for key, bad in dict(present="0", voltage_now="-30", current_now="??", capacity="101",
                                 status="Error", type="USB").items():
                (folder/key).write_text(bad)
                with self.assertRaises(ValueError):
                    power.sample(folder)
                (folder/key).write_text(fields[key])


@unittest.skipUnless(os.name == "posix" and sys.byteorder == "little", "Linux audio analysis")
class Audio(unittest.TestCase):
    def test_synthetic_tones_in_correct_order(self):
        mono = array("h", audio.tones())[::2]
        pad = array("h", [0])*(audio.RATE//3)
        rng = random.Random(3)
        noisy = array("h", (int(v * .12) + rng.randint(-100,100) for v in pad+mono+pad))
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertTrue(audio.evaluate(noisy.tobytes()))
            self.assertFalse(audio.evaluate(noisy[::-1].tobytes()))
            self.assertFalse(audio.evaluate(bytes(audio.RATE*3)))
            with self.assertRaises(RuntimeError):
                audio.evaluate(b"\0"*8)

    def test_route_is_internal_and_unmuted(self):
        for kind, name in (("source","alsa_input.platform-sound.HiFi__Mic__source"),
                           ("sink","alsa_output.platform-sound.HiFi__Speaker__sink")):
            row = {"name":name, "mute":False}
            self.assertEqual(audio.endpoint(kind,name,[row]), name)
            for invalid in ([], [row,row], [dict(row, mute=True)], [dict(row, name="other")]):
                with self.assertRaises(RuntimeError):
                    audio.endpoint(kind,name,invalid)

    def test_monitor_or_bluetooth_cannot_pass(self):
        for name in ("alsa_output.platform-sound.HiFi__Speaker__sink.monitor",
                     "alsa_input.platform-sound.HiFi__Mic__source.monitor", "bluez_input.unknown.Mic",
                     "alsa_input.usb.Test.Mic", "alsa_input.platform-sound.HiFi__Headset__source"):
            with self.assertRaises(RuntimeError):
                audio.endpoint("source",name,[{"name":name, "mute":False}])


if __name__ == "__main__":
    unittest.main()
