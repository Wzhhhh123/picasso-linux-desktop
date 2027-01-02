"""Reproducible package, archive, firmware and partition checks with synthetic data."""
import ast
import hashlib
import io
from pathlib import Path
import re
import runpy
import subprocess
import struct
import sys
import tarfile
import tempfile
import unittest
from unittest.mock import patch

BASE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(BASE/"src"))
from picasso import apps,artifacts as a,boot,packages as pkg

class AlternativeKernel(unittest.TestCase):
    def test_restrict_release_to_paired_ubuntu(self):
        standard = boot.script("storage.sh")
        self.assertEqual(boot.storage_check("alpine", boot.BOOT223_RELEASE, None), standard)
        self.assertEqual(boot.storage_check("ubuntu", boot.BOOT223_RELEASE, "bound"), standard)
        updated = boot.storage_check("ubuntu", boot.R3_RELEASE, "bound")
        self.assertEqual(updated.replace(boot.R3_RELEASE.encode(), boot.BOOT223_RELEASE.encode()), standard)
        self.assertEqual(updated.count(boot.R3_RELEASE.encode()), 1)
        for osname, release, volume in [("ubuntu", "other", "bound"), ("ubuntu", boot.R3_RELEASE, None),
                                        ("alpine", boot.R3_RELEASE, "bound")]:
            with self.assertRaises(a.Stop):
                boot.storage_check(osname, release, volume)

    def test_unverified_kernel_cannot_be_packed(self):
        with patch.object(boot, "pinned", side_effect=AssertionError("No network")):
            with self.assertRaises(a.Stop):
                boot.build(Path("unused"), "", "", system="ubuntu", r3_image=b"bad")
            with self.assertRaises(a.Stop):
                boot.build(Path("unused"), "", "", fw=b"fw", binding="x", system="ubuntu", r3_image=b"bad")

    def test_object_lengths_determine_initrd_position(self):
        sizes = {"loader.efi":75776, "Image":64420352, "initrd":15, "dtb":3, "kernel.ver":17}
        data = {name: range(size) for name, size in sizes.items()}
        self.assertEqual(boot.initrd_offset(data), 64496208)
        data["Image"] = range(47999489)
        self.assertEqual(boot.initrd_offset(data), 47999504+75856)
        with self.assertRaises(a.Stop):
            boot.initrd_offset(dict(reversed(list(data.items()))))

class Response(io.BytesIO):
    def __init__(self,data,status=206,headers=None):
        super().__init__(data)
        self.status=status
        self.headers=headers or {}
        self.url="https://example.invalid/sample"

