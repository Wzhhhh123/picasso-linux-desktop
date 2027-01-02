"""Offline host-side Ubuntu regression tests. All transports are test doubles."""
import base64
from contextlib import redirect_stdout
import io
from pathlib import Path
import secrets
import sys
import tarfile
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
import uuid

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from picasso import apps, artifacts, boot, cli, noble, workflow as flow


def ident():
    return str(uuid.uuid4())


def session():
    return dict(system="ubuntu", release=noble.TAG, installer=secrets.token_hex(16),
                boot_id=ident(), filesystem=ident(), part=ident(), boot_part=ident(),
                boot_hash=secrets.token_hex(32), desktop_sha=secrets.token_hex(32),
                unit=secrets.token_hex(32), touch="FW01")


def key():
    data = b"\0\0\0\x0bssh-ed25519\0\0\0\x20" + secrets.token_bytes(32)
    return "ssh-ed25519 " + base64.b64encode(data).decode("ascii")


def options(**other):
    return SimpleNamespace(**dict({"stock_boot": None, "touch_fw": None, "ubuntu": False, "refresh": False,
                                   "upstream_fw03": False, "tuna": False, "codex_deb": None, "cc_appimage": None},
                                  **other))


class Noble(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        quiet = redirect_stdout(io.StringIO())
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)

    def test_flavor_is_explicit(self):
        with patch.object(flow, "prepare") as prepare, patch.object(cli, "load", side_effect=AssertionError), \
             patch("picasso.transport.PRIVATE", self.base):
            self.assertEqual(cli.main(["prepare", "--ubuntu", "--ram-only"]), 0)
            prepare.assert_called_once_with(True, ubuntu=True)
            self.assertEqual(cli.main(["prepare"]), 0)
            prepare.assert_called_with(False, ubuntu=False)

    def test_private_directory_cannot_switch_editions(self):
        for state, ubuntu in ((session(), False), ({}, True), (dict(session(), release="old"), True)):
            with patch.object(flow, "executable"), patch.object(flow, "STATE") as f, \
                 patch.object(flow, "load", return_value=state), patch.object(flow, "make_key", side_effect=AssertionError), \
                 patch.object(noble, "assets", side_effect=AssertionError), self.assertRaises(artifacts.Stop):
                f.exists.return_value = True
                flow.prepare(ubuntu=ubuntu)

    def test_public_inputs_are_pinned(self):
        self.assertEqual(set(noble.FILES), {"root.tar.zst", "Image", "bootstrap.tar.gz"})
        self.assertEqual(noble.FILES["Image"][1], boot.R3_SHA256)
        with patch.object(noble, "fetch") as get, patch.object(boot, "check_r3") as verify:
            result = noble.assets(self.base)
            self.assertEqual(set(result), set(noble.FILES))
            for name, (size, fingerprint) in noble.FILES.items():
                self.assertGreater(size, 1000000)
                self.assertLessEqual(size, artifacts.MAX_RANGED)
                self.assertRegex(fingerprint, "^[0-9a-f]{64}$")
                get.assert_any_call(self.base/noble.TAG/name, noble.RELEASE+name, fingerprint, limit=size, size=size)
            verify.assert_called_once()

    def test_source_only_after_panel_validation(self):
        fw = b"X" * boot.FW_LEN
        with patch.object(noble.packages, "firmware_files") as make:
            for raw in (b"", b"short", fw):
                with self.assertRaises(artifacts.Stop):
                    noble.sources(raw)
            make.assert_not_called()
            make.return_value = {"qcom/a650_sqe.fw": b"example"}
            with patch.object(boot, "FW01", artifacts.sha(fw)):
                result = noble.sources(fw)
        self.assertEqual(result["usr/lib/firmware/novatek/"+boot.TOUCH.replace("fw03", "fw01")], fw)
        for name in noble.TOOLS:
            self.assertEqual(result["setup/"+name], boot.script(name))
        lines = result["setup/firmware.sha256"].decode("ascii").splitlines()
        self.assertEqual(len(lines), 2)
        for row in lines:
            digest, name = row.split("  ")
            self.assertTrue(name.startswith("usr/lib/firmware/"))
            self.assertEqual(digest, artifacts.sha(result[name]))

    def test_no_usb_for_incompatible_input(self):
        for change, args in (({"system": "alpine"}, options(ubuntu=True)), ({"release": "old"}, options()),
                             ({}, options(upstream_fw03=True)), ({}, options(refresh=True))):
            with patch.object(flow, "Remote", side_effect=AssertionError), patch.object(flow, "check_file"), \
                 patch.object(flow, "firmware", side_effect=AssertionError), self.assertRaises(artifacts.Stop):
                flow.stage(dict(session(), **change), args)
        for change in ({"release": "old"}, {"touch": "FW03"}, {"system": "alpine"}):
            with self.assertRaises(artifacts.Stop):
                noble.assemble(Mock(), dict(session(), **change), {}, {})

    def test_assembly_uses_ram_and_checks_payload(self):
        st = session()
        files = {}
        for name in ("bootstrap.tar.gz", "root.tar.zst"):
            path = self.base/name
            path.write_bytes(name.encode())
            files[name] = path
        expected = {name: (p.stat().st_size, artifacts.digest(p)) for name, p in files.items()}
        remote = Mock()
        def inspect(src, dst):
            self.assertTrue(dst.startswith("/run/"))
            if dst.endswith("/source.tar"):
                with tarfile.open(src) as t:
                    self.assertEqual(t.getnames(), ["setup/test"])
        remote.send.side_effect = inspect
        pin = remote.text.return_value = key()
        with patch.object(noble, "PRIVATE", self.base), patch.object(noble, "FILES", expected):
            self.assertEqual(noble.assemble(remote, st, files, {"setup/test": b"test"}), pin)
            self.assertEqual(remote.send.call_count, 7)
            self.assertIn("new ubuntu", remote.call.call_args.args[0])
            self.assertIn(st["boot_id"]+" assemble ", remote.text.call_args.args[0])
            self.assertEqual(remote.text.call_args.kwargs["timeout"], 1800)
            remote.reset_mock()
            files["root.tar.zst"].write_bytes(b"changed")
            with self.assertRaises(artifacts.Stop):
                noble.assemble(remote, st, files, {})
            remote.text.assert_not_called()
            self.assertNotIn(noble.RUN+"root.tar.zst", [c.args[1] for c in remote.send.call_args_list])

    def test_ram_stage_binds_release_and_desktop(self):
        st = session()
        st.pop("touch")
        image = self.base/"Image"
        image.write_bytes(b"candidate")
        fw = b"panel"
        pin = key()
        with patch.object(flow, "check_file"), patch.object(flow, "firmware", return_value=fw), \
             patch.object(flow, "save") as save, patch.object(flow, "Remote"), patch.object(flow, "report"), \
             patch.object(flow, "public", return_value=key()), patch.object(flow, "PRIVATE", self.base), \
             patch.object(boot, "FW01", artifacts.sha(fw)), patch.object(noble, "sources", return_value={}), \
             patch.object(noble, "assets", return_value={"Image": image}), \
             patch.object(boot, "build", return_value="A"*64) as build, patch.object(noble, "assemble", return_value=pin):
            flow.stage(st, options())
            self.assertEqual(build.call_args.kwargs, {"system": "ubuntu", "r3_image": b"candidate"})
            self.assertEqual(build.call_args.args[-1], st["part"]+" "+st["filesystem"])
            self.assertEqual(st["desktop_sha"], "A"*64)
            self.assertEqual(st["staged"], st["boot_id"])
            self.assertNotIn("write_attempt", st)
            self.assertEqual((self.base/"ufs.hosts").read_text().strip(), "picasso-ufs "+pin)
            self.assertEqual(save.call_count, 2)

    def test_wrong_phase_or_changed_setup_blocks_confirmation(self):
        st = session()
        st.update(staged=st["boot_id"], ufs_key=key())
        for phase in ("desktop", "ubuntu"):
            with patch.object(flow, "Remote") as ctor, patch.object(flow, "report"), \
                 patch.object(flow, "check_file"), patch.object(flow, "confirm", side_effect=AssertionError), \
                 patch.object(flow, "password", side_effect=AssertionError), self.assertRaises(artifacts.Stop):
                ctor.return_value.text.side_effect = [st["ufs_key"], phase, "changed"]
                flow.install(st)
            self.assertNotIn("write_attempt", st)

    def test_temporary_and_persistent_boot_reject_mixed_release(self):
        st = session()
        st.update(verified=st["desktop_sha"], tested=st["desktop_sha"], installed=True, battery=75, test_boot_id=ident())
        for extra in ({"release": "old"}, {"touch": "FW03"}):
            for action in (flow.flash, flow.test_boot):
                with patch.object(flow, "check_file", side_effect=AssertionError), self.assertRaises(artifacts.Stop):
                    action(dict(st, **extra))

    def test_desktop_and_reboot_use_ubuntu_paths(self):
        st = session()
        st.update(verified=st["desktop_sha"], tested=st["desktop_sha"], installed=True)
        new = ident()
        with patch.object(flow, "Remote") as ctor, patch.object(flow, "save"), patch.object(flow, "confirm"):
            remote = ctor.return_value
            remote.text.side_effect = [f"boot_id={new}\nbattery=60\nuptime=300\nstatus=ufs-gnome-fd620", st["boot_hash"]]
            flow.to_fastboot(st)
            self.assertEqual(remote.text.call_args_list[0].kwargs["data"], boot.script("noble-verify.sh"))
            cmd = remote.call.call_args.args[0]
            self.assertIn(new, cmd)
            self.assertIn(boot.R3_RELEASE, cmd)
            self.assertIn("systemctl --no-block --reboot-argument=bootloader reboot", cmd)
            self.assertIn("dpkg --audit", cmd)
            self.assertNotIn("/sbin/reboot", cmd)
            self.assertNotIn("flash", cmd)

    def test_camera_requires_verified_desktop(self):
        st = session()
        st.update(verified=st["desktop_sha"], tested=st["desktop_sha"], installed=True)
        with patch("picasso.transport.Remote") as ctor:
            for change in ({"system": "alpine"}, {"touch": "FW03"}, {"verified": None},
                           {"release": "unverified"}, {"installed": False}, {"tested": "different"}):
                with self.assertRaises(artifacts.Stop):
                    noble.install_camera(dict(st, **change))
            ctor.assert_not_called()
            noble.install_camera(st)
            ctor.assert_called_once_with(st, "ufs")
            remote = ctor.return_value
            self.assertIn(boot.R3_RELEASE, remote.call.call_args.args[0])
            self.assertEqual(remote.send.call_count, 2)
            for sent in remote.send.call_args_list:
                path, name = sent.args
                self.assertTrue(path.is_file())
                self.assertEqual(path.parent, ROOT/"extras/camera")
                self.assertTrue(name.startswith("/run/picasso-camera-") and name.endswith("/" + path.name))
                self.assertIn(artifacts.digest(path).encode(), remote.text.call_args.kwargs["data"])
            self.assertNotIn(b"--stream", remote.text.call_args.kwargs["data"])

    def test_apps_never_download_another_root(self):
        st = session()
        st.update(verified=st["desktop_sha"], tested=st["desktop_sha"], installed=True)
        with patch.object(apps, "Remote") as ctor, patch.object(apps, "resolve") as resolve, \
             patch.object(apps, "overlay_files", side_effect=AssertionError):
            for state, args in ((st, options(tuna=True)), (dict(st, release="bad"), options()),
                                (dict(st, verified="wrong"), options())):
                with self.assertRaises(artifacts.Stop):
                    apps.install_apps(state, args)
            ctor.assert_not_called()
            resolve.return_value = ROOT/"LICENSE"
            apps.install_apps(st, options())
            self.assertEqual([c.args[0] for c in resolve.call_args_list], ["codex.deb", "cc.AppImage"])
            commands = [c.args[0] for c in ctor.return_value.call.call_args_list]
            self.assertIn("PrivateNetwork=yes", commands[-1])
            self.assertIn("systemd-run", commands[-1])
            self.assertNotIn("base.tgz", "\n".join(commands))
            self.assertIn("status", ctor.return_value.text.call_args.args[0])

    def test_addons_require_verified_flash_when_a_write_was_attempted(self):
        st = session()
        st.update(verified=st["desktop_sha"], tested=st["desktop_sha"], installed=True)
        with patch.object(apps, "Remote") as desktop, patch("picasso.transport.Remote") as camera, \
             patch.object(apps, "resolve", return_value=ROOT/"LICENSE") as resolve:
            for extra in ({"touch": "FW03"}, {"flash_attempt": True}, {"flashed": True},
                          {"flash_attempt": True, "flashed": True},
                          {"flash_attempt": True, "flashed": True, "readback": "wrong"},
                          {"flash_attempt": True, "readback": st["desktop_sha"]}):
                changed = dict(st, **extra)
                with self.subTest(fields=tuple(extra)):
                    with self.assertRaises(artifacts.Stop):
                        noble.install_camera(changed)
                    with self.assertRaises(artifacts.Stop):
                        apps.install_apps(changed, options())
            desktop.assert_not_called()
            camera.assert_not_called()
            resolve.assert_not_called()
            st.update(flash_attempt=True, flashed=True, readback=st["desktop_sha"])
            noble.install_camera(st)
            apps.install_apps(st, options())
            camera.assert_called_once_with(st, "ufs")
            desktop.assert_called_once_with(st, "ufs")


if __name__ == "__main__":
    unittest.main()
