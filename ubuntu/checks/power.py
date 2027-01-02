#!/usr/bin/python3 -I
"""Read-only PM7250B observations for the picasso boot223 driver."""
import argparse
from collections import Counter
import json
from pathlib import Path
import statistics
import time

BAT = Path("/sys/class/power_supply/pm7250b-battery")
KERNELS = ("7.3.5-00001-gfdb38e3cdc12-dirty", "7.3.5-picasso-r3")
STATES = ("Unknown", "Charging", "Discharging", "Not charging", "Full")


def sample(battery=BAT):
    fields = {key: (battery/key).read_text().strip()
              for key in ("type", "present", "status", "voltage_now", "current_now", "capacity")}
    if fields["type"] != "Battery" or fields["present"] != "1" or fields["status"] not in STATES:
        raise ValueError("Missing battery or unrecognised PM7250B state")
    uv, ua, pct = (int(fields[key]) for key in ("voltage_now", "current_now", "capacity"))
    if not (0 <= pct <= 100 and 2000000 <= uv <= 4800000 and abs(ua) <= 15000000):
        raise ValueError("Invalid gauge range")
    return fields["status"], uv, ua, pct


def summarize(samples, seconds):
    """A jump in voltage-derived state of charge is not charging evidence."""
    if not samples:
        raise ValueError("No data")
    states, volts, amps, estimates = zip(*samples)
    n = len(amps)
    # For this driver alone, negative current means current into the pack.
    charging = sum(s == "Charging" and a < -50000 for s, a in zip(states, amps))
    discharge = sum(s == "Discharging" and a > 50000 for s, a in zip(states, amps))
    decision = "inconclusive"
    if n >= 5 and seconds >= 60:
        if charging * 5 >= 4*n and "Discharging" not in states:
            decision = "net_inflow_observed"
        elif discharge * 5 >= 4*n and "Charging" not in states:
            decision = "net_outflow_observed"
        elif all(s == "Full" for s in states):
            decision = "reported_full"
    return dict(samples=n, seconds=round(seconds, 1), states=dict(Counter(states)), result=decision,
                median_current_ua=round(statistics.median(amps)),
                voltage_range_uv=[min(volts), max(volts)], gauge_range_pct=[min(estimates), max(estimates)],
                # The upstream fuel gauge estimates capacity from load-adjusted voltage.
                largest_gauge_step_pct=max([0]+[abs(a-b) for a, b in zip(estimates, estimates[1:])]))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--seconds", type=int, default=90, help="60 to 1800 seconds, no charger writes")
    args = p.parse_args()
    if not 60 <= args.seconds <= 1800:
        p.error("Use 60 to 1800 seconds")
    if (Path("/sys/firmware/devicetree/base/model").read_bytes().rstrip(b"\0") != b"Xiaomi Redmi K30 5G"
            or Path("/sys/devices/soc0/soc_id").read_text().strip() != "400"
            or Path("/proc/sys/kernel/osrelease").read_text().strip() not in KERNELS):
        raise SystemExit("Expected picasso boot223. Gauge sign is driver-specific.")
    start = time.monotonic()
    rows = []
    while True:
        rows.append(sample())
        elapsed = time.monotonic() - start
        if elapsed >= args.seconds:
            break
        time.sleep(min(10, args.seconds - elapsed))
    result = summarize(rows, elapsed)
    print(json.dumps(result, sort_keys=True))
    if result["result"] == "inconclusive":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
