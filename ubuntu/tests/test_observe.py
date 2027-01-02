import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
import subprocess

spec = importlib.util.spec_from_file_location("observe", Path(__file__).resolve().parents[1]/"checks/observe.py")
monitor = importlib.util.module_from_spec(spec)
spec.loader.exec_module(monitor)


class CounterTest(unittest.TestCase):
    labels = " ".join("CPU%d" % n for n in range(8)) + "\n"
    irq = labels + "33: 1 2 3 4 5 6 7 8 GICv3 123 arch_timer\n" + "76: 0 9 0 0 0 1 0 0 GICv3 8 984000.spi\n"
    soft = labels + "RCU: 1 2 3 4 5 6 7 8\n"

    def test_counter_filter(self):
        extra = "42: 0 4 0 0 0 0 0 0 GICv3 17 TestIdentifier\n"
        values = monitor.counters(self.irq+extra, self.soft)
        self.assertEqual(set(values), {"timer", "spi_irq", "rcu"})
        self.assertEqual(values["spi_irq"], 10)
        self.assertEqual(values["timer"], list(range(1, 9)))
        self.assertNotIn("TestIdentifier", str(values))

    def test_missing_columns_do_not_generate_a_false_flat_counter(self):
        self.assertEqual(monitor.counters(self.irq, self.soft.replace("CPU7", "CPU9")), {})
        self.assertEqual(monitor.counters("", self.soft), {})
        self.assertNotIn("timer", monitor.counters(self.irq.replace("1 2 3", "1 2 *"), self.soft))

    def test_unprivileged_ping(self):
        with patch.object(monitor.sp, "run") as run:
            run.return_value.returncode = 0
            self.assertIsInstance(monitor.gui_ping(), float)
            self.assertEqual(run.call_args.kwargs["user"], 1000)
            self.assertEqual(run.call_args.kwargs["extra_groups"], ())
            self.assertEqual(run.call_args.kwargs["stdout"], subprocess.DEVNULL)
            run.side_effect = subprocess.TimeoutExpired("gdbus", 4)
            self.assertIsNone(monitor.gui_ping())
