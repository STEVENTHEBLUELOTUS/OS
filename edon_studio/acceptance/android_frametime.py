"""Android frame-time and memory capture over adb (standard library only).

Usage (from edon_studio/, with the phone or tablet connected and USB debugging enabled):
    python3 acceptance/android_frametime.py --package com.example.edon --seconds 60 \
        --out build/acceptance/android

Flow: checks the device, resets gfxinfo counters, waits for --seconds while you run the scene
on the device, then records per-frame timings (dumpsys gfxinfo framestats) and memory
(dumpsys meminfo). Writes frames.csv, summary.json and the raw dumps into --out.

Frame time is FrameCompleted - IntendedVsync, converted to milliseconds. A frame is janky
when that exceeds --jank-ms (default 16.7, one 60 Hz refresh). Numbers come from the device
only when a real device is attached; nothing is estimated.
"""

import argparse
import csv
import json
import math
import os
import re
import subprocess
import sys
import time

SCHEMA = "edon.acceptance.android.1"
PROFILE_MARK = "---PROFILEDATA---"


def adb(args, serial=None, check=True):
    cmd = ["adb"] + (["-s", serial] if serial else []) + args
    proc = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    if check and proc.returncode != 0:
        raise RuntimeError("adb %s failed: %s" % (" ".join(args), proc.stderr.strip()))
    return proc.stdout


def pick_device(serial):
    lines = adb(["devices"]).splitlines()[1:]
    devices = [ln.split()[0] for ln in lines if ln.strip() and ln.split()[1:2] == ["device"]]
    if serial:
        if serial not in devices:
            raise RuntimeError("device %s not connected in state 'device'" % serial)
        return serial
    if len(devices) != 1:
        raise RuntimeError("need exactly one attached device, found %d: %s" % (len(devices), devices))
    return devices[0]


def parse_framestats(text):
    """Return a list of frame dicts from `dumpsys gfxinfo <pkg> framestats` output.

    The columns are read from the header line, so the parser does not depend on column order.
    Only rows whose Flags column is 0 and whose FrameCompleted is set are kept."""
    lines = text.splitlines()
    try:
        start = lines.index(PROFILE_MARK)
    except ValueError:
        return []
    body = []
    for ln in lines[start + 1:]:
        if ln.strip() == PROFILE_MARK:
            break
        if ln.strip():
            body.append(ln.strip().rstrip(","))
    if len(body) < 2:
        return []
    header = [h.strip() for h in body[0].split(",")]
    if "IntendedVsync" not in header or "FrameCompleted" not in header:
        raise ValueError("framestats header has no IntendedVsync/FrameCompleted columns")
    i_vs = header.index("IntendedVsync")
    i_done = header.index("FrameCompleted")
    i_flags = header.index("Flags") if "Flags" in header else None
    frames = []
    for row in body[1:]:
        cells = row.split(",")
        if len(cells) <= max(i_vs, i_done, i_flags if i_flags is not None else 0):
            continue
        try:
            vs = int(cells[i_vs])
            done = int(cells[i_done])
            flags = int(cells[i_flags]) if i_flags is not None else 0
        except ValueError:
            continue
        if flags != 0 or vs <= 0 or done <= vs:
            continue
        frames.append({"intended_vsync_ns": vs, "frame_completed_ns": done,
                       "frame_ms": (done - vs) / 1e6})
    return frames


def percentile(sorted_vals, p):
    if not sorted_vals:
        return None
    k = (len(sorted_vals) - 1) * p / 100.0
    lo, hi = int(math.floor(k)), int(math.ceil(k))
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (k - lo)


def summarize(frames, jank_ms):
    times = sorted(f["frame_ms"] for f in frames)
    janky = sum(1 for t in times if t > jank_ms)
    return {
        "frames": len(times),
        "p50_ms": percentile(times, 50),
        "p90_ms": percentile(times, 90),
        "p95_ms": percentile(times, 95),
        "p99_ms": percentile(times, 99),
        "max_ms": times[-1] if times else None,
        "jank_threshold_ms": jank_ms,
        "janky_frames": janky,
        "janky_percent": (100.0 * janky / len(times)) if times else None,
    }


def parse_meminfo_total_pss_kb(text):
    m = re.search(r"TOTAL(?: PSS)?:\s+(\d+)", text)
    return int(m.group(1)) if m else None


def device_props(serial):
    def prop(name):
        return adb(["shell", "getprop", name], serial=serial, check=False).strip() or None
    return {
        "model": prop("ro.product.model"),
        "android": prop("ro.build.version.release"),
        "sdk": prop("ro.build.version.sdk"),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--package", required=True)
    ap.add_argument("--seconds", type=int, default=60)
    ap.add_argument("--serial", default=None)
    ap.add_argument("--jank-ms", type=float, default=16.7)
    ap.add_argument("--out", default="build/acceptance/android")
    args = ap.parse_args(argv)

    os.makedirs(args.out, exist_ok=True)
    serial = pick_device(args.serial)
    props = device_props(serial)
    adb(["shell", "dumpsys", "gfxinfo", args.package, "reset"], serial=serial)
    print("Counters reset on %s. Run the scene on the device for %d s..." % (serial, args.seconds))
    time.sleep(args.seconds)

    framestats = adb(["shell", "dumpsys", "gfxinfo", args.package, "framestats"], serial=serial)
    meminfo = adb(["shell", "dumpsys", "meminfo", args.package], serial=serial, check=False)
    with open(os.path.join(args.out, "gfxinfo_framestats.txt"), "w", encoding="utf-8") as fh:
        fh.write(framestats)
    with open(os.path.join(args.out, "meminfo.txt"), "w", encoding="utf-8") as fh:
        fh.write(meminfo)

    frames = parse_framestats(framestats)
    with open(os.path.join(args.out, "frames.csv"), "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["index", "frame_ms"])
        for i, f in enumerate(frames):
            w.writerow([i, "%.3f" % f["frame_ms"]])

    summary = {
        "schema": SCHEMA,
        "serial": serial,
        "package": args.package,
        "device": props,
        "seconds_recorded": args.seconds,
        "frame_summary": summarize(frames, args.jank_ms),
        "measurement_scope": "Android gfxinfo window timing; not proof of Godot GPU/render frame time. Correlate with engine probe and thermal capture.",
        "device_certified": False,
        "total_pss_kb": parse_meminfo_total_pss_kb(meminfo),
    }
    if not frames:
        summary["note"] = "no framestats rows: the app may not have drawn frames, or the package name is wrong"
    with open(os.path.join(args.out, "summary.json"), "w", encoding="utf-8") as fh:
        json.dump(summary, fh, indent=1)
    print(json.dumps(summary["frame_summary"], indent=1))
    print("total PSS kB:", summary["total_pss_kb"], "| wrote", args.out)
    return 0 if frames else 1


if __name__ == "__main__":
    sys.exit(main())
