"""Offline tests only. No phone, network, administrator access or disk images."""
import base64
import contextlib
import io
import json
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch, Mock
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from picasso import artifacts as files, boot, cli, transport as tr, workflow as flow

def new_key():
    tag=b"\0\0\0\x0bssh-ed25519\0\0\0\x20"
    return "ssh-ed25519 "+base64.b64encode(tag+secrets.token_bytes(32)).decode()

def report():
    return dict(installer=secrets.token_hex(16),layout="picasso-128-ufs",
                part=str(uuid.uuid4()),boot_id=str(uuid.uuid4()),boot_part=str(uuid.uuid4()),
                memory="7030000",battery="71",temp="37655",boot_hash=secrets.token_hex(32))

def state():
    r=report()
    r.update(unit=secrets.token_hex(32),desktop_sha=secrets.token_hex(32),trial_sha=secrets.token_hex(32),
             filesystem=str(uuid.uuid4()),ufs_key=new_key())
    return r

class Safety(unittest.TestCase):
    def test_default_is_offline(self):
        with patch.object(cli,"load",side_effect=AssertionError),patch.object(subprocess,"run",side_effect=AssertionError):
            with contextlib.redirect_stdout(io.StringIO()) as text:
                self.assertEqual(cli.main([]),0)
            self.assertIn("ERASE userdata",text.getvalue())

    def test_report(self):
        good=report()
        self.assertEqual(flow.valid_report(good),good)
        for k,v in (("layout","other"),("battery","150"),("temp","-40000"),
                    ("part",good["boot_part"]),("boot_hash","00"),("boot_id",str(uuid.UUID(int=0)))):
            with self.subTest(field=k),self.assertRaises(files.Stop):
                flow.valid_report(dict(good,**{k:v}))
        for invalid in ("part=a\npart=b","=x","a b=1","a=1\nbad","d-1=2"):
            with self.assertRaises(files.Stop):flow.parse_values(invalid)

    def test_report_bound_to_device(self):
        st=state()
        r=Mock()
        for name in ("installer","boot_hash","part","boot_part","boot_id","battery","temp","memory"):
            val={"installer":secrets.token_hex(16),"boot_hash":secrets.token_hex(32),
                 "battery":"49","temp":"55000","memory":"6540000"}.get(name,str(uuid.uuid4()))
            info={k:st[k] for k in report()}
            info[name]=val
            r.text.return_value="\n".join(f"{k}={v}" for k,v in info.items())
            with self.subTest(field=name),patch.object(flow,"check_file"),self.assertRaises(files.Stop):
                flow.report(r,st,same_boot=True)

    def test_state_cannot_be_used_as_a_shell_command(self):
        with tempfile.TemporaryDirectory() as d:
            local=Path(d)
            (local/"key").touch()
            st=state()
            with patch.object(tr,"KEY",local/"key"),patch.object(tr,"STATE",local/"state"):
                tr.save(st)
                self.assertEqual(tr.load(),st)
                for k in ("installer","boot_id","part","filesystem","boot_hash","desktop_sha","write_attempt"):
                    tr.save(dict(st,**{k:"user-supplied text"}))
                    with self.assertRaises(files.Stop):tr.load()

    def test_password_rules(self):
        for case in (["x"],["short:secret"],["has\nlinebreaks"],["a"*129],["a"*12,"b"*12]):
            with patch.object(flow.getpass,"getpass",side_effect=case),self.assertRaises(files.Stop):
                flow.password("test")
        value=secrets.token_hex(24)
        with patch.object(flow.getpass,"getpass",return_value=value):
            self.assertEqual(flow.password("test"),value)

    def test_noninteractive_install_denied(self):
        with patch.object(flow.sys,"stdin") as si,patch("builtins.input",side_effect=AssertionError):
            si.isatty.return_value=False
            with self.assertRaises(files.Stop):flow.confirm("challenge")

    def test_bad_confirmation(self):
        with patch.object(flow.sys,"stdin") as si,patch.object(flow.sys,"stdout") as so,patch("builtins.input",return_value="wrong"):
            si.isatty.return_value=so.isatty.return_value=True
            with self.assertRaises(files.Stop):flow.confirm("right")

    def test_install_cannot_skip_or_repeat(self):
        st=state()
        for extra in ({},{"staged":str(uuid.uuid4())},{"staged":st["boot_id"],"write_attempt":True},
                      {"staged":st["boot_id"],"installed":True}):
            with patch.object(flow,"Remote",side_effect=AssertionError),self.assertRaises(files.Stop):
                flow.install(dict(st,**extra))

    def test_job_status_does_not_resubmit(self):
        st=state()
        st["write_attempt"]=True
        with patch.object(flow,"save") as save,patch.object(flow,"report",return_value=st):
            r=Mock()
            r.text.return_value="working"
            self.assertFalse(flow.job_status(st,r))
            r.text.return_value="failed"
            with self.assertRaises(files.Stop):flow.job_status(st,r)
            r.text.side_effect=["complete",str(uuid.uuid4())]
            with self.assertRaises(files.Stop):flow.job_status(st,r)
            save.assert_not_called()
            r.text.side_effect=["complete",st["filesystem"]]
            self.assertTrue(flow.job_status(st,r))
            save.assert_called_once()
            self.assertTrue(st["installed"])
            for call in r.text.call_args_list:
                self.assertNotIn("install.sh",call.args[0])
                self.assertNotIn("job.sh",call.args[0])
                self.assertNotIn("mkfs",call.args[0])

    def test_flash_requires_full_chain(self):
        st=state()
        st.update(installed=True,verified=st["desktop_sha"],tested=st["desktop_sha"],
                  test_boot_id=str(uuid.uuid4()),battery=70)
        for k,v in (("installed",False),("verified","bad"),("tested","bad"),("battery",49),
                    ("test_boot_id",None),("flash_attempt",True),("flashed",True)):
            with self.subTest(key=k),patch.object(flow,"run",side_effect=AssertionError),self.assertRaises(files.Stop):
                flow.flash(dict(st,**{k:v}))

    def test_flash_interruption_blocks_repeat(self):
        st=state()
        st.update(installed=True,verified=st["desktop_sha"],tested=st["desktop_sha"],
                  test_boot_id=str(uuid.uuid4()),battery=70)
        with patch.object(flow,"run",side_effect=files.Stop("test interruption")) as run,\
             patch.object(flow,"fastboot_identity",return_value=(["fake","-s","test"],"tag")),\
             patch.object(flow,"confirm"),patch.object(flow,"check_file"),patch.object(flow,"save") as save:
            with self.assertRaises(files.Stop):flow.flash(st)
            self.assertTrue(st["flash_attempt"])
            self.assertNotIn("flashed",st)
            save.assert_called_once()
            with self.assertRaises(files.Stop):flow.flash(st)
            run.assert_called_once_with(["fake","-s","test","flash","boot",flow.UFS],timeout=180)

    def test_failed_reverification_invalidates_old_result(self):
        st=state()
        st.update(installed=True,verified=st["desktop_sha"],tested=st["desktop_sha"],
                  test_boot_id=str(uuid.uuid4()),battery=70)
        with patch.object(flow,"Remote",side_effect=files.Stop("USB dropped")),patch.object(flow,"save") as save:
            with self.assertRaises(files.Stop):flow.verify(st)
            self.assertNotIn("verified",st)
            save.assert_called_once()
            with self.assertRaises(files.Stop):flow.flash(st)

    def test_verify_requires_new_boot_and_digest(self):
        st=state()
        st.update(installed=True,verified=st["desktop_sha"],tested=st["desktop_sha"],
                  test_boot_id=str(uuid.uuid4()),flash_attempt=True)
        with patch.object(flow,"Remote") as remote,patch.object(flow,"save") as save,\
             patch.object(flow,"check_file"),patch.object(flow,"UFS") as path:
            path.stat.return_value.st_size=2048
            def info(uid):
                return f"status=ufs-gnome-fd620\nboot_id={uid}\nbattery=75\nuptime=110"
            for lines in ([info(st["test_boot_id"])],[info(st["boot_id"])],
                          [info(uuid.uuid4()),"bad"]):
                remote.return_value.text.side_effect=lines
                with self.assertRaises(files.Stop):flow.verify(st)
                save.assert_not_called()
            remote.return_value.text.side_effect=[info(uuid.uuid4()),st["desktop_sha"]]
            flow.verify(st)
            self.assertEqual(st["readback"],st["desktop_sha"])
            save.assert_called_once()