class Transfers(unittest.TestCase):
    def test_range_reassembly_and_redirect(self):
        data=bytes(range(41))
        class Local:
            @property
            def opener(self):return self
            def open(self,request,timeout):
                first,last=map(int,request.get_header("Range").removeprefix("bytes=").split("-"))
                return Response(data[first:last+1],headers={"Content-Range":f"bytes {first}-{last}/41"})
        with tempfile.TemporaryDirectory() as d,patch.object(a,"_downloader",Local()):
            p=Path(d)/"temp"
            self.assertTrue(a.ranged(p,"https://example.invalid/release",len(data),chunk=7))
            self.assertEqual(p.read_bytes(),data)
            with self.assertRaises(a.Stop):a.ranged(p,"http://example.invalid/release",len(data))
            with self.assertRaises(a.Stop):
                a.SecureRedirect().redirect_request(None,None,302,"",{},"http://example.invalid/")

    def test_resume_only_missing_or_damaged_blocks(self):
        data=bytes(range(41))
        calls=[]
        class Local:
            @property
            def opener(self):return self
            def open(self,request,timeout):
                first,last=map(int,request.get_header("Range").removeprefix("bytes=").split("-"))
                calls.append(first)
                return Response(data[first:last+1],headers={"Content-Range":f"bytes {first}-{last}/41"})
        with tempfile.TemporaryDirectory() as d,patch.object(a,"_downloader",Local()):
            p=Path(d).resolve()/"file"
            check=a.sha(data)
            parts=a.RangeCache(p,check,len(data),chunk=7)
            for x in (0,7,21,28,35):
                parts.put(x,data[x:x+7])
            parts.path(7).write_bytes(bytes(39))
            parts.path(28).write_bytes(b"truncated")
            with self.assertRaises(a.Stop):parts.path(-7)
            with self.assertRaises(a.Stop):parts.put(14,b"short")
            again=a.RangeCache(p,check,len(data),chunk=7)
            self.assertTrue(a.ranged(p,"https://example.invalid/data",len(data),chunk=7,cache=again))
            self.assertEqual(p.read_bytes(),data)
            self.assertEqual(sorted(calls),[7,14,28])
            calls.clear()
            p.unlink()
            self.assertTrue(a.ranged(p,"https://example.invalid/data",len(data),chunk=7,cache=again))
            self.assertEqual(calls,[])
            self.assertEqual(p.read_bytes(),data)
            again.discard()
            self.assertFalse(again.dir.exists())

    def test_resume_retries_without_throwing_away_good_data(self):
        content=b"x"*a.CHUNK+b"end"
        expected=a.sha(content)
        calls=[]
        class Local:
            @property
            def opener(self):return self
            def open(self,request,timeout):
                start,last=map(int,request.get_header("Range").removeprefix("bytes=").split("-"))
                calls.append(start)
                if len(calls)==2:raise a.Stop("connection dropped")
                return Response(content[start:last+1],headers={"Content-Range":f"bytes {start}-{last}/{len(content)}"})
        with tempfile.TemporaryDirectory() as d,patch.object(a,"_downloader",Local()),\
             patch.dict(a.LARGE_INPUTS,{expected:len(content)}),patch.object(a.time,"sleep"):
            p=Path(d).resolve()/"asset"
            self.assertEqual(a.fetch(p,"https://example.invalid/data",expected),p)
            self.assertEqual(calls,[0,a.CHUNK,a.CHUNK])
            self.assertEqual(p.read_bytes(),content)
            self.assertEqual(list(p.parent.iterdir()),[p])

    def test_locally_consistent_blocks_do_not_replace_whole_file_check(self):
        data=b"verified"
        check=a.sha(data)
        with tempfile.TemporaryDirectory() as d,patch.dict(a.LARGE_INPUTS,{check:len(data)}),\
             patch.object(a,"_downloader") as net,patch.object(a.shutil,"which",return_value=None):
            p=Path(d).resolve()/"asset"
            parts=a.RangeCache(p,check,len(data))
            parts.put(0,b"invalid!")
            net.opener.open.return_value=Response(b"invalid!",status=200)
            with self.assertRaises(a.Stop):a.fetch(p,"https://example.invalid/data",check)
            self.assertFalse(p.exists())
            self.assertFalse(parts.path(0).exists())

    def test_bad_ranges_never_accepted(self):
        with tempfile.TemporaryDirectory() as d,patch.object(a,"_downloader") as net:
            p=Path(d)/"temp"
            for data,status,headers in ((b"abc",200,{}),(b"abc",206,{}),
                                         (b"ab",206,{"Content-Range":"bytes 0-2/3"}),
                                         (b"abcd",206,{"Content-Range":"bytes 0-2/3"}),
                                         (b"abc",206,{"Content-Range":"bytes 0-2/4"}),
                                         (b"abc",206,{"Content-Range":"bytes 0-2/3","Content-Encoding":"gzip"})):
                net.opener.open.return_value=Response(data,status,headers)
                self.assertFalse(a.ranged(p,"https://example.invalid/file",3,chunk=3))

    def test_regular_download_bounds(self):
        with tempfile.TemporaryDirectory() as d,patch.object(a,"_downloader") as net:
            p=Path(d)/"temp"
            for data,status,headers,expected in ((b"abc",200,{},True),(b"abcd",200,{},False),
                                                (b"abc",206,{},False),(b"a",200,{"Content-Length":"2"},False),
                                                (b"abc",200,{"Content-Length":"3"},True)):
                net.opener.open.return_value=Response(data,status,headers)
                self.assertEqual(a.retrieve(p,"https://example.invalid/file",3),expected)

    def test_pinned_release_must_match_hash(self):
        digest=a.sha(b"abc")
        with tempfile.TemporaryDirectory() as d,patch.dict(a.LARGE_INPUTS,{digest:3}),patch.object(a,"_downloader") as net,\
             patch.object(a.shutil,"which",return_value=None):
            p=Path(d)/"file"
            net.opener.open.return_value=Response(b"xyz",headers={"Content-Range":"bytes 0-2/3"})
            with self.assertRaises(a.Stop):a.fetch(p,"https://example.invalid/file",digest)
            self.assertFalse(p.exists())
            self.assertFalse(list(Path(d).glob("*.part")))
            net.opener.open.return_value=Response(b"abc",headers={"Content-Range":"bytes 0-2/3"})
            self.assertEqual(a.fetch(p,"https://example.invalid/file",digest).read_bytes(),b"abc")

