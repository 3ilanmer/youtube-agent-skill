"""Find the earliest upcoming posting slot with no video, or record a video in a slot.

    python3 next_slot.py ROOT                       -> prints e.g. 2026-12-09T12:00:00Z
    python3 next_slot.py ROOT --until 2026-12-09    -> the same, or an empty line when every
                                                       slot up to and including that UTC date is taken
    python3 next_slot.py ROOT --record SLOT META    -> adds META's video to ROOT/<day>/schedule.json

A day counts as covered for a slot when its schedule.json lists that slot, or, for folders
written without a schedule.json, when it already holds as many .mp4 files as earlier slots.
"""
from __future__ import annotations

import argparse
import datetime as dt
import glob
import json
import os
import sys

RULES_PATH = os.environ.get("SHORTS_RULES", "/mnt/project-files/research/production_rules.json")
DEFAULT_SLOTS = ["06:00", "12:00", "16:00", "21:00"]
LEAD = dt.timedelta(minutes=20)  # a slot closer than this is too late to fill


def slots():
    try:
        with open(RULES_PATH) as f:
            return json.load(f)["posting"]["utc_slots"]
    except (OSError, ValueError, KeyError):
        return DEFAULT_SLOTS


def taken(root, day):
    folder = os.path.join(root, day)
    sched = os.path.join(folder, "schedule.json")
    if os.path.exists(sched):
        try:
            with open(sched) as f:
                return {row["slot_utc"] for row in json.load(f)}
        except (ValueError, KeyError, TypeError):
            pass  # someone else's format: fall back to counting videos
    n = len(glob.glob(os.path.join(folder, "*.mp4")))
    return {f"{day}T{s}:00Z" for s in slots()[:n]}


def next_slot(root, now=None, until=None):
    """Earliest upcoming slot with no video. With until (a UTC date, YYYY-MM-DD, inclusive),
    None once every slot up to that date is taken, so stock never runs past it."""
    now = now or dt.datetime.now(dt.timezone.utc)
    day = now.date()
    last = dt.date.fromisoformat(until) if until else None
    for _ in range(400):
        if last and day > last:
            return None
        d = day.isoformat()
        used = taken(root, d)
        for s in slots():
            stamp = f"{d}T{s}:00Z"
            at = dt.datetime.fromisoformat(stamp.replace("Z", "+00:00"))
            if at - LEAD > now and stamp not in used:
                return stamp
        day += dt.timedelta(days=1)
    raise RuntimeError("no free slot in the next 400 days")


def record(root, slot, meta_path):
    with open(meta_path) as f:
        meta = json.load(f)
    day = slot.split("T")[0]
    sched = os.path.join(root, day, "schedule.json")
    rows = []
    if os.path.exists(sched):
        with open(sched) as f:
            rows = json.load(f)
    local = dt.datetime.fromisoformat(slot.replace("Z", "+00:00")) + dt.timedelta(hours=3)
    rows.append({"slot_utc": slot, "slot_istanbul": local.strftime("%H:%M"), "file": meta["file"],
                 "title": meta["title"], "description": meta["description"],
                 "duration_s": meta["duration_s"], "mechanic": meta["mechanic"]})
    rows.sort(key=lambda r: r["slot_utc"])
    with open(sched, "w") as f:
        json.dump(rows, f, indent=2, ensure_ascii=False)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Pick or record a posting slot.")
    ap.add_argument("root")
    ap.add_argument("--until", metavar="YYYY-MM-DD", help="last UTC date that may be filled")
    ap.add_argument("--record", nargs=2, metavar=("SLOT", "META"))
    a = ap.parse_args()
    if a.record:
        record(a.root, *a.record)
    else:
        print(next_slot(a.root, until=a.until) or "")
