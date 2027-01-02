"""No hardware. Exercise the warm-start decision and failure paths."""
import contextlib
import importlib.util
import io
from pathlib import Path
import subprocess as sp
import tempfile
import unittest
from unittest.mock import patch, Mock

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("touch_start", ROOT / "installer/noble-touch-start.py")
t = importlib.util.module_from_spec(spec)
spec.loader.exec_module(t)
P = "[    0.950000] " + t.PANEL
T = t.TOUCH
DATA = [
    P + "pm=0x0c err=0",
    "[   14.550000] " + T + "controller reset pulsed",
    "[   14.780000] " + T + t.FAILED + "0x10119c86, dlm file 0x8b987915 read 0xe893796f",
    "[   23.760000] " + T + t.RESET,
    "[   23.760010] " + T + t.GAP,
]
FAILED = "\n".join(DATA)
SCANNING = "state=0xa3 irq=0 reports=0 contacts=0"
DEAF = "state=0xa0 irq=0 reports=0 contacts=0"


class Panel(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        for obj, name, new in [(t, "TRIED", self.base / "once"), (t, "PENDING", self.base / "pending"),
                               (t, "set_power", Mock()), (t.time, "sleep", Mock()),
                               (t, "screen_on", Mock(return_value=True)), (t, "read", Mock(return_value=SCANNING))]:
            m = patch.object(obj, name, new)
            m.start()
            self.addCleanup(m.stop)
        self.enter_redirect = contextlib.redirect_stdout(io.StringIO())
        self.enter_redirect.__enter__()
        self.addCleanup(self.enter_redirect.__exit__, None, None, None)

    def test_identify_short_recovery_window(self):
        self.assertIs(t.gate(FAILED, 24.1), True)
        self.assertIs(t.gate(FAILED.replace("0x10119c86", "0x8211ad86"), 24.1), True)
        self.assertIs(t.gate(FAILED, 23.4), None)
        self.assertIs(t.gate(FAILED, 26.1), None)
        self.assertIs(t.gate(FAILED, 106), False)
        for i in (0, 2, 3, 4):
            self.assertIsNot(t.gate("\n".join(DATA[:i] + DATA[i+1:]), 24), True)

    def test_healthy_panel_takes_priority(self):
        self.assertIs(t.gate(FAILED.replace("pm=0x0c", "pm=0x9c"), 24), False)
        self.assertIs(t.gate(FAILED.replace("0x10119c86", "0x58e87d07"), 24), False)
        self.assertIs(t.gate(FAILED.replace("err=0", "err=-1"), 24), False)
        self.assertIs(t.gate(FAILED + "\n[   24.000000] " + t.PANEL + "pm=0x9c err=0", 24.1), False)
        self.assertIs(t.gate(FAILED + "\n[   24.000000] " + T + "irq is live (3)", 24.1), False)
        self.assertIs(t.gate(FAILED.replace("0xa0", "0xa3"), 24), False)
        self.assertIs(t.gate(FAILED + "\n[   24.000000] " + T + "controller reset pulsed", 24.1), None)
        self.assertIsNone(t.gate("unrelated output", 24.1))

    def test_do_nothing_with_active_user_or_blank_screen(self):
        for idle, current, detected in ((100, DEAF, False), (6450, SCANNING, False),
                                        (5400, DEAF, True), (5400, DEAF.replace("irq=0", "irq=3"), False)):
            t.read.side_effect = lambda p: current if p == t.SPI/"state" else "0"
            with patch.object(t, "dbus", side_effect=[f"(uint64 {idle},)", "(<0>,)"]), \
                 patch.object(t.Path, "exists", return_value=False):
                self.assertIs(t.quiet(), detected)
        t.screen_on.return_value = False
        self.assertFalse(t.quiet())
        t.set_power.assert_not_called()

    def test_single_cycle_and_no_repetition(self):
        with patch.object(t, "decision", return_value=True), patch.object(t, "quiet", return_value=True), \
             patch.object(t.time, "monotonic", return_value=24.0):
            self.assertTrue(t.recover())
            self.assertTrue(t.TRIED.exists())
            self.assertFalse(t.PENDING.exists())
            self.assertTrue(t.recover())
        self.assertEqual([c.args[0] for c in t.set_power.call_args_list], [3, 0])

    def test_second_gate_closes_before_cycle(self):
        with patch.object(t, "decision", side_effect=[True, False, False]), \
             patch.object(t, "quiet", return_value=True), patch.object(t.time, "monotonic", return_value=24):
            self.assertTrue(t.recover())
        t.set_power.assert_not_called()
        self.assertFalse(t.TRIED.exists())

    def test_restore_even_if_off_call_times_out(self):
        t.set_power.side_effect = [sp.TimeoutExpired("gdbus", 5), None]
        with self.assertRaises(sp.TimeoutExpired):
            t.cycle()
        self.assertEqual([c.args[0] for c in t.set_power.call_args_list], [3, 0])
        self.assertFalse(t.PENDING.exists())

    def test_stop_hook_never_turns_display_off(self):
        self.assertTrue(t.back_on())
        t.set_power.assert_not_called()
        t.screen_on.return_value = False
        with self.assertRaises(RuntimeError):
            t.cycle()
        self.assertTrue(t.PENDING.exists())
        t.screen_on.return_value = True
        self.assertTrue(t.back_on())
        self.assertFalse(t.PENDING.exists())
        self.assertEqual([c.args[0] for c in t.set_power.call_args_list], [3, 0, 0, 0])

    def test_recovery_timeout_is_not_success(self):
        t.read.return_value = DEAF
        self.assertFalse(t.cycle())
        self.assertTrue(t.TRIED.exists())
        self.assertFalse(t.PENDING.exists())
        self.assertEqual([c.args[0] for c in t.set_power.call_args_list], [3, 0])

    def test_session_call_is_fixed_and_unprivileged(self):
        with patch.object(t.sp, "check_output", return_value="()\n") as req:
            self.assertEqual(t.dbus(t.DISPLAY, "method", "arg"), "()")
        args, opts = req.call_args
        self.assertEqual(args[0][0], "/usr/bin/gdbus")
        self.assertEqual(opts["user"], 1000)
        self.assertEqual(opts["group"], 1000)
        self.assertEqual(opts["extra_groups"], ())
        self.assertNotIn("shell", opts)
        self.assertEqual(opts["env"]["DBUS_SESSION_BUS_ADDRESS"], "unix:path=/run/user/1000/bus")


if __name__ == "__main__":
    unittest.main()