class Inputs(unittest.TestCase):
    def test_hashes_and_urls(self):
        for group in (a.INPUTS,apps.INPUTS):
            for name,(sha,url) in group.items():
                self.assertRegex(sha,"^[a-f0-9]{64}$")
                self.assertTrue(url.startswith("https://"))
        for sha,url in apps.INPUTS.values():
            self.assertIn(sha,boot.script("apps.sh").decode())

    def test_official_app_fallback_keeps_the_digest(self):
        checksum,url=apps.INPUTS["codex.deb"]
        self.assertIn("chatgpt_26.1218.102019_arm64.deb",url)
        with tempfile.TemporaryDirectory() as d,patch.object(apps,"CACHE",Path(d)),patch.object(apps,"fetch") as fetch:
            target=Path(d)/"apps/codex.deb"
            fetch.side_effect=[a.Stop("first unavailable"),target]
            self.assertEqual(apps.resolve("codex.deb",None),target)
            self.assertEqual(fetch.call_args_list[0].args,(target,url,checksum))
            self.assertEqual(fetch.call_args_list[1].args,(target,apps.ALTERNATE["codex.deb"],checksum))
            target.parent.mkdir()
            target.write_bytes(b"different")
            fetch.reset_mock()
            fetch.side_effect=a.Stop("existing file mismatch")
            with self.assertRaises(a.Stop):apps.resolve("codex.deb",None)
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(target.read_bytes(),b"different")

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

    def test_only_named_overlay_files_are_shipped(self):
        expected={f"{folder}/{name}" for folder,names in pkg.OVERLAY.items() for name in names.split()}
        self.assertEqual(set(pkg.overlay_files(*pkg.OVERLAY)),expected)
        with tempfile.TemporaryDirectory() as d,patch.object(pkg,"BASE",Path(d).resolve()):
            sample=Path(d)/"overlay/apps"
            sample.mkdir(parents=True)
            for name in pkg.OVERLAY["apps"].split():
                (sample/name).write_bytes(b"demo")
            for name in (".env","notes.md","launcher.py.bak","Thumbs.db"):
                (sample/name).write_bytes(b"personal")
            self.assertEqual(set(pkg.overlay_files("apps")),{n for n in expected if n.startswith("apps/")})
            (sample/"launcher.py").unlink()
            with self.assertRaises(a.Stop):pkg.overlay_files("apps")
            with self.assertRaises(a.Stop):pkg.overlay_files("../apps")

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
            # Alpine RAM uses /bin/sh. Bash is present in the Ubuntu chroot
            # and on the installed Ubuntu system running the optional app job.
            chroot_only = p.name in ("noble-identity.sh", "noble-transfer.sh")
            installed = p.name in ("noble-apps.sh", "noble-camera.sh")
            self.assertTrue(data.startswith(b"#!/bin/bash\n" if chroot_only or installed else b"#!/bin/sh\n"),p.name)
            if p.name == "noble-camera.sh":
                host = (BASE/"src/picasso/noble.py").read_text(encoding="utf8")
                self.assertIn('boot.script("noble-camera.sh")', host)
                self.assertIn("exec /bin/bash -s", host)
            if p.name == "noble-apps.sh":
                host = (BASE/"src/picasso/apps.py").read_text(encoding="utf8")
                self.assertIn('BASE/"installer/noble-apps.sh"',host)
                self.assertIn('/bin/bash {path}/apps.sh',host)
                self.assertIn('PrivateNetwork=yes',host)
            if chroot_only:
                caller = "noble-stage.sh" if p.name == "noble-identity.sh" else "install.sh"
                self.assertIn(b'chroot "$R" /bin/bash /setup/'+p.name.encode(), boot.script(caller))
            self.assertNotIn(b"\r",data)
        for path in [BASE/"src/picasso",BASE/"overlay",BASE/"tests",BASE/"ubuntu"]:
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

    @unittest.skipUnless(sys.platform.startswith("linux"), "Local POSIX shell fixture")
    def test_energy_guard_with_fake_sensor_files(self):
        with tempfile.TemporaryDirectory() as d:
            data=boot.script("storage.sh").decode().replace("/sys/","./sys/")
            code="set -eu\n"+data+"\ncheck_energy\n"
            root=Path(d)/"sys/class"
            bat=root/"power_supply/pm7250b-battery"
            therm=root/"thermal/thermal_zone0"
            bat.mkdir(parents=True)
            therm.mkdir(parents=True)
            def passes(capacity="51",voltage="3900000",temp="35500",health="Good",kind="aoss0-thermal"):
                for p,v in ((bat/"capacity",capacity),(bat/"voltage_now",voltage),(therm/"temp",temp),
                            (bat/"health",health),(therm/"type",kind)):
                    if v is None:
                        p.unlink(missing_ok=True)
                    else:
                        p.write_text(v+"\n")
                result=subprocess.run(["/bin/sh","-s"],input=code,text=True,cwd=d,capture_output=True,timeout=4)
                return result.returncode==0
            self.assertTrue(passes())
            self.assertTrue(passes(capacity="50",voltage="3600001",temp="54999"))
            self.assertTrue(passes(capacity="100",voltage="4450000"))
            for case in (dict(capacity="49"),dict(capacity="101"),dict(voltage="3600000"),
                         dict(voltage="4450001"),dict(voltage="bad"),dict(voltage=None),
                         dict(health="Unknown"),dict(temp="55000"),dict(temp="0"),dict(kind="other")):
                with self.subTest(case=case):
                    self.assertFalse(passes(**case))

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
