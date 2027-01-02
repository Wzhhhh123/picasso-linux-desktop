"""Only public, pinned assets go in the cache. Handset-specific files stay local."""
from __future__ import annotations

from pathlib import Path
import secrets
import tempfile
import time

from . import boot, packages
from .artifacts import BASE, CACHE, PRIVATE, fetch, require, sha
from .transport import check_file, require_verified_desktop

TAG = "v0.2.0-alpha.1"
RELEASE = "https://github.com/Wzhhhh123/picasso-linux-desktop/releases/download/" + TAG + "/"
FILES = {
    "Image": (48_134_656, boot.R3_SHA256),
    "bootstrap.tar.gz": (2_033_787, "70b06721dffac80c6b738a281f605faee5a4012d8a9731f519eb0d012ec796cf"),
    "root.tar.zst": (851_599_833, "fa304c1586a7c0862da64470bea263b1379eacba3c8268de0fb53127341e84df"),
}
TOOLS = ("noble-identity.sh", "noble-transfer.sh", "check-firmware.sh", "vendor.sh",
         "noble-touch-start.py", "picasso-touch-start.service", "noble-serial-bridge.py",
         "noble-usb-pace.py")
RUN = "/run/picasso-build/"


def assets(cache=CACHE):
    result = {}
    for name, (size, expected) in FILES.items():
        print("Checking", TAG, name, flush=True)
        path = cache / TAG / name
        result[name] = fetch(path, RELEASE + name, expected, limit=size, size=size)
    boot.check_r3(result["Image"].read_bytes())
    return result


def sources(fw, cache=CACHE):
    require(sha(fw) == boot.FW01 and len(fw) == boot.FW_LEN, "Ubuntu requires the verified FW01")
    stock = packages.firmware_files(cache)
    stock["novatek/" + boot.TOUCH.replace("fw03", "fw01")] = fw
    files = {"usr/lib/firmware/" + path: data for path, data in stock.items()}
    sums = "".join(sha(data) + "  " + path + "\n" for path, data in sorted(files.items()))
    files["setup/firmware.sha256"] = sums.encode("ascii")
    for name in TOOLS:
        files["setup/" + name] = boot.script(name)
    return files


def assemble(remote, state, inputs, files):
    require(state.get("system") == "ubuntu" and state.get("release") == TAG and
            state["touch"] == "FW01", "Ubuntu system, release or panel mismatch")
    prefix = "sh /run/noble-stage.sh " + state["installer"] + " " + state["boot_id"] + " "
    for name in ("noble-stage", "install", "job"):
        remote.send(BASE / "installer" / (name + ".sh"), "/run/" + name + ".sh")
    remote.send(BASE / "overlay/sbin/picasso-stability", "/run/tune.sh")
    remote.call(prefix + "new ubuntu", timeout=90)
    for name in ("bootstrap.tar.gz", "root.tar.zst"):
        size, expected = FILES[name]
        check_file(inputs[name], expected, size)
        print("Copying", name, "over USB to RAM", flush=True)
        remote.send(inputs[name], RUN + name)
    with tempfile.TemporaryDirectory(dir=PRIVATE) as temp:
        tar = Path(temp) / "source.tar"
        packages.archive(tar, files)
        remote.send(tar, RUN + tar.name)
    print("Extracting Ubuntu in RAM and verifying stock firmware", flush=True)
    return boot.key_line(remote.text(prefix + "assemble " + str(int(time.time())), timeout=1800))


def install_camera(state):
    require_verified_desktop(state)
    require(state.get("system") == "ubuntu" and state.get("release") == TAG and
            state.get("touch") == "FW01", "Ubuntu system, release or panel mismatch")
    from .transport import Remote
    remote = Remote(state, "ufs")
    folder = "/run/picasso-camera-" + secrets.token_hex(8)
    remote.call("set -eu; test \"$(uname -r)\" = " + boot.R3_RELEASE +
                "; timeout 18 /usr/local/lib/picasso-checks/system.py --all >/dev/null; "
                "umask 077; mkdir -m700 " + folder, timeout=30)
    for name in ("picasso-camera.py", "io.github.picasso.Camera.desktop"):
        remote.send(BASE / "extras/camera" / name, folder + "/" + name)
    print(remote.text("cd " + folder + " && exec /bin/bash -s",
                      data=boot.script("noble-camera.sh"), timeout=60))
