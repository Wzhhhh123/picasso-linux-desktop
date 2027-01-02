"""Offline kernel-stall and reboot tests with simulated time, files and ioctl."""
import importlib.util
from importlib.machinery import SourceFileLoader
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

LIB = Path(__file__).resolve().parents[1] / "lib"


def load(name):
    filename = str(LIB / ("picasso-"+name))
    spec = importlib.util.spec_from_loader(name, SourceFileLoader(name, filename))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


health = load("health")
if os.name == "posix":
    wdt = load("watchdog")


def waits(tid=1):
    return {(tid+n, 42, prefix):prefix for n, prefix in enumerate(
        ("synchronize_rcu", "rcu_exp_wait_wake", "rtnl_lock", "rtnl_getlink", "hci_get_conn_info"))}


def sample(now, stalled=True):
    return {0:(now+5, now+8), 1:(31, 32) if stalled else (31+now, 32+now)}


class Detection(unittest.TestCase):
    def test_core_parser(self):
        lines = "  CPU0 CPU1 CPU5\n 14: 56 75 44 GICv3 30 Level arch_timer\n"
        soft = "   CPU0 CPU1  CPU5\n TIMER: 1 2 3\n RCU: 91 32 21\n"
        self.assertEqual(health.cpu_counters(lines, soft), {0:(56,91),1:(75,32),5:(44,21)})
        for bad in ("", "CPU0\n", lines.replace("75","?"), lines.replace("CPU5","CPU6"),
                    lines.replace("arch_timer","timer"), lines.replace("56 75","75")):
            self.assertEqual(health.cpu_counters(bad, soft), {})

    def test_multithreaded_process_and_no_private_data(self):
        with tempfile.TemporaryDirectory() as base:
            for tid, state in ((51,"S"), (75,"D"), (97,"D")):
                d = Path(base)/"51/task"/str(tid)
                d.mkdir(parents=True)
                (d/"stat").write_text(f"{tid} (private) data) {state} "+"1 "*18+"670 776\n")
                (d/"wchan").write_text("synchronize_rcu_normal.part.0" if tid != 97 else "other")
            blocked=health.blocked_threads(Path(base))
            self.assertEqual(blocked,{(75,670,"synchronize_rcu"):"synchronize_rcu"})
            _, record, _ = health.Detector().update(10,blocked,{},0)
            self.assertNotIn("private", json.dumps(record))
            self.assertNotIn("670", json.dumps(record))

    def test_known_rcu_and_network_pattern(self):
        d = health.Detector()
        persisted = []
        for t in range(0,121,10):
            reason, record, save = d.update(t, waits(), {}, 0)
            if save:
                persisted.append(t)
            self.assertEqual(reason, "rcu-network" if t == 120 else None)
        self.assertEqual(persisted,[20,120])

    def test_many_transient_waits_should_not_restart(self):
        d = health.Detector()
        for t in range(0,601,10):
            self.assertIsNone(d.update(t,waits(10*t),sample(t,False),t)[0])

    def test_waits_must_be_continuous(self):
        d = health.Detector()
        for t in range(0,221,10):
            jobs = waits() if t != 110 else {}
            self.assertIsNone(d.update(t,jobs,{},None)[0])

    def test_idle_cpus_no_reboot_even_with_one_old_stall(self):
        d = health.Detector()
        for t in range(0,1201,10):
            self.assertIsNone(d.update(t,{},sample(t), 6 if t>=30 else 5)[0])

    def test_fresh_repeat_rcu_and_same_frozen_core(self):
        d = health.Detector()
        for t in range(0,121,10):
            stalls = int(t>=20)+int(t>=95)
            result, record, save = d.update(t,{},sample(t),stalls)
            self.assertEqual(result,"rcu-cpu" if t>=120 else None)
        self.assertEqual(record["frozen_cpus"],[1])
        self.assertTrue(save)

    def test_missing_data_cpu_hotplug_counter_reset_and_large_gaps(self):
        for case in ("missing","offline","gap","reset","advanced","new"):
            d = health.Detector()
            for t in range(0,141,10):
                cpus = sample(t)
                rcu = int(t>=20)+int(t>=80)
                if t==90:
                    if case=="missing":
                        cpus={}
                    if case=="offline":
                        cpus.pop(1)
                    if case=="reset":
                        rcu=0
                    if case=="advanced":
                        cpus=sample(t,False)
                if case=="new" and t <= 90:
                    cpus=sample(t, False)
                if case=="gap" and 60<=t<=100:
                    continue
                self.assertIsNone(d.update(t,{},cpus,rcu)[0],case)

    def test_all_counters_stale_is_not_independent_evidence(self):
        d = health.Detector()
        for t in range(0,301,10):
            self.assertIsNone(d.update(t,{},sample(0),t)[0])

    def test_gpu_or_storage_waits_alone_never_restart(self):
        d = health.Detector()
        blocked = {i:s for i,s in enumerate(("msm_gpu","ufshcd","drm_atomic","ext4_sync_file","rtnl_lock"))}
        for t in range(0,501,10):
            self.assertIsNone(d.update(t,blocked,sample(t,False),0)[0])


