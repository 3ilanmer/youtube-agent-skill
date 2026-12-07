"""Cross-post pack: turn each factory <id>.json into captions for YouTube Shorts, TikTok and
Instagram Reels, plus a posting calendar.

    python platforms.py <dir-with-factory-json> [--start 2026-12-08] [--tz-offset 3]

Writes <id>.platforms.json next to each video and posting_plan.md in the same folder.
Nothing is uploaded or published: this only prepares text for a person to paste or approve.
Only the Python standard library is used, so it runs anywhere.
"""
import argparse, datetime as dt, glob, json, os

HANDLE = "@orbitbliss"

# Local (Istanbul) posting slots, matching research/production_rules.json utc_slots 06/12/16/21.
SLOTS = ["09:00", "15:00", "19:00", "00:00"]

# Post stronger mechanics first (weights from production_rules.json mechanics_priority).
PRIORITY = {"split_overflow": 0.30, "ring_escape": 0.25, "color_war": 0.10, "grow_ball": 0.05,
            "pendulum_wave": 0.0}

# One comment prompt per mechanic: comments are the strongest signal on TikTok and Reels.
ASK = {
    "ring_escape": "Guess how many rings it breaks before it escapes 👇",
    "split_overflow": "Overflow or not? Comment YES or NO before the end 👇",
    "grow_ball": "Guess how big it gets before it stops 👇",
    "color_war": "Pick your color in the comments before it ends 👇",
    "pendulum_wave": "Comment the second they line up again 👇",
}
SUBJECT = {
    "ring_escape": "#ballescape",
    "split_overflow": "#multiplyingballs",
    "grow_ball": "#bouncingball",
    "color_war": "#colorbattle",
    "pendulum_wave": "#pendulumwave",
}


def captions(meta):
    mech, hook = meta["mechanic"], meta["hook"].strip()
    ask = ASK.get(mech, "Comment your guess before the end 👇")
    subject = SUBJECT.get(mech, "#simulation")
    # TikTok: short caption, 4-5 tags, no #shorts (it marks the clip as a YouTube re-upload).
    tiktok_tags = ["#satisfying", "#oddlysatisfying", subject, "#physics", "#asmr"]
    # Instagram allows at most 5 hashtags per post, so keep exactly 5.
    ig_tags = ["#satisfying", "#oddlysatisfying", subject, "#physicssimulation", "#reels"]
    return {
        "id": meta["id"],
        "file": meta["file"],
        "duration_s": meta.get("duration_s"),
        "youtube_shorts": {
            "title": meta["title"],
            "description": meta["description"],
        },
        "tiktok": {
            "caption": f"{hook} 😳\n{ask}\n\n" + " ".join(tiktok_tags),
            "settings": "Sound on. Allow Duet/Stitch. Add the original sound name: Orbit Bliss.",
        },
        "instagram_reels": {
            "caption": (f"{hook} 😳\n\n{ask}\n\nOriginal physics simulation, sound on 🔊 "
                        f"Follow {HANDLE} for a new one every day.\n\n" + " ".join(ig_tags)),
            "settings": "Share to feed: on. Cover: frame ~1s in (counter visible). Trial reel: off.",
        },
    }


def schedule(metas, start, tz_offset):
    """Order by mechanic priority, then fill the 4 daily slots from `start`."""
    order = sorted(metas, key=lambda m: (-PRIORITY.get(m["mechanic"], 0.1), m["id"]))
    tz = dt.timezone(dt.timedelta(hours=tz_offset))
    plan, day, i = [], start, 0
    for m in order:
        hh, mm = map(int, SLOTS[i % len(SLOTS)].split(":"))
        d = day + dt.timedelta(days=1) if SLOTS[i % len(SLOTS)] == "00:00" else day
        plan.append((dt.datetime(d.year, d.month, d.day, hh, mm, tzinfo=tz), m))
        i += 1
        if i % len(SLOTS) == 0:
            day += dt.timedelta(days=1)
    return plan


def plan_markdown(plan):
    out = ["# Posting plan (YouTube Shorts + TikTok + Instagram Reels)", "",
           "Same video, same time, on all three. Times are Istanbul (UTC+3).", "",
           "| When | Video | Length | YouTube | TikTok | Reels |",
           "|---|---|---|---|---|---|"]
    for when, m in plan:
        out.append(f"| {when:%a %d %b %H:%M} | {m['file']} | {m.get('duration_s', '?')}s | ☐ | ☐ | ☐ |")
    out += ["", "## Every upload", "",
            "1. Upload the .mp4 as is (1080x1920). Do not download from one app and re-upload: "
            "watermarks from another platform get the post buried.",
            "2. Paste the caption for that platform from the matching .platforms.json.",
            "3. Use the app's own cover picker at about 1 second in (counter visible).",
            "4. Reply to the first 5 to 10 comments in the first hour.", ""]
    for when, m in plan:
        c = captions(m)
        out += [f"## {when:%a %d %b %H:%M} · {m['file']}", "",
                "**YouTube Shorts title**", "", "```", c["youtube_shorts"]["title"], "```", "",
                "**TikTok caption**", "", "```", c["tiktok"]["caption"], "```", "",
                "**Instagram Reels caption**", "", "```", c["instagram_reels"]["caption"], "```", ""]
    return "\n".join(out)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("dir")
    ap.add_argument("--start", default=None, help="first posting day, YYYY-MM-DD (default tomorrow)")
    ap.add_argument("--tz-offset", type=int, default=3)
    a = ap.parse_args()
    metas = []
    for p in sorted(glob.glob(os.path.join(a.dir, "*.json"))):
        if p.endswith(".platforms.json"):
            continue
        with open(p) as f:
            m = json.load(f)
        if "mechanic" in m and "hook" in m:
            metas.append(m)
    for m in metas:
        with open(os.path.join(a.dir, m["id"] + ".platforms.json"), "w") as f:
            json.dump(captions(m), f, indent=2, ensure_ascii=False)
    start = (dt.date.fromisoformat(a.start) if a.start
             else dt.date.today() + dt.timedelta(days=1))
    with open(os.path.join(a.dir, "posting_plan.md"), "w") as f:
        f.write(plan_markdown(schedule(metas, start, a.tz_offset)))
    print(f"{len(metas)} videos -> platforms.json + posting_plan.md in {a.dir}")


if __name__ == "__main__":
    main()