class Health(unittest.TestCase):
    def sample(self,tag=None,**extra):
        values={k:0 for k in flow.COUNTERS}
        values.update(boot_id=tag or str(uuid.uuid4()),gnome=1,soc_mc=40000,battery=62)
        values.update(extra)
        return "\n".join(f"{k}={v}" for k,v in values.items())

    def test_numbers_only(self):
        tag=str(uuid.uuid4())
        boot_id,values=flow.health_sample(self.sample(tag,deauth=7))
        self.assertEqual(boot_id,tag)
        self.assertEqual(values["deauth"],7)
        self.assertNotIn("boot_id",values)
        for raw in (self.sample(tag,device="example"),self.sample(tag,gnome=2),self.sample(tag,mem_mib=-1),
                    self.sample(tag,battery=110),self.sample(tag,stuck="hello"),self.sample("bad")):
            with self.assertRaises(files.Stop):flow.health_sample(raw)

    def test_observation_is_read_only_and_stops_on_errors(self):
        st=state()
        st.update(installed=True,tested=st["desktop_sha"])
        tag=str(uuid.uuid4())
        ok=self.sample(tag,bt_inputs=2,deauth=10)
        with patch.object(flow,"Remote") as constructor,patch.object(flow.time,"sleep") as sleep,\
                patch.object(flow,"save",side_effect=AssertionError):
            for n in (0,721):
                with self.assertRaises(files.Stop):flow.health(st,n)
            constructor.assert_not_called()
            remote=constructor.return_value
            remote.text.side_effect=[ok,ok]
            with contextlib.redirect_stdout(io.StringIO()) as output:flow.health(st,2)
            self.assertNotIn(tag,output.getvalue())
            sleep.assert_called_once_with(10)
            for item in (self.sample(),self.sample(tag,gnome=0),self.sample(tag,gpu=1),
                         self.sample(tag,ext=1),self.sample(tag,stuck=1),self.sample(tag,rcu=1)):
                remote.text.side_effect=[ok,item]
                with self.assertRaises(files.Stop):flow.health(st,3)
            for call in remote.text.call_args_list:
                self.assertEqual(call.args,("sh -s",))
                self.assertEqual(call.kwargs["data"],boot.script("health.sh"))

