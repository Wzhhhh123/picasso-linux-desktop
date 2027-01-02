#!/usr/bin/python3 -I
"""Count usable Linux RAM and visible System RAM ranges, never read physical memory."""
import json
from pathlib import Path
import re
import sys

MIB, GIB = 1 << 20, 1 << 30


def count_online(cpus):
    online = set()
    for span in cpus.strip().split(","):
        if not re.fullmatch(r"\d(-\d)?", span):
            raise ValueError("Unexpected CPU range")
        low, high = int(span[0]), int(span[-1])
        if not 0 <= low <= high < 8 or any(i in online for i in range(low, high+1)):
            raise ValueError("Unexpected CPU range")
        online.update(range(low, high+1))
    return len(online)


def total_bytes(meminfo):
    match = re.findall(r"^MemTotal:\s+(\d+) kB$", meminfo, re.M)
    if len(match) != 1 or not 0 < int(match[0]) <= 8192*1024:
        raise ValueError("Unexpected MemTotal on picasso")
    return int(match[0]) * 1024


def banks(iomem):
    spans = []
    for row in iomem.splitlines():
        if not row.rstrip().endswith(": System RAM") or row.startswith((" ", "\t")):
            continue
        match = re.fullmatch(r"([0-9a-fA-F]{1,16})-([0-9a-fA-F]{1,16})\s*:\s*System RAM", row.rstrip())
        if not match:
            raise ValueError("Unrecognised RAM range")
        begin, last = (int(x, 16) for x in match.groups())
        if begin == last == 0:
            return None  # Redacted by the kernel, not an empty memory area.
        if (begin > last or begin % 4096 or (last+1) % 4096 or
                spans and spans[-1][1] > begin):
            raise ValueError("Invalid RAM range")
        spans.append((begin, last+1))
    if not spans:
        return None
    area = sum(end-begin for begin, end in spans)
    if area > 8*GIB:
        raise ValueError("Unexpected RAM area")
    high = sum(max(0, end-max(begin,4*GIB)) for begin, end in spans)
    return {"ranges": len(spans), "system_ram_mib": area//MIB, "above_4g_address_mib": high//MIB}


def summary(meminfo, online, iomem):
    total = total_bytes(meminfo)
    regions = banks(iomem)
    return {"online_cpus": count_online(online), "mem_total_mib": total//MIB,
            "linux_sees_more_than_6gib": total > 6*GIB, "physical_ranges": regions,
            "installed_capacity_inferred": False}


def main():
    if (Path("/sys/firmware/devicetree/base/model").read_bytes().rstrip(b"\0") != b"Xiaomi Redmi K30 5G"
            or Path("/sys/devices/soc0/soc_id").read_text().strip() != "400"):
        sys.exit("Expected picasso")
    try:
        regions = Path("/proc/iomem").read_text()
    except PermissionError:
        regions = ""
    report = summary(Path("/proc/meminfo").read_text(), Path("/sys/devices/system/cpu/online").read_text(),
                     regions)
    print(json.dumps(report, sort_keys=True))
    if (report["online_cpus"] != 8 or not report["linux_sees_more_than_6gib"] or
            not (report["physical_ranges"] or {}).get("above_4g_address_mib")):
        sys.exit(2)   # Inconclusive, not a diagnosis of RAM capacity.


if __name__ == "__main__":
    main()
