"""Reproducible package, archive, firmware and partition checks with synthetic data."""
import ast
import hashlib
import io
from pathlib import Path
import re
import runpy
import struct
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/"src"))
from picasso import apps,artifacts as a,boot,packages as pkg

class Inputs(unittest.TestCase):
    def test_hashes_and_urls(self):
        for group in (a.INPUTS,apps.INPUTS):
            for name,(sha,url) in group.items():
                self.assertRegex(sha,"^[a-f0-9]{64}$")
                self.assertTrue(url.startswith("https://"))
        for sha,url in apps.INPUTS.values():
            self.assertIn(sha,boot.script("apps.sh").decode())

    def test_cached_input_mismatch_is_fatal(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"cached"
            p.write_bytes(b"sample")
            with patch.object(a.subprocess,"run",side_effect=AssertionError):
                self.assertEqual(a.fetch(p,"https://example.invalid/data",a.sha(b"sample")),p)
                with self.assertRaises(a.Stop):a.fetch(p,"http://example.invalid/data")
                with self.assertRaises(a.Stop):a.fetch(p,"https://example.invalid/data",a.sha(b"other"))
                with self.assertRaises(a.Stop):apps.resolve("codex.deb",p)

    def test_package_plan(self):
        with tempfile.TemporaryDirectory() as root:
            idx={}
            for repo,name in zip(pkg.REPOS,("a-pkg","b+pkg")):
                raw=f"P:{name}\nV:1.0-r1\nS:123\nI:456\n\n".encode()
                p=Path(root)/repo
                with tarfile.open(p,"w:gz") as t:
                    info=tarfile.TarInfo("APKINDEX")
                    info.size=len(raw)
                    t.addfile(info,io.BytesIO(raw))
                idx[pkg.location(repo,pkg.INDEX)]=p
            plan="( 1/2) Installing a-pkg (1.0-r1)\n(2/2) Upgrading b+pkg (1.0-r0 -> 1.0-r1)\nOK: 2 packages"
            selection=pkg.selection(plan,idx)
            self.assertEqual(selection,{"main/aarch64/a-pkg-1.0-r1.apk":123,
                                        "community/aarch64/b+pkg-1.0-r1.apk":123})
            for bad in ("",plan.split("OK:")[0],plan.replace("2/2","2/3"),
                        plan.replace("b+pkg","missing"),plan.replace("a-pkg","b+pkg"),
                        plan.replace("1/2","2/2"),plan.replace("Installing","Removing")):
                with self.assertRaises(a.Stop):pkg.selection(bad,idx)

    def test_paths_and_tar(self):
        for path in ("../evil","folder/name","!event","x;",".."):
            with self.assertRaises(a.Stop):pkg.location("main",path)
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"archive"
            for path in ("../a","/a","test/../../b","folder"+chr(92)+"file"):
                with self.assertRaises(a.Stop):pkg.archive(p,{path:b"data"})
            pkg.archive(p,{"abc/def":b"demo"})
            with tarfile.open(p) as t:
                self.assertEqual(t.extractfile("abc/def").read(),b"demo")
                self.assertEqual(t.getmember("abc/def").mode,0o644)

    def test_scripts_have_expected_line_endings(self):
        for p in list((BASE/"installer").glob("*.sh"))+[BASE/"installer/init"]:
            data=p.read_bytes()
            self.assertTrue(data.startswith(b"#!/bin/sh\n"),p.name)
            self.assertNotIn(b"\r",data)
        for path in [BASE/"src/picasso",BASE/"overlay",BASE/"tests"]:
            for p in path.rglob("*"):
                if p.is_file() and "__pycache__" not in p.parts:
                    if p.suffix==".py" or p.read_bytes().startswith(b"#!/usr/bin/python"):
                        ast.parse(p.read_text(encoding="utf8"),filename=str(p))

    def test_no_public_passwords_or_insecure_shortcuts(self):
        ssh=(BASE/"overlay/openssh/00-picasso.conf").read_text(encoding="utf8")
        self.assertIn("PasswordAuthentication no",ssh)
        self.assertIn("PermitRootLogin prohibit-password",ssh)
        self.assertNotIn("PasswordAuthentication yes",(BASE/"overlay/openssh/openssh.py").read_text())
        for f in ("apps/launcher.py","codex/launcher.py"):
            s=(BASE/"overlay"/f).read_text(encoding="utf8")
            self.assertIn("--cap-drop",s)
            self.assertNotIn("--no-sandbox",s)
        for p in (BASE/"installer").glob("*.sh"):
            self.assertNotIn("--allow-untrusted",p.read_text(encoding="utf8"))
        self.assertNotIn("NOPASSWD",(BASE/"overlay/config/picasso.sudoers").read_text())

    def test_storage_separation(self):
        for name in ("init","probe.sh","stage.sh","mount-system.sh","verify.sh"):
            s=boot.script(name).decode()
            self.assertNotIn("mkfs",re.sub(r"(?m)^#.*","",s))
            self.assertNotIn("dd of=",s)
        s=boot.script("install.sh").decode()
        self.assertEqual(s.count("mkfs.ext4 -F"),1)
        self.assertIn(' -U "$uuid" /dev/sda34',s)
        self.assertLess(s.index("check_energy"),s.index("mkfs.ext4 -F"))
        self.assertLess(s.index("touch /run/install-started"),s.index("allow_data"))
        self.assertLess(s.index("umount \"$D\"\numount"),s.index(">/run/install-complete"))

    def test_boot_rejects_malformed_files(self):
        with self.assertRaises(a.Stop):boot.unpack(bytes(boot.HEADER))
        with self.assertRaises(a.Stop):boot.find_touch(boot.FW_SIG+bytes(boot.FW_LEN))
        with self.assertRaises(a.Stop):boot.parse_cpio(b"invalid")
        for n in range(256):
            p=boot.pad(bytes(n),16)
            self.assertTrue(n<=len(p)<n+16)
            self.assertEqual(len(p)%16,0)

def checksum(data,offset):
    data[offset:offset+32]=hashlib.sha256(data).digest()
    return bytes(data)

def fake_super(*,overlap=False,kind=0):
    geometry=checksum(bytearray(struct.pack("<II32sIII",0x616c4467,52,bytes(32),4096,2,4096)),8)
    partitions=b"".join(struct.pack("<36sIIII",label,1,i,1,0) for i,label in enumerate((b"vendor",b"odm")))
    extents=b"".join(struct.pack("<QIQI",16,kind,start,0) for start in (128,128 if overlap else 256))
    group=bytes(48)
    dev=struct.pack("<QIIQ36sI",64,4096,0,9126805504,b"super",0)
    tables=partitions+extents+group+dev
    head=bytearray(struct.pack("<IHHI32sI32s",0x414c5030,10,0,128,bytes(32),len(tables),hashlib.sha256(tables).digest()))
    for args in ((0,2,52),(104,2,24),(152,1,48),(200,1,64)):
        head.extend(struct.pack("<III",*args))
    slot=(checksum(head,12)+tables).ljust(4096,bytes(1))
    return bytes(4096)+geometry.ljust(4096,bytes(1))*2+(slot+bytes(4096))*2

class Metadata(unittest.TestCase):
    def setUp(self):
        self.parse=runpy.run_path(str(BASE/"overlay/sbin/picasso-lp"))["parse"]

    def test_vendor_odm_ranges(self):
        self.assertEqual(self.parse(fake_super()),(128,16,256,16))

    def test_damaged_metadata(self):
        for b in (fake_super()[:-1],fake_super(overlap=True),fake_super(kind=1)):
            with self.assertRaises(ValueError):self.parse(b)
        for pos in (4100,8194,12288,12430,20480):
            b=bytearray(fake_super())
            b[pos]^=1
            with self.assertRaises(ValueError):self.parse(bytes(b))

if __name__=="__main__":
    unittest.main()
