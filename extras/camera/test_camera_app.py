"""Synthetic samples and temporary files only. Run as a regular Linux user."""
import importlib.util
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

spec = importlib.util.spec_from_file_location("picasso_camera", Path(__file__).with_name("picasso-camera.py"))
app = importlib.util.module_from_spec(spec)
spec.loader.exec_module(app)


def pack(raw, padding):
    h, w = raw.shape
    rows = bytearray()
    for y in range(h):
        for x in range(0, w, 4):
            v = [int(a) for a in raw[y, x:x+4]]
            rows.extend(a >> 2 for a in v)
            rows.append(sum((a & 3) << (2*j) for j, a in enumerate(v)))
        rows.extend([0xA5]*padding)
    return bytes(rows)


class TestApp(unittest.TestCase):
    def test_bayer_order_and_stride(self):
        for pattern, _, *_ in app.SENSORS.values():
            values = {"R": 1023, "G": 461, "B": 2}
            tile = np.array([values[c] for c in pattern], dtype=np.uint16).reshape(2, 2)
            raw = np.tile(tile, (89, 14))
            for padding in (0, 1, 8, 27, 256):
                data = pack(raw, padding)
                result = app.raw10_rgb(data, 28, 178, 35+padding, pattern)
                self.assertEqual(result.shape, (89, 14, 3))
                self.assertTrue(np.all(result == [1023, 461, 2]))

    def test_all_ten_bits(self):
        ramp = np.arange(1024, dtype=np.uint16).reshape((16, 64))
        for p in ("RGGB", "GRBG", "GBRG"):
            data = pack(ramp, 4)
            rgb = app.raw10_rgb(data, 64, 16, 84, p)
            for y in range(8):
                for x in range(32):
                    q = ramp[2*y:2*y+2, 2*x:2*x+2].flatten().tolist()
                    greens = sum(v for v, t in zip(q, p) if t == "G")
                    self.assertEqual(rgb[y, x].tolist(), [q[p.index("R")], (greens+1)//2, q[p.index("B")]])

    def test_invalid_format(self):
        for params in [(4, 2, 5, "BGGR"), (3, 2, 5, "RGGB"), (4, 2, 4, "RGGB"),
                       (4, 2, 6, "GBRG"), (4, 3, 5, "GRBG"), (4, 0, 5, "GRBG")]:
            with self.assertRaises(ValueError):
                app.raw10_rgb(bytes(10), *params)

    def test_cardinal_rotation(self):
        img = Image.new("RGB", (8, 6))
        img.putpixel((0, 0), (87, 1, 13))
        for angle, corner in [(0, (0, 0)), (90, (0, 7)), (180, (7, 5)), (270, (5, 0))]:
            out = app.orient(img, angle)
            self.assertEqual(out.getpixel(corner), (87, 1, 13))
        with self.assertRaises(ValueError):
            app.orient(img, 15)

    def test_dark_and_bright(self):
        raw = np.zeros((48, 48, 3), dtype=np.uint16)
        self.assertEqual(app.develop(raw).getextrema(), ((0, 0),)*3)
        raw[1:8] = 80
        raw[-16:] = 1023
        a = [app.develop(raw, value).getpixel((5, 5))[0] for value in range(-2, 3)]
        self.assertTrue(all(0 < i < j <= 255 for i, j in zip(a, a[1:])))
        with self.assertRaises(ValueError):
            app.develop(raw, 3)

    def test_demo_never_calls_camera(self):
        with patch.object(app, "snap", side_effect=AssertionError):
            self.assertEqual(app.develop(app.sample()).size, (768, 1024))

    def test_private_save_and_cleanup(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            pic = root / "Pictures"
            img = Image.new("RGB", (80, 54), "green")
            img.info["exif"] = b"deliberately excluded"
            one = pic / app.save(img, pic)
            two = pic / app.save(img, pic)
            self.assertNotEqual(one, two)
            self.assertEqual(one.stat().st_mode & 0o777, 0o600)
            with Image.open(one) as photo:
                self.assertEqual(photo.size, img.size)
                self.assertFalse(photo.getexif())
            with patch.object(img, "save", side_effect=OSError), self.assertRaises(OSError):
                app.save(img, pic)
            self.assertEqual(len(list(pic.iterdir())), 2)
            link = root / "link"
            link.symlink_to(pic)
            with self.assertRaises(OSError):
                app.save(img, link)
            self.assertEqual(len(list(pic.iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
