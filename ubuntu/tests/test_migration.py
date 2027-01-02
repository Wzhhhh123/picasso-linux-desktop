"""Linux-only, unprivileged fixtures. No device access, real homes or network."""
import contextlib
import hashlib
import importlib.util
import io
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

MODULE = Path(__file__).resolve().parents[1] / "migrate-home.py"
spec = importlib.util.spec_from_file_location("home_migration", MODULE)
mig = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mig)


@unittest.skipUnless(os.name == "posix" and hasattr(os, "fdatasync"), "Linux filesystem tests")
class Copy(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name).resolve()
        self.addCleanup(self.tmp.cleanup)
        self.old, self.new = root/"old", root/"new"
        for p in (self.old, self.new):
            p.mkdir(mode=0o700)
            (p/"Projects").mkdir()
        self.a = self.old/"Projects/data"
        self.b = self.new/"Projects/data"
        self.receipt = self.new/mig.MARKER
        self.part = self.new/mig.SCRATCH/(hashlib.sha256(b"Projects/data").hexdigest()+".part")
        self.data = bytes(range(256)) * 3300

    def go(self, *, apps=False, vpn=False, guard=lambda:None, **kwargs):
        job = mig.Migration(self.old, self.new, rate=0, guard=guard, uid=os.getuid(), **kwargs)
        with contextlib.redirect_stdout(io.StringIO()):
            job.run(apps, vpn)
        return job

    def test_user_files_permissions_and_recheck(self):
        self.a.write_bytes(self.data)
        self.a.chmod(0o751)
        (self.a.parent/"软链接").symlink_to("data")
        (self.a.parent/"dangling").symlink_to("missing")
        os.mkfifo(self.a.parent/"special")
        job = self.go()
        self.assertEqual(job.written, len(self.data))
        self.assertEqual(job.skipped, 1)
        self.assertEqual(self.b.read_bytes(), self.data)
        self.assertEqual(0o751, self.b.stat().st_mode & 0o777)
        self.assertEqual(self.a.stat().st_mtime_ns, self.b.stat().st_mtime_ns)
        self.assertEqual(os.readlink(self.b.parent/"软链接"), "data")
        self.assertEqual(os.readlink(self.b.parent/"dangling"), "missing")
        self.assertNotEqual(self.a.stat().st_ino, self.b.stat().st_ino)
        self.assertFalse((self.b.parent/"special").exists())
        self.assertEqual(self.go().written, 0)
        self.b.write_bytes(b"corrupted")
        with self.assertRaises(mig.Stop):
            self.go()
        self.assertEqual(self.a.read_bytes(), self.data)

    def test_legacy_marker_always_verifies(self):
        self.a.write_bytes(self.data)
        self.receipt.touch(mode=0o600)
        with self.assertRaises(mig.Stop):
            self.go()
        self.assertFalse(self.b.exists())
        self.b.write_bytes(self.data)
        self.assertEqual(self.go().existing, 1)

    def test_old_matching_file_and_short_prefix(self):
        self.a.write_bytes(self.data)
        self.b.write_bytes(self.data[:97])
        orig = self.b.stat().st_ino
        with self.assertRaises(mig.Stop):
            self.go()
        self.assertFalse(self.receipt.exists())
        self.go(legacy=True)
        legacy = self.part.with_suffix(".legacy")
        self.assertEqual(legacy.stat().st_ino, orig)
        self.assertEqual(legacy.read_bytes(), self.data[:97])
        self.assertEqual(self.b.read_bytes(), self.data)
        self.go(verify=True)

    def test_conflict_and_longer_files_not_overwritten(self):
        self.a.write_bytes(self.data)
        for content in (b"x", b"x"*len(self.data), self.data+b"y"):
            with self.subTest(length=len(content)):
                self.b.write_bytes(content)
                with self.assertRaises(mig.Stop):
                    self.go(legacy=True)
                self.assertEqual(self.b.read_bytes(), content)
                self.assertFalse(self.receipt.exists())

    def test_interrupt_resume_exact_offset(self):
        self.a.write_bytes(self.data)
        def fail(*args):
            raise OSError(5, "simulated interruption")
        with patch.object(mig.Migration, "pace", fail), self.assertRaises(OSError):
            self.go()
        self.assertFalse(self.b.exists())
        self.assertFalse(self.receipt.exists())
        self.assertEqual(self.part.read_bytes(), self.data[:mig.CHUNK])
        self.part.chmod(0o400)
        job = self.go()
        self.assertEqual(job.written, len(self.data)-mig.CHUNK)
        self.assertEqual(job.compared, mig.CHUNK)
        self.assertEqual(self.b.read_bytes(), self.data)
        self.assertFalse(self.part.exists())

    def test_torn_contents_or_stale_source(self):
        self.a.write_bytes(self.data)
        self.part.parent.mkdir(mode=0o700)
        self.part.write_bytes(b"x")
        with self.assertRaises(mig.Stop):
            self.go()
        self.assertFalse(self.b.exists())
        self.assertFalse(self.receipt.exists())
        self.assertEqual(self.part.read_bytes(), b"x")

    def test_stop_when_source_changes(self):
        self.a.write_bytes(self.data)
        def modify(*args):
            self.a.write_bytes(b"new")
        with patch.object(mig.Migration, "pace", modify), self.assertRaises(mig.Stop):
            self.go()
        self.assertFalse(self.receipt.exists())
        self.assertFalse(self.b.exists())
        self.assertEqual(self.a.read_bytes(), b"new")

    def test_no_overwrite_on_publication_race(self):
        self.a.write_bytes(b"one")
        def compete(*args):
            self.b.write_bytes(b"two")
        with patch.object(mig.Migration, "pace", compete), self.assertRaises(FileExistsError):
            self.go()
        self.assertFalse(self.receipt.exists())
        self.assertEqual(self.b.read_bytes(), b"two")

    def test_power_loss_around_link(self):
        self.a.write_bytes(self.data)
        self.part.parent.mkdir(mode=0o700)
        self.part.write_bytes(self.data)
        os.link(self.part, self.b)
        job = self.go()
        self.assertEqual(job.written, 0)
        self.assertFalse(self.part.exists())
        self.assertEqual(self.b.stat().st_nlink, 1)
        os.link(self.receipt, self.part.parent/"complete.tmp")
        self.assertEqual(self.go().existing, 1)

    def test_power_loss_around_backup(self):
        self.a.write_bytes(self.data)
        self.b.write_bytes(self.data[:31])
        self.part.parent.mkdir(mode=0o700)
        os.link(self.b, self.part.with_suffix(".legacy"))
        self.part.write_bytes(self.data[:35])
        self.assertEqual(self.go(legacy=True).written, len(self.data)-35)
        self.assertEqual(self.b.read_bytes(), self.data)

    def test_no_following_destination_links(self):
        self.a.write_bytes(b"new")
        other = self.old/"original"
        other.write_bytes(b"old")
        self.b.symlink_to(other)
        with self.assertRaises(mig.Stop):
            self.go(legacy=True)
        self.b.unlink()
        os.link(other, self.b)
        with self.assertRaises(mig.Stop):
            self.go(legacy=True)
        self.assertEqual(other.read_bytes(), b"old")
        self.assertFalse(self.receipt.exists())

    def test_no_following_parent_or_work_links(self):
        self.a.write_bytes(self.data)
        self.b.parent.rmdir()
        self.b.parent.symlink_to(self.old)
        with self.assertRaises(mig.Stop):
            self.go()
        self.assertFalse((self.old/"data").exists())
        self.assertFalse(self.receipt.exists())
        self.part.parent.rmdir()
        self.part.parent.symlink_to(self.old)
        with self.assertRaises(mig.Stop):
            self.go()

    def test_source_parent_link_refused(self):
        (self.old/".local").symlink_to(self.new)
        with self.assertRaises(mig.Stop):
            self.go(apps=True)
        self.assertFalse(self.receipt.exists())

    def test_apps_opt_in_and_exclusions(self):
        home = self.old/".local/share/picasso-codex/home/.config/Codex"
        (home/"Cache").mkdir(parents=True)
        (home/"Cache/blob").write_text("skip")
        (home/"profile").write_text("keep")
        vpn = self.old/".local/share/picasso-apps/ikuuu-0.19.0/iKuuuVPN"
        vpn.parent.mkdir(parents=True)
        vpn.write_text("placeholder")
        self.go(apps=True)
        self.assertEqual((self.new/".config/Codex/profile").read_text(), "keep")
        self.assertFalse((self.new/".config/Codex/Cache").exists())
        self.assertFalse((self.new/vpn.relative_to(self.old)).exists())
        with self.assertRaises(mig.Stop):
            self.go(apps=True, vpn=True)

    def test_kernel_stop_and_no_space(self):
        self.a.write_bytes(b"x")
        def bad():
            raise mig.Stop("kernel")
        with self.assertRaises(mig.Stop):
            self.go(guard=bad)
        with patch.object(mig.shutil,"disk_usage") as disk, self.assertRaises(mig.Stop):
            disk.return_value.free = 123
            self.go()
        self.assertFalse(self.b.exists())
        self.assertFalse(self.receipt.exists())

    def test_verify_only_does_not_create_files(self):
        self.a.write_bytes(b"file")
        with self.assertRaises(mig.Stop):
            self.go(verify=True)
        self.assertFalse(self.part.parent.exists())
        self.assertFalse(self.b.exists())
        self.assertFalse(self.receipt.exists())

    def audit(self):
        job = mig.Migration(self.old, self.new, rate=0, guard=lambda:None, uid=os.getuid(), inspect=True)
        emitted = io.StringIO()
        with contextlib.redirect_stdout(emitted):
            result = job.run(apps=True)
        for text in ("private-name", "private-value", str(self.old), str(self.new)):
            self.assertNotIn(text, emitted.getvalue())
        return result

    def test_inventory_writes_nothing_and_omits_names(self):
        base = self.old/"Documents/private-name"
        base.mkdir(parents=True)
        (base/"private-name").write_bytes(b"private-value")
        (base/"link").symlink_to("private-name")
        self.a.write_bytes(self.data)
        self.b.write_bytes(self.data)
        self.b.chmod(0o400)
        before = {f: mig.identity(f.lstat()) for f in self.new.rglob("*")}
        with patch.object(mig.os, "write", side_effect=AssertionError("unexpected write")):
            stats = self.audit()
        self.assertEqual(stats["existing"], 1)
        self.assertEqual(stats["missing_files"], 1)
        self.assertEqual(stats["missing_links"], 1)
        self.assertEqual(stats["missing_dirs"], 2)
        self.assertEqual(stats["bytes_left"], len(b"private-value"))
        self.assertFalse(stats["review_required"])
        self.assertEqual(before, {f: mig.identity(f.lstat()) for f in self.new.rglob("*")})

    def test_inventory_counts_conflicts_and_short_legacy_files(self):
        self.a.write_bytes(self.data)
        self.b.write_bytes(self.data[:100])
        self.part.parent.mkdir(mode=0o700)
        self.part.write_bytes(self.data[:200])
        (self.a.parent/"private-name").write_bytes(b"private-value")
        (self.b.parent/"private-name").write_bytes(b"other")
        (self.a.parent/"link").symlink_to("a")
        (self.b.parent/"link").symlink_to("b")
        result = self.audit()
        self.assertTrue(result["review_required"])
        self.assertEqual(result["legacy_prefixes"], 1)
        self.assertEqual(result["conflicts"], 2)
        self.assertEqual(result["resumable_parts"], 1)
        self.assertEqual(result["bytes_left"], len(self.data)-200)
        self.assertFalse(self.part.with_suffix(".legacy").exists())
        self.assertEqual(self.b.read_bytes(), self.data[:100])
        self.assertFalse(self.receipt.exists())

    def test_inventory_rejects_path_replacement_and_stale_completion(self):
        self.a.write_bytes(b"pending")
        self.receipt.touch()
        self.assertTrue(self.audit()["review_required"])
        self.b.symlink_to(self.a)
        with self.assertRaises(mig.Stop):
            self.audit()
        self.b.unlink()
        self.b.write_bytes(b"pending")
        self.assertFalse(self.audit()["review_required"])
        self.assertTrue(self.audit()["receipt"])
        with self.assertRaises(mig.Stop):
            self.go(inspect=True, legacy=True)

    def test_inventory_resumable_or_broken_part(self):
        self.a.write_bytes(self.data)
        self.part.parent.mkdir(mode=0o700)
        self.part.write_bytes(self.data[:128])
        result = self.audit()
        self.assertEqual(result["resumable_parts"], 1)
        self.assertEqual(result["bytes_left"], len(self.data)-128)
        self.assertFalse(result["review_required"])
        self.part.write_bytes(b"wrong")
        bad = self.audit()
        self.assertTrue(bad["review_required"])
        self.assertEqual(bad["conflicts"], 1)
        self.assertEqual(self.part.read_bytes(), b"wrong")

    def test_ibus_keeps_user_settings_not_another_sessions_bus(self):
        folder = self.old/".config/ibus"
        (folder/"bus").mkdir(parents=True)
        (folder/"bus/id").write_bytes(b"changing address")
        (folder/"prefs").write_bytes(b"retain")
        self.assertEqual(self.audit()["missing_files"], 1)
        self.go()
        (folder/"bus/id").write_bytes(b"next session")
        self.go(verify=True)
        self.assertFalse((self.new/".config/ibus/bus").exists())
        self.assertEqual((self.new/".config/ibus/prefs").read_bytes(), b"retain")
        self.assertEqual((folder/"bus/id").read_bytes(), b"next session")

    def test_codex_ephemeral_dispatch_does_not_mask_user_files(self):
        source = self.old/".local/share/picasso-codex/home/.codex"
        dispatch = source/"tmp/arg/action"
        dispatch.mkdir(parents=True)
        (dispatch/"lock").touch()
        (dispatch/"tool").symlink_to("/not/used")
        (source/"sessions").mkdir()
        (source/"sessions/item").write_text("keep")
        (self.old/"Projects/tmp").mkdir()
        (self.old/"Projects/tmp/real").write_text("retain")
        self.go(apps=True)
        self.assertFalse((self.new/".codex/tmp").exists())
        self.assertTrue((dispatch/"tool").is_symlink())
        self.assertEqual((self.new/"Projects/tmp/real").read_text(), "retain")
        self.go(apps=True, verify=True)
        (self.new/".codex/sessions/item").write_text("different")
        with self.assertRaises(mig.Stop):
            self.go(apps=True, verify=True)


if __name__ == "__main__":
    unittest.main()