@unittest.skipUnless(os.name=="posix","Linux watchdog fixtures")
class Watchdog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        env = patch.multiple(wdt,FLAG=self.dir/"flag",PAUSE=self.dir/"pause",
                             REQUEST=self.dir/"request",STOP=False)
        env.start()
        self.addCleanup(env.stop)

    def test_three_boot_guard_not_three_service_restarts(self):
        for boot in ("a","b","c"):
            for _ in range(6):
                self.assertTrue(wdt.guard(boot))
        self.assertFalse(wdt.guard("d"))
        self.assertTrue(wdt.PAUSE.exists())

    def test_bad_counter_pauses(self):
        wdt.FLAG.write_text("corrupt")
        self.assertFalse(wdt.guard("d"))
        self.assertTrue(wdt.PAUSE.exists())

    def test_clean_stop_clears(self):
        self.assertTrue(wdt.guard("a"))
        wdt.clear()
        self.assertFalse(wdt.FLAG.exists())

    def test_one_boot_request_no_links_stale_or_untrusted(self):
        now=1000
        for value, expected in (({},None), ([],None), ({"reason":"load","issued":990},None),
                                ({"reason":"rcu-cpu","issued":500},None),
                                ({"reason":"rcu-network","issued":1002},None),
                                ({"reason":"rcu-cpu","issued":970},1060)):
            wdt.REQUEST.write_text(json.dumps(value))
            wdt.REQUEST.chmod(0o600)
            self.assertEqual(wdt.request(now,owner=os.getuid()),expected)
        self.assertIsNone(wdt.request(now,owner=os.getuid()+1))
        wdt.REQUEST.chmod(0o644)
        self.assertIsNone(wdt.request(now,owner=os.getuid()))
        wdt.REQUEST.chmod(0o600)
        wdt.PAUSE.touch()
        self.assertIsNone(wdt.request(now,owner=os.getuid()))

    def monitor(self, emergency):
        timeline = iter([0,5,10,90,100])
        def clock():
            now = next(timeline)
            if now == 100:
                wdt.STOP = True
            return now
        # No watchdog device or live system manager is opened by these tests.
        with patch.object(wdt.time,"monotonic",side_effect=clock),patch.object(wdt.time,"sleep"), \
             patch.object(wdt,"request",return_value=90 if emergency else None), \
             patch.object(wdt.fcntl,"ioctl") as ioctl,patch.object(wdt.os,"close") as close, \
             patch.object(wdt,"notify"):
            wdt.monitor(999,0)
            close.assert_called_once_with(999)
            return [c.args[1] for c in ioctl.call_args_list]

    def test_stop_without_emergency_disarms(self):
        wdt.FLAG.write_text("1 a")
        self.assertEqual(self.monitor(False), [0x80045705]*4+[0x80045704])
        self.assertFalse(wdt.FLAG.exists())

    def test_confirmed_emergency_keeps_bite_armed(self):
        wdt.FLAG.write_text("1 a")
        self.assertEqual(self.monitor(True), [0x80045705]*3)
        self.assertTrue(wdt.FLAG.exists())


if __name__ == "__main__":
    unittest.main()