class Pairing(unittest.TestCase):
    def test_fastboot(self):
        defaults={"product":"picasso","unlocked":"yes","is-userspace":"no","partition-size:boot":"0x08000000"}
        def go(devices=b"demo\tfastboot\n",st=None,**override):
            values={**defaults,**override}
            def var(args,**kw):
                k=args[-1]
                return subprocess.CompletedProcess(args,0,f"(bootloader) {k}: {values[k]}\nFinished.\n".encode())
            with patch.object(tr,"executable",return_value="fake"),patch.object(tr,"run",return_value=devices),\
                 patch.object(tr.sp,"run",side_effect=var):
                return tr.fastboot_identity(st if st is not None else {"unit":files.sha(b"demo")},flash=True)
        self.assertEqual(go()[0],["fake","-s","demo"])
        for bad in ({"product":"other"},{"unlocked":"no"},{"is-userspace":"yes"},
                    {"partition-size:boot":"0x04000000"},{"st":{"unit":"mismatch"}},{"st":{}},
                    {"devices":b""},{"devices":b"a fastboot\nb fastboot\n"},{"devices":b"demo adb"}):
            with self.subTest(bad=bad),self.assertRaises(files.Stop):go(**bad)

    def test_serial_pairing(self):
        pub=new_key()
        install=secrets.token_hex(16)
        ok=f"Redmi K30 5G / picasso RAM Linux\r\nInstaller {install}\r\n{pub} root@local\r\nSSH running\r\n"
        self.assertEqual(tr.parse_report(ok+ok,install),pub)
        for bad in (ok+new_key()+"\n",ok+"Active root: UFS\n",ok.replace(install,secrets.token_hex(16)),
                    ok.replace("SSH running","SSH pending"),ok.replace(pub,"missing")):
            with self.assertRaises(files.Stop):tr.parse_report(bad,install)

    def test_key_and_file_guards(self):
        key=new_key()
        self.assertEqual(boot.key_line(key+" test"),key)
        for bad in (key+"\n"+key,"not-a-key","ssh-ed25519 "+"A"*68):
            with self.assertRaises(files.Stop):boot.key_line(bad)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"image"
            files.atomic(path,b"test")
            tr.check_file(path,files.sha(b"test"),4)
            with self.assertRaises(files.Stop):tr.check_file(path,files.sha(b"test"),5)
            with self.assertRaises(files.Stop):tr.check_file(path,files.sha(b"diff"))

if __name__=="__main__":
    unittest.main()
