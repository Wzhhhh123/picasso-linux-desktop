"""Offline tests for the Ubuntu corresponding source tool."""
import contextlib
import hashlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ubuntu_source", ROOT / "tools/ubuntu-source.py")
src = importlib.util.module_from_spec(spec)
spec.loader.exec_module(src)


class Sources(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.index = self.base / src.INDEX
        self.data = b"local test package"
        self.sha = hashlib.sha256(self.data).hexdigest()
        self.record = ("2.3", "noble", len(self.data), self.sha, "pool/main/a/aa/aa_2.3.dsc")

    def test_index_integrity_before_network(self):
        self.index.write_bytes(b"incomplete\n")
        args = ["--all", "--index", str(self.index)]
        with patch.object(src, "fetch", side_effect=AssertionError), self.assertRaises(src.Stop):
            src.main(args)
        with patch.object(src, "INDEX_SHA256", src.digest(self.index)), self.assertRaises(src.Stop):
            src.read_index(self.index)

    def test_layout_and_control_file_counts(self):
        lines = [src.HEADER]
        for i in range(703):
            name = f"s{i:04d}"
            for j in range(4 if i < 79 else 3):
                suffix = "dsc" if j == 0 else f"part{j}.tar.xz"
                lines.append(f"{name}\t2.3\tnoble\tmain\t19\t{self.sha}\tpool/main/s/{name}/{name}_2.3.{suffix}")
        def check(rows):
            self.index.write_bytes(("\n".join(rows)+"\n").encode())
            with patch.object(src, "INDEX_SHA256", src.digest(self.index)):
                return src.read_index(self.index)
        self.assertEqual(len(check(lines)), 703)
        for bad in [lines[2], lines[1].replace("/s/", "/../"), lines[1].replace(".dsc", ".asc"),
                    lines[1].replace("noble", "other"), lines[1].replace("pool/", "/pool/")]:
            with self.subTest(row=bad), self.assertRaises(src.Stop):
                check([lines[0], bad, *lines[2:]])

    def test_verify_local_refuses_missing_and_changed_file(self):
        f = self.base / self.record[-1]
        f.parent.mkdir(parents=True)
        with patch.object(src, "fetch", side_effect=AssertionError), \
             patch.object(src, "read_index", return_value={"aa": [self.record]}):
            args = ["--index", str(self.index), "--out", str(self.base), "--verify-local", "aa"]
            with self.assertRaises(src.Stop):
                src.main(args)
            f.write_bytes(self.data)
            text = io.StringIO()
            with contextlib.redirect_stdout(text):
                src.main(args)
            self.assertIn("Checked 1 source packages, 1 files", text.getvalue())
            f.write_bytes(self.data[::-1])
            with self.assertRaises(src.Stop):
                src.main(args)
            with self.assertRaises(src.Stop):
                src.main([*args, "unknown"])

    def test_verify_local_requires_explicit_index(self):
        with contextlib.redirect_stderr(io.StringIO()), \
             patch.object(src, "fetch", side_effect=AssertionError), self.assertRaises(SystemExit):
            src.main(["--all", "--verify-local"])

    def test_historic_snapshot_preferred_and_urls_only(self):
        name = self.record[-1]
        self.assertTrue(src.urls(src.HISTORIC, name)[0].startswith(src.SNAPSHOT + src.HISTORIC))
        self.assertTrue(src.urls("noble", name)[-1].startswith(src.SNAPSHOT + src.CURRENT))
        text = io.StringIO()
        with patch.object(src, "fetch", side_effect=AssertionError), contextlib.redirect_stdout(text), \
             patch.object(src, "read_index", return_value={"aa": [self.record]}):
            src.main(["--index", str(self.index), "--urls", "aa"])
        self.assertEqual(text.getvalue().count("https://"), 3)
        self.assertIn(self.sha, text.getvalue())
        self.assertFalse((self.base / "pool").exists())

    def test_download_rechecks_data_and_never_changes_existing_file(self):
        target = self.base / self.record[-1]
        target.parent.mkdir(parents=True)
        def write_bad(path, *args, **kwargs):
            path.write_bytes(self.data[::-1])
        with patch.object(src, "fetch", side_effect=write_bad), self.assertRaises(src.Stop):
            src.acquire(self.base, self.record)
        with patch.object(src, "fetch", side_effect=src.Stop("cache")) as download, self.assertRaises(src.Stop):
            src.acquire(self.base, self.record)
        download.assert_called_once()
        self.assertEqual(target.read_bytes(), self.data[::-1])

    def test_zero_network_on_unsafe_paths(self):
        with patch.object(src, "fetch", side_effect=AssertionError):
            for name in ("../other", "pool/../other", str(self.base.parent / "other")):
                with self.assertRaises(src.Stop):
                    src.acquire(self.base, (*self.record[:-1], name))


if __name__ == "__main__":
    unittest.main()
