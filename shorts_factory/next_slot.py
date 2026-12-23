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
import re
import sys

RULES_PATH = os.environ.get("SHORTS_RULES", "/mnt/project-files/research/production_rules.json")
DEFAULT_SLOTS = ["06:00", "12:00", "16:00", "21:00"]
LEAD = dt.timedelta(minutes=20)  # a slot closer than this is too late to fill

# Comment prompt per mechanic, matched to what the video asks. The scheduler posts the TikTok
# caption as is and uses its second line as the Instagram comment question.
ASK = {
    "ring_tunnel": "Guess how many rings before it escapes 👇",
    "ring_escape": "Guess how many rings before it escapes 👇",
    "split_shape": "Guess the shape before it's full 👇",
    "split_overflow": "Overflow or not? Comment YES or NO before the end 👇",
    "saw_cut": "Guess the final piece count 👇",
    "cut_crush": "Guess the final piece count 👇",
    "giant_ball": "Escape or stuck? Comment before the end 👇",
    "giant_escape": "Escape or stuck? Comment before the end 👇",
    "grow_ball": "Guess how big it gets 👇",
    "shape_fill": "Guess the final count before it's full 👇",
    "block_breaker": "Guess how many blocks it breaks 👇",
    "color_war": "Pick your color in the comments 👇",
    "orbit_duel": "Comment your color before the end 👇",
    "core_race": "Pick your color before it ends 👇",
    "marble_race": "Which color wins? Comment before the end 👇",
    "core_dive": "Will it reach the center? Comment YES or NO 👇",
    "pendulum_wave": "Comment the second they line up again 👇",
    "gear_grind": "Guess how many balls it crushes 👇",
    "string_cut": "Guess how many strings the last bounce cuts 👇",
}
SONG_ASK = "Name the song in the comments 👇"
SUBJECT = {
    "ring_tunnel": "#ballescape", "ring_escape": "#ballescape", "giant_escape": "#ballescape",
    "core_dive": "#ballescape", "split_shape": "#multiplyingballs", "split_overflow": "#multiplyingballs",
    "saw_cut": "#satisfyingcut", "cut_crush": "#satisfyingcut", "giant_ball": "#bouncingball",
    "grow_ball": "#bouncingball", "color_war": "#colorbattle", "orbit_duel": "#colorbattle",
    "core_race": "#ballrace", "marble_race": "#marblerace", "gear_grind": "#multiplyingballs",
    "string_cut": "#satisfyingcut",
}
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2190-\u21FF\u2300-\u27BF\u2B00-\u2BFF\uFE0F\u200D]")


def tiktok_caption(meta):
    """Hook line, a comment prompt that matches the video, then 5 hashtags (no #shorts)."""
    title = meta.get("title", "")
    hook = meta.get("hook") or re.sub(r"\s*\(.*?\)", "", title.split(" #")[0])
    hook = re.sub(r"\s+", " ", EMOJI_RE.sub("", hook)).strip()
    mech = meta.get("mechanic", "")
    ask = SONG_ASK if title.startswith("Guess the song") else ASK.get(mech, "Comment your guess before the end 👇")
    tags = ["#satisfying", "#oddlysatisfying", SUBJECT.get(mech, "#simulation"), "#physics"]
    if meta.get("winter"):
        tags.append("#christmas")
    return f"{hook}\n{ask}\n\n" + " ".join(tags)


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
                 "tiktok_caption": tiktok_caption(meta),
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
