#!/usr/bin/python3 -I
"""Opt-in local still camera for the three verified Picasso RAW10 sensors.

A shutter press starts a short burst. The sensor is released before rendering.
There is no continuous streaming, cloud service, microphone or automatic save.
"""
import argparse
from contextlib import ExitStack
from datetime import datetime
import fcntl
import importlib.util
import os
from pathlib import Path
import resource
import secrets
import stat
import subprocess as sp
import sys
import threading

os.environ["OPENBLAS_NUM_THREADS"] = "1"
os.environ["OMP_NUM_THREADS"] = "1"
import numpy as np
from PIL import Image

CHECK = Path("/usr/local/lib/picasso-checks/camera.py")
SENSORS = {
    # 2x2 color order in the unrotated sensor image, V4L2 rotation.
    "imx686": ("RGGB", 270, "后置主摄", "Main"),
    "ov8856": ("GRBG", 90, "后置广角", "Wide"),
    "s5k3t2": ("GBRG", 90, "前置", "Front"),
}
MAX_FRAME = 24 * 1024**2


def raw10_rgb(frame, width, height, stride, pattern):
    """Unpack MIPI RAW10, preserving the two low bits and line padding.

    Return one linear RGB sample for each Bayer quad, averaging both greens.
    Working in strips bounds temporary allocations on the phone.
    """
    if (pattern not in ("RGGB", "GRBG", "GBRG") or width < 4 or width % 4 or
            height < 2 or height % 2 or not width*5//4 <= stride <= width*5//4 + 256 or
            len(frame) != stride * height or len(frame) > MAX_FRAME):
        raise ValueError("Unexpected camera frame")
    pixels = np.frombuffer(frame, dtype=np.uint8).reshape(height, stride)
    image = np.empty((height//2, width//2, 3), dtype=np.uint16)
    red, blue = pattern.index("R"), pattern.index("B")
    g0, g1 = [i for i, c in enumerate(pattern) if c == "G"]
    for y in range(0, height, 128):
        block = pixels[y:y+128, :width*5//4].reshape(-1, width//4, 5)
        unpacked = block[:, :, :4].astype(np.uint16)
        unpacked <<= 2
        for j in range(4):
            unpacked[:, :, j] |= (block[:, :, 4] >> (2*j)) & 3
        quad = unpacked.reshape(-1, width)
        planes = [quad[i//2::2, i%2::2] for i in range(4)]
        part = image[y//2:y//2+len(quad)//2]
        part[:, :, 0] = planes[red]
        part[:, :, 1] = (planes[g0] + planes[g1] + 1) // 2
        part[:, :, 2] = planes[blue]
    return image


def develop(raw, ev=0):
    """Coarse black level, bounded grey-world correction and display gamma.

    This is a quick software preview, not calibrated ISP tuning.
    """
    if (raw.ndim != 3 or raw.shape[2] != 3 or min(raw.shape[:2]) < 1 or
            raw.dtype != np.uint16 or not -2 <= ev <= 2):
        raise ValueError("Unexpected preview")
    probe = raw[::8, ::8].astype(np.float32)
    black = min(64, max(0, float(np.percentile(probe, 0.25))-2))
    probe = np.maximum(probe-black, 0)
    mid = np.maximum(np.mean(probe, axis=(0, 1)), 1.0)
    gains = np.clip(mid[1]/mid, 0.55, 2.5)
    clip = max(24, float(np.percentile(probe*gains, 99.5)))
    table = np.arange(1024, dtype=np.float32)[:, None]
    table = np.clip((table-black) * gains * (2.0**ev/clip), 0, 1)
    table = np.rint(255.0 * np.power(table, 1/2.2)).astype(np.uint8)
    rgb = np.empty(raw.shape, dtype=np.uint8)
    for c in range(3):
        rgb[:, :, c] = table[raw[:, :, c], c]
    return Image.fromarray(rgb)


def orient(photo, rotation):
    # V4L2_CID_CAMERA_SENSOR_ROTATION specifies the counterclockwise correction.
    if rotation not in (0, 90, 180, 270):
        raise ValueError("Unsupported orientation")
    if rotation == 0:
        return photo
    return photo.transpose({90: Image.Transpose.ROTATE_90, 180: Image.Transpose.ROTATE_180,
                            270: Image.Transpose.ROTATE_270}[rotation])


def save(photo, directory):
    """Save only on an explicit request, as the desktop user, with no EXIF."""
    directory = Path(directory)
    directory.mkdir(mode=0o700, exist_ok=True)
    fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or not stat.S_ISDIR(info.st_mode):
            raise PermissionError("Check the owner of Pictures")
        name = datetime.now().strftime("Picasso-%Y%m%d-%H%M%S-") + secrets.token_hex(3) + ".jpg"
        new = os.open(name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW | os.O_CLOEXEC,
                      0o600, dir_fd=fd)
        try:
            with os.fdopen(new, "wb") as sink:
                photo.save(sink, format="JPEG", quality=92, subsampling=0, exif=b"")
                sink.flush()
                os.fsync(sink.fileno())
            os.fsync(fd)
        except BaseException:
            os.unlink(name, dir_fd=fd)
            raise
        return name
    finally:
        os.close(fd)


def device_ready():
    return (os.geteuid() == 1000 and os.uname().release == "7.3.5-picasso-r3" and
            Path("/etc/picasso-ubuntu").is_file() and
            Path("/sys/firmware/devicetree/base/model").read_bytes().rstrip(b"\0") == b"Xiaomi Redmi K30 5G" and
            Path("/sys/devices/soc0/soc_id").read_text().strip() == "400")


def camera_module():
    if not device_ready() or not CHECK.is_file() or CHECK.is_symlink():
        raise RuntimeError("Requires picasso and the Ubuntu camera tools")
    info = CHECK.stat()
    if info.st_uid or info.st_mode & 0o022:
        raise RuntimeError("Unexpected camera module permissions")
    spec = importlib.util.spec_from_file_location("picasso_sensor", CHECK)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def snap(lens):
    """Start a three-frame local capture only after a shutter press."""
    if lens not in SENSORS:
        raise ValueError("Unknown lens")
    module = camera_module()
    pattern, expected, *_ = SENSORS[lens]
    d = Path("/run/user/1000")
    if d.is_symlink() or d.stat().st_uid != os.getuid():
        raise PermissionError("No private runtime directory")
    fd = os.open(d/"picasso-camera.lock", os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW | os.O_RDWR, 0o600)
    with os.fdopen(fd, "r+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        module.validate_graph(lens, module.media("-p"))
        with ExitStack() as cleanup:
            video, rotation, width, height, stride, size = module.setup(lens, cleanup)
            if rotation != expected or not 0 < size <= MAX_FRAME:
                raise RuntimeError("Unexpected camera metadata")
            result = sp.run(["/usr/bin/v4l2-ctl", "-d", video, "--stream-mmap=4", "--stream-count=3",
                             "--stream-to=-"], stdout=sp.PIPE, stderr=sp.DEVNULL, stdin=sp.DEVNULL,
                            check=True, timeout=7)
            if len(result.stdout) != size*3:
                raise RuntimeError("Incomplete camera frame")
    return raw10_rgb(memoryview(result.stdout)[-size:], width, height, stride, pattern)


def sample():
    """Synthetic color bars only. Does not contact a camera."""
    bars = np.array([[900, 900, 900], [900, 900, 20], [20, 900, 900],
                     [20, 900, 20], [900, 20, 900], [900, 20, 20],
                     [20, 20, 900], [15, 15, 15]], dtype=np.uint16)
    frame = np.broadcast_to(np.repeat(bars, 96, axis=0), (1024, 768, 3)).copy()
    frame[768:896] = np.linspace(0, 1023, 768, dtype=np.uint16)[None, :, None]
    frame[896:] = frame[896:] // 5
    return frame


def show(demo):
    import gi
    gi.require_version("Gtk", "4.0")
    gi.require_version("Adw", "1")
    from gi.repository import Adw, Gdk, GdkPixbuf, Gio, GLib, Gtk
    zh = os.environ.get("LC_ALL", os.environ.get("LC_MESSAGES", os.environ.get("LANG", ""))).startswith("zh")
    tr = lambda cn, en: cn if zh else en
    # The V4L2 metadata parser requires the untranslated field names.
    os.environ["LC_ALL"] = "C"

    class Window(Adw.ApplicationWindow):
        def __init__(self, app):
            super().__init__(application=app, title=tr("随手拍", "Picasso Camera"))
            self.set_default_size(600, 680)
            self.set_icon_name("camera-photo")
            self.maximize()
            self.busy = False
            self.raw = self.photo = None
            self.angle = self.ev = 0
            self.connect("close-request", lambda *_: self.busy)
            content = Adw.ToolbarView()
            header = Adw.HeaderBar()
            header.set_title_widget(Adw.WindowTitle(
                title=tr("随手拍", "Picasso Camera"),
                subtitle=tr("测试色条", "Test bars") if demo else tr("单张拍摄", "Single shot")))
            content.add_top_bar(header)
            names = [s[2 if zh else 3] for s in SENSORS.values()]
            self.lens = Gtk.DropDown.new_from_strings(names)
            self.lens.set_tooltip_text(tr("选择镜头", "Select lens"))
            header.pack_start(self.lens)
            self.status = Adw.StatusPage(icon_name="camera-photo-symbolic",
                title=tr("相机已关闭", "Camera is off"),
                description=tr("轻触下方按钮拍一张。确认后才保存到图片目录。",
                               "Tap the shutter to take a photo. Save to Pictures only if you choose."))
            self.picture = Gtk.Picture(can_shrink=True, content_fit=Gtk.ContentFit.CONTAIN)
            self.stack = Gtk.Stack(vexpand=True, hexpand=True)
            self.stack.add_named(self.status, "off")
            self.stack.add_named(self.picture, "on")
            content.set_content(self.stack)
            panel = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            panel.set_margin_bottom(14)
            panel.set_margin_top(8)
            self.note = Gtk.Label(label="", wrap=True, justify=Gtk.Justification.CENTER, max_width_chars=44)
            self.note.add_css_class("dim-label")
            panel.append(self.note)
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10, halign=Gtk.Align.CENTER)
            def button(icon, text, callback):
                btn = Gtk.Button(icon_name=icon, tooltip_text=text)
                btn.set_size_request(52, 52)
                btn.add_css_class("circular")
                btn.update_property([Gtk.AccessibleProperty.LABEL], [text])
                btn.connect("clicked", callback)
                row.append(btn)
                return btn
            self.clear_btn = button("user-trash-symbolic", tr("丢弃预览", "Discard preview"), self.clear)
            self.rotate_btn = button("object-rotate-right-symbolic", tr("顺时针旋转", "Rotate clockwise"), self.turn)
            self.shutter = button("camera-photo-symbolic", tr("拍一张", "Take photo"), self.take)
            self.shutter.set_size_request(66, 66)
            self.shutter.add_css_class("suggested-action")
            self.ev_btn = button("display-brightness-symbolic", tr("调整照片亮度", "Adjust brightness"), self.adjust)
            self.save_btn = button("document-save-symbolic", tr("保存到图片目录", "Save to Pictures"), self.store)
            self.save_btn.add_css_class("suggested-action")
            panel.append(row)
            content.add_bottom_bar(panel)
            self.set_content(content)
            self.update_buttons()
            if demo:
                self.take(None)

        def update_buttons(self):
            for btn in (self.clear_btn, self.rotate_btn, self.ev_btn):
                btn.set_sensitive(self.photo is not None and not self.busy)
            self.save_btn.set_sensitive(self.photo is not None and not demo and not self.busy)
            self.shutter.set_sensitive(not self.busy)
            self.lens.set_sensitive(not self.busy and not demo)

        def take(self, _btn):
            if self.busy:
                return
            lens = tuple(SENSORS)[self.lens.get_selected()]
            self.busy = True
            self.note.set_label(tr("正在处理…", "Processing…") if demo else
                                tr("拍摄中，请保持手机稳定。", "Hold still while capturing."))
            self.update_buttons()

            def work():
                try:
                    raw = sample() if demo else snap(lens)
                    angle = 0 if demo else SENSORS[lens][1]
                    image = orient(develop(raw), angle)
                except Exception:
                    GLib.idle_add(self.ready, lens, None, 0, None)
                    return
                GLib.idle_add(self.ready, lens, raw, angle, image)
            threading.Thread(target=work, daemon=False).start()

        def ready(self, lens, raw, angle, image):
            self.busy = False
            if image is None:
                self.note.set_label(tr("未取得新画面。请关闭其他相机应用后重试。",
                                       "No new image. Close other camera apps and try again."))
            else:
                self.name = tr("模拟色条", "Synthetic bars") if demo else SENSORS[lens][2 if zh else 3]
                self.raw, self.angle, self.ev = raw, angle, 0
                self.display(image)
            self.update_buttons()
            return False

        def display(self, image):
            self.photo = image
            thumb = image.copy()
            thumb.thumbnail((1280, 1280))
            w, h = thumb.size
            buf = GdkPixbuf.Pixbuf.new_from_bytes(GLib.Bytes.new(thumb.tobytes()),
                GdkPixbuf.Colorspace.RGB, False, 8, w, h, w*3)
            self.picture.set_paintable(Gdk.Texture.new_for_pixbuf(buf))
            self.stack.set_visible_child_name("on")
            hint = tr("未保存", "Not saved") if not demo else tr("无相机访问", "No camera access")
            self.note.set_label(f"{self.name}  ·  {image.width} × {image.height}  ·  {self.ev:+d} EV  ·  {hint}")
            self.save_btn.set_sensitive(not demo and not self.busy)

        def adjust(self, _btn):
            self.ev = self.ev+1 if self.ev < 2 else -2
            self.display(orient(develop(self.raw, self.ev), self.angle))

        def turn(self, _btn):
            self.angle = (self.angle+270) % 360
            self.display(orient(self.photo, 270))

        def clear(self, _btn):
            self.raw = self.photo = None
            self.picture.set_paintable(None)
            self.note.set_label("")
            self.stack.set_visible_child_name("off")
            self.update_buttons()

        def store(self, _btn):
            if demo or self.photo is None or self.busy:
                return
            try:
                name = save(self.photo, Path.home()/"Pictures")
            except OSError:
                self.note.set_label(tr("保存失败，请检查图片目录和剩余空间。",
                                       "Cannot save. Check Pictures and free space."))
                return
            self.note.set_label(tr("已保存到 ", "Saved to ")+"~/Pictures/"+name)
            self.save_btn.set_sensitive(False)

    app_id = "io.github.picasso.CameraDemo" if demo else "io.github.picasso.Camera"
    app = Adw.Application(application_id=app_id, flags=Gio.ApplicationFlags.DEFAULT_FLAGS)
    app.connect("activate", lambda a: (a.get_active_window() or Window(a)).present())
    return app.run([sys.argv[0]])


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--demo", action="store_true", help="Generated color bars. No camera access, no save.")
    args = cli.parse_args()
    os.umask(0o077)
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.environ["LC_NUMERIC"] = "C"
    os.environ["PATH"] = "/usr/bin:/bin"
    os.environ["GSK_RENDERER"] = "cairo"
    if os.geteuid() == 0 or (not args.demo and not device_ready()):
        sys.exit("Use the regular picasso desktop on Ubuntu with r3.")
    sys.exit(show(args.demo))
