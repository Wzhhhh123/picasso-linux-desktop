#!/usr/bin/python3 -I
"""Short local two-tone speaker/microphone loopback. No files or network."""
from array import array
import argparse
import concurrent.futures
import json
import math
from pathlib import Path
import resource
import subprocess as sp
import sys
import time

RATE = 48000
FREQ = (730, 1210)


def tones():
    samples = array("h")
    for hz in FREQ:
        for i in range(RATE // 3):
            gain = min(i, RATE // 3 - i, 700) / 700
            value = int(1850 * gain * math.sin(2 * math.pi * hz * i / RATE))
            samples.extend([value, value])
        samples.extend([0] * (RATE // 8))
    return samples.tobytes()


def strength(data, hz):
    coeff = 2 * math.cos(2 * math.pi * hz / RATE)
    x = y = 0.0
    for val in data:
        x, y = val + coeff * x - y, x
    return 2 * math.sqrt(max(0.0, x*x + y*y - coeff*x*y)) / len(data)


def evaluate(data):
    samples = array("h", data)
    window = RATE // 10
    if len(samples) < RATE:
        raise RuntimeError("Insufficient capture frames")
    results = []
    for hz in FREQ:
        windows = [samples[i:i+window] for i in range(0, len(samples)-window, window//2)]
        levels = [strength(w, hz) for w in windows]
        idx = levels.index(max(levels))
        peak = levels[idx]
        reference = max(1, strength(windows[idx], hz + 140), strength(windows[idx], hz - 140),
                        sum(levels[:2]) / 2)
        ratio = 20 * math.log10(max(1, peak) / reference)
        print("%d Hz tone strength %.1f, contrast %.1f dB" % (hz, peak, ratio))
        results.append((idx, peak, ratio))
    return (results[0][0] < results[1][0] and
            all(peak >= 5 and db >= 9 for _, peak, db in results))


def endpoint(kind, name, devices):
    """Reject monitor sources, Bluetooth, USB and ambiguous device names."""
    prefix = {"source": "alsa_input.platform-sound.", "sink": "alsa_output.platform-sound."}[kind]
    port = {"source": "mic", "sink": "speaker"}[kind]
    matches = [d for d in devices if d.get("name") == name]
    if len(matches) != 1 or not name.startswith(prefix) or name.endswith(".monitor"):
        raise RuntimeError("Select the internal speaker and microphone first")
    dev = matches[0]
    if dev.get("mute") is not False or port not in (name + " " + str(dev.get("active_port", ""))).lower():
        raise RuntimeError("Internal audio route is muted or unavailable")
    return name


def default_endpoint(kind):
    name = sp.check_output(["pactl", "get-default-" + kind], text=True, timeout=5).strip()
    devices = json.loads(sp.check_output(["pactl", "-f", "json", "list", kind+"s"], timeout=5))
    return endpoint(kind, name, devices)


def record(pipe, source):
    if pipe:
        args = ["parecord", "--device="+source, "--raw", "--rate=48000", "--channels=1", "--format=s16le",
                "--latency-msec=50", "--process-time-msec=10"]
        # Limit the recording wall time even if the source becomes silent.
        try:
            result = sp.run(args, stdin=sp.DEVNULL, stdout=sp.PIPE, timeout=2, check=True)
        except sp.TimeoutExpired as exc:
            return (exc.stdout or b"")[:RATE * 4]
        return result.stdout[:RATE * 4]
    return sp.run(["arecord", "-q", "-D", "hw:0,1", "-t", "raw", "-r", "48000", "-c", "1",
                   "-f", "S16_LE", "-d", "2"], stdin=sp.DEVNULL, stdout=sp.PIPE,
                  check=True, timeout=5).stdout


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--local-mic", action="store_true", required=True,
                        help="Allow a two-second, memory-only microphone measurement")
    parser.add_argument("--alsa", action="store_true", help="Use already configured hw:0 directly")
    args = parser.parse_args()
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    if sys.byteorder != "little":
        sys.exit("This test requires a little-endian machine")
    if args.alsa:
        model = Path("/sys/class/sound/card0/device/of_node/model")
        if not model.exists() or model.read_bytes().rstrip(b"\0") != b"Xiaomi-Redmi-K30-5G":
            sys.exit("Unexpected card 0. No sound played or recorded.")
        source = sink = None
    else:
        source = default_endpoint("source")
        sink = default_endpoint("sink")
    tone = tones()
    playback = (["aplay", "-q", "-D", "hw:0,0", "-t", "raw", "-r", "48000", "-c", "2", "-f", "S16_LE"]
                if args.alsa else ["paplay", "--device="+sink, "--raw", "--rate=48000", "--channels=2",
                                   "--format=s16le", "--latency-msec=50", "--process-time-msec=10",
                                   "--volume=32768"])
    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        capture = executor.submit(record, not args.alsa, source)
        time.sleep(.45)
        if capture.done():
            capture.result()
            sys.exit("Capture ended before playback")
        sp.run(playback, input=tone, check=True, timeout=4)
        samples = capture.result(timeout=5)
        print("Local microphone frames:", len(samples)//2)
        if not evaluate(samples):
            sys.exit("No reliable two-tone response")
        print("Both generated tones detected in sequence")


if __name__ == "__main__":
    main()
