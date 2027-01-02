"""Exercise the offline stage delta on dummy Linux files. No device calls."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

BASE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("test_deploy", BASE / "deploy.py")
dep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dep)


def sha(data):
    return hashlib.sha256(data).hexdigest()


@unittest.skipUnless(os.name == "posix", "Linux file ownership and fsync")
class Update(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.stage = root / "stage"
        self.inbox = root / "inbox"
        self.inbox.mkdir(mode=0o700)
        self.bundle = self.inbox / "desktop-update.json"
        self.files = {name: (BASE / name).read_text(encoding="utf8")
                      for name in (*dep.UPDATE, "migrate-home.py")}
        self.hash = self.make(self.files)
        self.paths, self.orig = {}, {}
        targets = {}
        for i, (name, (dst, mode, _)) in enumerate(dep.UPDATE.items()):
            path = self.stage / dst
            path.parent.mkdir(parents=True, exist_ok=True)
            # Model real system directory permissions even under a group-
            # writable developer umask. Do not relax the production guard.
            for directory in path.parents:
                if directory == root:
                    break
                directory.chmod(0o755)
            old = ("old-%d\n" % i).encode()
            path.write_bytes(old)
            path.chmod(mode)
            targets[name] = (dst, mode, sha(old))
            self.paths[name], self.orig[name] = path, old
        ctx = patch.multiple(dep, STAGE=self.stage, INBOX=self.inbox, UPDATE=targets)
        ctx.start()
        self.addCleanup(ctx.stop)
        if os.geteuid() != 0:
            # Only translate fixture ownership. Real root ownership and chown
            # are covered separately in a disposable Linux mount namespace.
            for obj, key, value in (
                    (dep, "regular", lambda f: not f.is_symlink() and f.is_file() and f.stat().st_uid == os.getuid()),
                    (dep.os, "fchown", lambda *args: None),
                    (dep, "system_directory", lambda d: d.stat().st_uid == os.getuid() and not d.stat().st_mode & 0o022)):
                ctx = patch.object(obj, key, value)
                ctx.start()
                self.addCleanup(ctx.stop)

    def make(self, values):
        raw = json.dumps(values).encode()
        self.bundle.write_bytes(raw)
        self.bundle.chmod(0o600)
        return sha(raw)

    def test_no_implicit_writes(self):
        data = dep.read_update(self.hash)
        with self.assertRaises(SystemExit):
            dep.apply_update(data)
        for k, p in self.paths.items():
            self.assertEqual(p.read_bytes(), self.orig[k])

    def test_atomic_retry(self):
        data = dep.read_update(self.hash)
        calls = []
        real = dep.replace_private
        def stop(*args):
            if len(calls) == 2:
                raise OSError("interrupted")
            real(*args)
            calls.append(args[0])
        with patch.object(dep, "replace_private", side_effect=stop), self.assertRaises(OSError):
            dep.apply_update(data, write=True)
        for k, p in self.paths.items():
            self.assertEqual(p.read_bytes(), data[k] if p in calls else self.orig[k])
        with patch.object(dep, "replace_private", wraps=real) as write:
            dep.apply_update(data, write=True)
            self.assertEqual(write.call_count, len(self.paths)-2)
            dep.apply_update(data, write=True)
            self.assertEqual(write.call_count, len(self.paths)-2)
        for k, p in self.paths.items():
            self.assertEqual(p.read_bytes(), data[k])
            self.assertEqual(p.stat().st_mode & 0o7777, dep.UPDATE[k][1])

    def test_local_change_in_last_file_stops_everything(self):
        data = dep.read_update(self.hash)
        last = list(self.paths.values())[-1]
        last.write_bytes(b"preserve")
        with patch.object(dep, "replace_private") as write, self.assertRaises(SystemExit):
            dep.apply_update(data, write=True)
        write.assert_not_called()
        self.assertEqual(last.read_bytes(), b"preserve")

    def test_alias_and_writable_path_refused(self):
        data = dep.read_update(self.hash)
        dst = next(iter(self.paths.values()))
        dst.parent.chmod(0o777)
        with self.assertRaises(SystemExit):
            dep.apply_update(data, write=True)
        dst.parent.chmod(0o755)
        alias = self.inbox / "unrelated"
        os.link(dst, alias)
        with self.assertRaises(SystemExit):
            dep.apply_update(data, write=True)
        dst.unlink()
        dst.symlink_to(alias)
        with self.assertRaises(SystemExit):
            dep.apply_update(data, write=True)

    def test_wrong_hash_names_and_permissions(self):
        with self.assertRaises(SystemExit):
            dep.read_update("0"*64)
        self.bundle.chmod(0o644)
        with self.assertRaises(SystemExit):
            dep.read_update(self.hash)
        for values in ({}, {**self.files, "../unexpected": "x"}, {**self.files,"migrate-home.py": ""}):
            with self.assertRaises(SystemExit):
                dep.read_update(self.make(values))

    def test_receipt_cannot_skip_fresh_comparison(self):
        marker = self.stage / "home/picasso/.picasso-migrated"
        marker.parent.mkdir(parents=True)
        if os.getuid() not in (0,1000):
            self.skipTest("needs a disposable uid 1000 fixture")
        marker.touch()
        if os.getuid() == 0:
            os.chown(marker, 1000, 1000)
        with patch.object(dep.sp, "run") as run:
            for content in (b"", b"v2 apps=1 vpn=1\n"):
                marker.write_bytes(content)
                dep.verify_home(b"placeholder", "all")
                args, kw = run.call_args
                self.assertEqual(args[0][-3:], ["--verify-only", "--apps", "--local-vpn"])
                self.assertEqual(kw["user"], 1000)
                self.assertEqual(kw["extra_groups"], ())
                self.assertTrue(kw["check"])
                self.assertEqual(kw["input"], b"placeholder")
            marker.write_bytes(b"v2 apps=1 vpn=0\n")
            with self.assertRaises(SystemExit):
                dep.verify_home(b"placeholder", "all")
            self.assertEqual(run.call_count, 2)
            run.side_effect = dep.sp.CalledProcessError(1, "verify")
            with self.assertRaises(dep.sp.CalledProcessError):
                dep.verify_home(b"placeholder", "apps")


if __name__ == "__main__":
    unittest.main()
