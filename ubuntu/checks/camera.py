#!/usr/bin/python3 -I
"""Picasso boot223. Opt-in camera check, zero file output, no image transport."""
import argparse
from contextlib import ExitStack
from pathlib import Path
import os
import re
import resource
import subprocess as sp
import sys

# Sensor name, CSIPHY, CSID and VFE, pixel array, reported media bus code, RAW10 FourCC.
SENSORS = {
    "ov8856": ("ov8856 5-0010", 0, 0, 3280, 2464, "SGRBG10_1X10", "pgAA"),
    "s5k3t2": ("s5k3t2 3-0056", 2, 1, 2592, 1940, "SGBRG10_1X10", "pGAA"),
    "imx686": ("imx686 4-001a", 1, 2, 4624, 3472, "SRGGB10_1X10", "pRAA"),
}
# These are the V4L2 sensor controls from the boot223 DTB. A camera
# application's clockwise display transform may be the inverse.
ROTATION = {"ov8856": 90, "s5k3t2": 90, "imx686": 270}


def text(*args):
    return sp.run(args, timeout=6, stdin=sp.DEVNULL, stdout=sp.PIPE,
                  stderr=sp.PIPE, text=True, check=True).stdout


def media(*args):
    return text("media-ctl", "-d", "/dev/media0", *args)


def find_node(name):
    paths = [p.parent.name for p in Path("/sys/class/video4linux").glob("*/name")
             if p.read_text().strip() == name]
    if len(paths) != 1:
        raise RuntimeError("Missing or ambiguous camera entity " + name)
    return "/dev/" + paths[0]


def validate_graph(camera, graph):
    if "Qualcomm Camera Subsystem" not in graph or SENSORS[camera][0] not in graph:
        raise RuntimeError("Unexpected media device or missing sensor")
    for flags in re.findall(r"\[([A-Z_, ]+)\]", graph):
        options = {s.strip() for s in flags.split(",")}
        if "ENABLED" in options and "IMMUTABLE" not in options:
            raise RuntimeError("Camera pipeline already in use, close other camera applications first")


def setup(camera, cleanup):
    name, phy, index, w, h, code, pixel = SENSORS[camera]
    sensor = find_node(name)
    video = find_node(f"msm_vfe{index}_video0")
    phase = f"msm_csiphy{phy}"
    csid = f"msm_csid{index}"
    vfe = f"msm_vfe{index}_rdi0"
    controls = text("v4l2-ctl", "-d", sensor, "-C", "camera_sensor_rotation")
    rotation = int(controls.strip().split(":")[-1].split()[0])
    if rotation != ROTATION[camera]:
        raise RuntimeError("Unexpected camera rotation for boot223")
    for route in (f'"{phase}":1->"{csid}":0', f'"{csid}":1->"{vfe}":0'):
        media("-l", route+"[1]")
        cleanup.callback(media, "-l", route+"[0]")
    media("-V", ",".join(f'"{entity}":0[fmt:{code}/{w}x{h}]' for entity in (name, phase, csid, vfe)))
    text("v4l2-ctl", "-d", video, "-v", f"width={w},height={h},pixelformat={pixel}")
    fmt = text("v4l2-ctl", "-d", video, "--get-fmt-video")
    stride = int(re.search(r"Bytes per Line\s*:\s*(\d+)", fmt)[1])
    size = int(re.search(r"Size Image\s*:\s*(\d+)", fmt)[1])
    if (pixel not in fmt or f"{w}/{h}" not in fmt or not w*5//4 <= stride <= w*5//4+256
            or size != stride*h or size > 24*1024*1024):
        raise RuntimeError("Unexpected VFE format")
    return video, rotation, w, h, stride, size


def measure(camera, pattern=False):
    validate_graph(camera, media("-p"))
    sensor = find_node(SENSORS[camera][0])
    # Never reset the entire media graph. Tear down only our two routes
    # in reverse order, including if the second route or capture fails.
    with ExitStack() as cleanup:
        video, rotation, w, h, stride, size = setup(camera, cleanup)
        if pattern:
            original = int(text("v4l2-ctl", "-d", sensor, "-C", "test_pattern").split(":")[-1].split()[0])
            cleanup.callback(text, "v4l2-ctl", "-d", sensor, "-c", "test_pattern=" + str(original))
            text("v4l2-ctl", "-d", sensor, "-c", "test_pattern=2")
        # Pass standard output only to this process through an anonymous pipe.
        result = sp.run(["v4l2-ctl", "-d", video, "--stream-mmap=4", "--stream-count=3", "--stream-to=-"],
                        stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.PIPE, timeout=6, check=True)
        if len(result.stdout) != size*3:
            raise RuntimeError("Expected three complete RAW10 frames")
        samples = []
        for i in range(3):
            frame = memoryview(result.stdout)[i*size:(i+1)*size]
            # Sample the high 8 bits of packed RAW10 pixels. Report aggregate
            # brightness levels only, never bytes, frame contents or paths.
            pixels = frame[0::5*103] if stride == w*5//4 else bytes(
                frame[y*stride+x] for y in range(0,h,23) for x in range(0,w*5//4,55))
            samples.append((min(pixels), max(pixels), sum(pixels)/len(pixels)))
        if any(high - low < (64 if pattern else 1) for low, high, mean in samples):
            raise RuntimeError("No brightness variation")
    print("%s %dx%d RAW10 sensor_rotation=%d frames=3/3 brightness range=%d..%d mean=%.2f..%.2f" %
          (camera, w, h, rotation, min(a[0] for a in samples), max(a[1] for a in samples),
           min(a[2] for a in samples), max(a[2] for a in samples)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--local-camera", choices=SENSORS, required=True,
                        help="Briefly activate this camera for a RAM-only test")
    parser.add_argument("--test-pattern", action="store_true", help="Use the sensor's internal test pattern")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.environ["LC_ALL"] = "C"
    if (Path("/sys/firmware/devicetree/base/model").read_bytes().rstrip(b"\0") != b"Xiaomi Redmi K30 5G"
            or Path("/sys/devices/soc0/soc_id").read_text().strip() != "400"
            or os.uname().release not in ("7.3.5-00001-gfdb38e3cdc12-dirty", "7.3.5-picasso-r3")):
        sys.exit("Expected picasso boot223")
    try:
        measure(args.local_camera, args.test_pattern)
    except (sp.CalledProcessError, sp.TimeoutExpired, RuntimeError, ValueError, TypeError) as exc:
        # Never include captured stdout or raw video in diagnostics.
        if isinstance(exc, sp.SubprocessError):
            print("Camera command failed:", exc.cmd[0], exc.cmd[3:4], getattr(exc, "returncode", "timeout"),
                  file=sys.stderr)
        else:
            print("Camera check failed:", str(exc), file=sys.stderr)
        sys.exit(1)
