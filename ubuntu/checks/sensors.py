#!/usr/bin/python3 -I
"""Short Qualcomm SSC measurement test. Only counters leave the process."""
import argparse
import ctypes as ct
import json
import math
import os
from pathlib import Path
import subprocess as sp
import sys
import time

LIB = "/usr/local/lib/picasso-hw/libssc.so.2"
TYPES = {"accelerometer": (ct.c_float,) * 3, "gyroscope": (ct.c_float,) * 3,
         "light": (ct.c_float,), "proximity": (ct.c_int,),
         "magnetometer": (ct.c_float,) * 3, "compass": (ct.c_float,)}
PTR = ct.c_void_p


def function(lib, name, result, *args):
    symbol = getattr(lib, name)
    symbol.restype, symbol.argtypes = result, args
    return symbol


def valid(name, values):
    if len(values) != len(TYPES[name]) or not all(map(math.isfinite, values)):
        return False
    if name == "proximity":
        return values[0] in (0, 1)
    if name == "light":
        return 0 <= values[0] < 2_000_000
    if name == "compass":
        return -360 <= values[0] <= 360
    if name == "accelerometer":
        return 0.1 < math.hypot(*values) < 200
    return max(map(abs, values)) < 1_000_000


def measure(name):
    ssc = ct.CDLL(LIB)
    glib = ct.CDLL("libglib-2.0.so.0")
    gobj = ct.CDLL("libgobject-2.0.so.0")
    create = function(ssc, "ssc_sensor_" + name + "_new_sync", PTR, PTR, PTR)
    start = function(ssc, "ssc_sensor_" + name + "_open_sync", ct.c_int, PTR, PTR, PTR)
    stop = function(ssc, "ssc_sensor_" + name + "_close_sync", ct.c_int, PTR, PTR, PTR)
    connect = function(gobj, "g_signal_connect_data", ct.c_ulong, PTR, ct.c_char_p, PTR, PTR, PTR, ct.c_int)
    disconnect = function(gobj, "g_signal_handler_disconnect", None, PTR, ct.c_ulong)
    release = function(gobj, "g_object_unref", None, PTR)
    step = function(glib, "g_main_context_iteration", ct.c_int, PTR, ct.c_int)
    result = {"opened": False, "closed": False, "valid": 0, "invalid": 0}

    @ct.CFUNCTYPE(None, PTR, *TYPES[name], PTR)
    def count(sender, *args):
        result["valid" if valid(name, args[:-1]) else "invalid"] += 1

    device = create(None, None)
    if device:
        handler = connect(device, b"measurement", count, None, None, 0)
        try:
            if handler and start(device, None, None):
                result["opened"] = True
                try:
                    until = time.monotonic() + 3
                    while time.monotonic() < until:
                        if not step(None, 0):
                            time.sleep(.005)
                finally:
                    result["closed"] = bool(stop(device, None, None))
        finally:
            if handler:
                disconnect(device, handler)
            release(device)
    return result


def passed(result):
    return (result.get("opened") is True and result.get("closed") is True and
            result.get("valid", 0) > 0 and result.get("invalid") == 0)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--sensor", choices=tuple(TYPES), help="Test just this sensor")
    p.add_argument("--worker", choices=tuple(TYPES), help=argparse.SUPPRESS)
    args = p.parse_args()
    if (not Path("/etc/picasso-ubuntu").is_file() or
            Path("/sys/devices/soc0/soc_id").read_text().strip() != "400" or
            not Path("/dev/fastrpc-adsp").is_char_device() or not Path(LIB).is_file() or
            os.uname().machine != "aarch64"):
        sys.exit("Requires Ubuntu on picasso with ADSP running")
    if args.worker:
        print(json.dumps(measure(args.worker)))
        return
    success = True
    for sensor in [args.sensor] if args.sensor else TYPES:
        try:
            child = sp.run([sys.executable, "-IB", str(Path(__file__).resolve()), "--worker", sensor],
                           stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.DEVNULL, timeout=14,
                           env={"PATH": "/usr/bin:/bin", "LANG": "C"})
            data = json.loads(child.stdout) if not child.returncode else {"unavailable": True}
        except (sp.TimeoutExpired, ValueError):
            data = {"incomplete": True}
        success &= passed(data)
        print(json.dumps({sensor: data}, sort_keys=True), flush=True)
    if not success:
        sys.exit(2)


if __name__ == "__main__":
    main()
