"""Synthetic RAW10 data and mocked control calls only. Does not access cameras."""
from contextlib import ExitStack, redirect_stdout
import importlib.util
import io
import os
from pathlib import Path
import unittest
from unittest.mock import patch, Mock

if os.name == "posix":
    path = Path(__file__).resolve().parents[1]/"checks/camera.py"
    spec = importlib.util.spec_from_file_location("cam",path)
    cam = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cam)


@unittest.skipUnless(os.name == "posix", "Linux V4L2 fixture")
class Sensors(unittest.TestCase):
    def setUp(self):
        ctx = ExitStack()
        self.addCleanup(ctx.close)
        self.graph = "model    Qualcomm Camera Subsystem\nov8856 5-0010\n[ENABLED,IMMUTABLE]\n"
        self.calls = []
        self.index = "ov8856"
        self.original = -1
        self.fail = None
        self.rotation = None

        def media(*args):
            self.calls.append(args)
            if args[0]=="-p":
                return self.graph
            if self.fail and self.fail in args[-1]:
                raise RuntimeError("Test route setup failed")

        def text(*args):
            self.calls.append(args)
            _,_,_,w,h,_,fmt = cam.SENSORS[self.index]
            if args[-1]=="camera_sensor_rotation":
                return "camera_sensor_rotation: %d" % (self.rotation or cam.ROTATION[self.index])
            if args[-1]=="test_pattern":
                return "test_pattern: 3 (grey)"
            if args[-1]=="--get-fmt-video":
                stride = w*5//4 + 16
                return (f"Width/Height : {w}/{h}\nPixel Format : '{fmt}'\n"
                        f"Bytes per Line : {stride}\nSize Image : {stride*h}\n")
            return ""
        ctx.enter_context(patch.object(cam, "media", side_effect=media))
        ctx.enter_context(patch.object(cam, "text", side_effect=text))
        ctx.enter_context(patch.object(cam, "find_node", side_effect=lambda n: "/dev/fake"))
        self.capture = ctx.enter_context(patch.object(cam.sp, "run", side_effect=AssertionError("No real capture")))

    def test_exact_boot223_formats(self):
        for camera, angle, fmt in (("ov8856",90,"pgAA"),("s5k3t2",90,"pGAA"),("imx686",270,"pRAA")):
            self.index = camera
            with ExitStack() as cleanup:
                _,rot,w,h,stride,size = cam.setup(camera, cleanup)
            self.assertEqual(rot,angle)
            self.assertEqual(stride, w*5//4+16)
            self.assertEqual(size, stride*h)
            self.assertTrue(any("pixelformat="+fmt in call[-1] for call in self.calls))
            self.assertEqual([v[-1][-3:] for v in self.calls if v[0]=="-l"], ["[1]","[1]","[0]","[0]"])
            self.assertFalse(any(v[0]=="-r" for v in self.calls))
            self.calls.clear()

    def test_rotation_mismatch_fails_before_write(self):
        self.rotation = 270
        with self.assertRaises(RuntimeError):
            cam.measure("ov8856")
        self.assertNotIn("-l",[v[0] for v in self.calls])
        self.capture.assert_not_called()

    def test_in_use_or_wrong_controller_fails_closed(self):
        for graph in ("", "ov8856 5-0010", "Qualcomm Camera Subsystem",
                      self.graph+"[ENABLED]", self.graph+"[ENABLED, DYNAMIC]"):
            with self.assertRaises(RuntimeError):
                cam.validate_graph("ov8856",graph)
        self.capture.assert_not_called()

    def test_partial_route_undo(self):
        self.fail = '"msm_vfe0_rdi0":0[1]'
        with self.assertRaises(RuntimeError):
            cam.measure(self.index)
        self.assertEqual(self.calls[-1], ("-l",'"msm_csiphy0":1->"msm_csid0":0[0]'))
        self.capture.assert_not_called()

    def test_failure_restores_pattern_and_only_our_two_links(self):
        self.capture.side_effect = cam.sp.TimeoutExpired(["synthetic"],1, output=b"omitted")
        with self.assertRaises(cam.sp.TimeoutExpired):
            cam.measure(self.index,pattern=True)
        self.assertEqual(self.calls[-3][-1],"test_pattern=3")
        self.assertEqual([v[-1][-3:] for v in self.calls[-2:]], ["[0]","[0]"])
        self.assertTrue(all(call[0]!="-r" for call in self.calls))

    def test_three_frames_only_no_disk_or_pixels_in_report(self):
        # 88 pixels -> 110 payload bytes per row. Add non-image padding.
        n,h,stride = 88,8,128
        row = bytes([12])*55+bytes([201])*55+b"__private_pixels__"
        self.assertEqual(len(row),stride)
        data = row*h*3
        self.capture.side_effect = None
        self.capture.return_value = Mock(stdout=data)
        with patch.object(cam, "setup", return_value=("/dev/fake",90,n,h,stride,stride*h)):
            output = io.StringIO()
            with redirect_stdout(output):
                cam.measure("ov8856")
            self.assertIn("frames=3/3 brightness range=12..201",output.getvalue())
            self.assertNotIn("private",output.getvalue())
            cmd = self.capture.call_args.args[0]
            self.assertIn("--stream-to=-",cmd)
            self.assertIn("--stream-count=3",cmd)
            self.assertEqual(self.capture.call_args.kwargs["stdout"],cam.sp.PIPE)
            for other in (data[:-1],bytes(len(data)),(bytes(110)+bytes([255])*18)*h*3):
                self.capture.return_value = Mock(stdout=other)
                with self.assertRaises(RuntimeError):
                    cam.measure("ov8856")


if __name__ == "__main__":
    unittest.main()
