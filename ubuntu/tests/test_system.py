import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("target", Path(__file__).resolve().parents[1]/"checks/system.py")
target = importlib.util.module_from_spec(spec)
spec.loader.exec_module(target)


class Boot(unittest.TestCase):
    def test_mount_is_bind_subtree_on_userdata(self):
        line = "17 4 8:34 /ubuntu-noble / rw,noatime shared:1 - ext4 /dev/sda34 rw,errors=remount-ro"
        self.assertTrue(target.mounted(line, "8:34"))
        self.assertFalse(target.mounted(line, "8:3"))
        for a, b in (("/ubuntu-noble", "/"), (" / rw", " / ro"), ("/dev/sda34", "/dev/sda33"),
                     ("shared:1 - ext4", "shared:1 - squashfs"), (" / rw", " /other rw")):
            self.assertFalse(target.mounted(line.replace(a, b), "8:34"))

    def test_short_lived_and_frozen_heartbeat(self):
        ok = {"action":"none", "uptime_s":180, "rcu_stalls":0, "frozen_cpus":[]}
        self.assertTrue(target.fresh(json.dumps(ok), 190))
        for record in (dict(ok, action="paused"), dict(ok, uptime_s=100), dict(ok, uptime_s=200),
                       dict(ok, rcu_stalls=1), dict(ok, frozen_cpus=[0]), {}):
            self.assertFalse(target.fresh(json.dumps(record), 190))
        self.assertFalse(target.fresh("truncated", 190))

    def test_counts_not_lines_or_identifiers(self):
        report = target.ring_counts("watchdog: Hard watchdog permanently disabled\n"
                    "wlan0: deauthenticated from private-device\n"
                    "msm: hangcheck detected gpu lockup\nufshcd fatal error\n"
                    "remoteproc1: crash detected\nrcu: INFO: rcu_preempt detected stalls on CPUs/tasks:\n")
        self.assertEqual(report, {"gpu":1, "storage":1, "wlan_deauth":1, "wlan_timeout":0,
                                  "kernel":1, "firmware":1, "touch":0})
        self.assertNotIn("private-device", str(report))

    def test_touch_transfer_failure_chain(self):
        events = ("picasso-nvt-vendor spi0.0: SPI transfer timed out\n"
                  "geni_spi 984000.spi: Failed to cancel m_cmd\n"
                  "geni_spi 984000.spi: Failed to abort m_cmd\n"
                  "geni_spi 984000.spi: Failed to cancel/abort m_cmd\n"
                  "geni_spi 984000.spi: DMA TX RESET failed\n"
                  "geni_spi 984000.spi: DMA RX RESET failed\n"
                  "geni_spi 984001.spi: DMA RX RESET failed\n"
                  "picasso-nvt-vendor spi0.0: irq is live")
        self.assertEqual(target.ring_counts(events)["touch"], 6)

    def test_anonymous_spi_counts(self):
        with tempfile.TemporaryDirectory() as tmp:
            dev = Path(tmp)/"984000.spi/spi_master/spi0/spi0.0"
            (dev/"statistics").mkdir(parents=True)
            self.assertEqual(target.spi_counts(dev), {})
            for name in ("transfers", "errors", "timedout", "transfer_bytes_histo_32-63",
                         "transfer_bytes_histo_64-127"):
                (dev/"statistics"/name).write_text("735\n" if name == "transfers" else "0\n")
            self.assertEqual(target.spi_counts(dev)["transfers"], 735)
            (dev/"statistics/errors").write_text("bad\n")
            self.assertEqual(target.spi_counts(dev), {})

    def test_device_node_is_not_a_scanning_touch_controller(self):
        ok = "state=0xa3 irq=0 reports=0 contacts=0"
        self.assertTrue(target.touch_scanning(ok))
        for status in ("", "0xa3", "state=0xa3", ok.replace("0xa3", "0xa0"),
                       ok.replace("0xa3", "0xff"), ok.replace("0xa3", "0xa1")):
            self.assertFalse(target.touch_scanning(status))

    def test_partition_protection(self):
        with tempfile.TemporaryDirectory() as tmp:
            block = Path(tmp)
            self.assertFalse(target.guards(block))
            for part in ("sda23", "sda33", "sda34", "sde33", "sde47", "sde48", "sde55",
                         "sdf2", "sdf3", "sdf4", "sdf5", "sdb1"):
                (block/part).mkdir()
                (block/part/"ro").write_text("0" if part == "sda34" else "1")
            self.assertTrue(target.guards(block))
            (block/"sdb1/ro").write_text("0")
            self.assertFalse(target.guards(block))

    def test_missing_service_never_counted(self):
        with patch.object(target, "command", return_value="Id=ssh.service\nActiveState=active\n\n"
                          "ActiveState=inactive\nId=picasso-health.service\n"):
            status = target.unit_set()
            self.assertTrue(status["ssh.service"])
            self.assertFalse(status["picasso-health.service"])
            self.assertFalse(status["picasso-watchdog.service"])
            self.assertFalse(status["gdm.service"])
