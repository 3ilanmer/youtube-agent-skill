"""Generate original, non-repeating satisfying-physics Shorts for Orbit Bliss.

    python3 factory.py --count 1 --out ./out

Production rules (length, mechanic weights, title templates, hashtags, season)
come from the research file at $SHORTS_RULES, default
/mnt/project-files/research/production_rules.json, with built-in fallbacks.
Every video gets a fresh concept checked against the log ($SHORTS_LOG) so no
signature is ever made twice. Each run writes <id>.mp4 plus <id>.json with a
ready-to-paste title, description and hashtags. Nothing is uploaded anywhere.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
import os
import re
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cairo  # noqa: E402
import qc  # noqa: E402
from engine import (ALL_PALETTES, CX, FPS, INSTRUMENTS, MELODIES, PALETTES, SCALES,  # noqa: E402
                    NEW_YEAR_MELODIES, WINTER_MELODIES, WINTER_PALETTES, YEAR_ROUND_MELODIES, Synth,
                    VideoWriter, background_surface, draw_snow,
                    render_audio,
                    text, wrap_lines, wrap_text)
from mechanics import MECHANICS  # noqa: E402
import extra  # noqa: E402,F401  (registers the plug-in mechanics in extra/ into MECHANICS)
from shapes import SHAPES  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.environ.get("SHORTS_LOG", os.path.join(HERE, "log.jsonl"))
RULES_PATH = os.environ.get("SHORTS_RULES", "/mnt/project-files/research/production_rules.json")

BRAND = "Orbit Bliss"
HANDLE = "@orbitbliss"

DEFAULT_RULES = {
    "length": {"target_s": [25, 35], "hard_max_s": 40, "allowed_short_variant_s": [15, 20],
               "mix": {"25-35s": 0.3, "12-20s": 0.7}},
    "title": {"max_words_excl_hashtags": 8, "emoji": 1,
              "hashtags": {"count": [2, 3],
                           "pool": ["#satisfying", "#oddlysatisfying", "#physics", "#simulation", "#shorts"]},
              "templates": []},
    "mechanics_priority": [
        {"mechanic": "split_multiply_into_shape", "weight": 0.22},
        {"mechanic": "ring_escape_big_count", "weight": 0.18},
        {"mechanic": "giant_ball_escape / stuck", "weight": 0.12},
        {"mechanic": "crush_cut_saw", "weight": 0.12},
        {"mechanic": "spiral_reach_center", "weight": 0.12},
        {"mechanic": "pick_a_side_battle", "weight": 0.10},
        {"mechanic": "marble_race", "weight": 0.08},
        {"mechanic": "gear_crusher_multiply", "weight": 0.08},
        {"mechanic": "color_war", "weight": 0.06},
        {"mechanic": "string_cut_multiply", "weight": 0.08},
        {"mechanic": "grow_ball", "weight": 0.0},
        {"mechanic": "pendulum_wave", "weight": 0.0},
    ],
    "seasonal": "",
}

# research names -> our mechanics
RULE_MECH = {
    "split_multiply_into_shape": "split_shape",
    "ring_escape_big_count": "ring_tunnel",
    "giant_ball_escape / stuck": "giant_ball",
    "crush_cut_saw": "saw_cut",
    "color_war": "color_war",
    "grow_ball": "grow_ball",
    "pendulum_wave": "pendulum_wave",
}

# Title templates per mechanic. Research templates are routed here by keyword;
# these are fallbacks and additions that follow the same rules.
OWN_TEMPLATES = {
    "split_shape": ["Multiplying balls inside a {EMOJI_SHAPE} (Wait for the reveal!)", "1 ball became {N} 😳"],
    "ring_tunnel": ["Can the Ball Escape All {N} Rings? 😳", "Guess before it escapes 👇"],
    "giant_ball": ["Can the giant ball escape? 🤯", "Will it get stuck? 🤔",
                   "Every bounce it grows. Can it break out? 😳"],
    "saw_cut": ["Can the saw make {N} pieces? 😳", "Cutting a ball into {N} pieces 😳"],
    "color_war": ["Which color survives? Pick one 👇"],
    "grow_ball": ["Can it fill the circle in {N} bounces? 🤔"],
    "pendulum_wave": ["Will all {N} balls line up again? 🤔"],
}
SONG_TEMPLATE = "Guess the song 🎵 One note per bounce"
MELODY_OK = {"ring_tunnel", "giant_ball", "grow_ball"}  # sparse, countable bounces
EMOJI_RE = re.compile("[\U0001F300-\U0001FAFF☀-➿⭐❤]️?")


def load_rules():
    try:
        with open(RULES_PATH) as f:
            r = json.load(f)
    except (OSError, ValueError):
        return DEFAULT_RULES
    merged = dict(DEFAULT_RULES)
    merged.update({k: v for k, v in r.items() if v})
    return merged


def templates_for(mech, rules):
    keys = {"ring_tunnel": ("Rings", "Guess before it escapes"),
            "giant_ball": ("giant", "stuck", "grows"),
            "split_shape": ("Multiplying", "became"),
            "color_war": ("color",)}
    found = [t for t in rules["title"].get("templates", [])
             if any(k.lower() in t.lower() for k in keys.get(mech, ()))]
    found = [t for t in found if len(EMOJI_RE.findall(t)) == 1 or "{EMOJI_SHAPE}" in t]
    own = list(getattr(MECHANICS.get(mech), "title_templates", None) or OWN_TEMPLATES.get(mech, []))
    return list(dict.fromkeys(found + own))


def title_words(title):
    core = EMOJI_RE.sub("", title.split(" #")[0])
    return [w for w in core.split() if re.search(r"[A-Za-z0-9]", w)]


def check_title(title, rules):
    """Raise if a title breaks the research rules (word count, one emoji, 2-3 hashtags, length)."""
    tr = rules["title"]
    words = title_words(title)
    emojis = EMOJI_RE.findall(title)
    tags = re.findall(r"#\w+", title)
    lo, hi = tr["hashtags"]["count"]
    problems = []
    if len(words) > tr["max_words_excl_hashtags"]:
        problems.append(f"{len(words)} words")
    if len(emojis) != tr["emoji"]:
        problems.append(f"{len(emojis)} emoji")
    if not lo <= len(tags) <= hi:
        problems.append(f"{len(tags)} hashtags")
    if len(title) > 100:
        problems.append("over 100 chars")
    if problems:
        raise ValueError(f"title rule broken ({', '.join(problems)}): {title}")


def load_log():
    if not os.path.exists(LOG):
        return []
    with open(LOG) as f:
        return [json.loads(line) for line in f if line.strip()]


def pick_length(rng, rules):
    """Pick main or short variant; return the window for the action before the payoff tail."""
    L = rules["length"]
    short = rng.random() < L["mix"].get("12-20s", 0.3)
    lo, hi = L["allowed_short_variant_s"] if short else L["target_s"]
    hi = min(hi, L["hard_max_s"])
    return ("short" if short else "main"), (lo - 2.0, hi - 2.6)


def category(mech):
    """Research category of a mechanic: built-ins via RULE_MECH, plug-ins via `rule_category`."""
    cls = MECHANICS[mech]
    if getattr(cls, "rule_category", None):
        return cls.rule_category
    return next((k for k, v in RULE_MECH.items() if v == mech), None)


def mech_weights(rules, history, today=None):
    """Weight per mechanic. A research category's weight is split evenly between every mechanic
    in it, so a plug-in that declares rule_category = "crush_cut_saw" shares saw_cut's 15%.
    rules["mechanic_boost"] = {"mechanics": [...], "factor": 2.0, "until": "YYYY-MM-DD"} multiplies
    those mechanics' weights up to and including that UTC date, e.g. to show new mechanics sooner
    while the feedback run has no data on them yet."""
    w = {}
    for row in rules["mechanics_priority"]:
        members = [m for m in MECHANICS if category(m) == row["mechanic"]]
        for m in members:
            w[m] = float(row.get("weight", 0)) / len(members)
    boost = rules.get("mechanic_boost") or {}
    today = today or dt.datetime.now(dt.timezone.utc).date().isoformat()
    if boost and today <= str(boost.get("until", "9999-12-31")):
        for m in boost.get("mechanics", []):
            if m in w:
                w[m] *= float(boost.get("factor", 1.0))
    # never two of a kind in a row: the last video's whole research category sits out once, so a
    # giant_escape never follows a giant_ball (same picture, a ball outgrowing its ring)
    last = history[-1]["mechanic"] if history else None
    if last in MECHANICS:
        cat = category(last)
        same = [k for k in w if k == last or (cat is not None and category(k) == cat)]
        if sum(v for k, v in w.items() if k not in same) > 0:
            for k in same:
                w[k] = 0.0
    return w


MAX_KIND_A_DAY = 2  # songs share a few melody mechanics; nothing else repeats within a day


def kind(mech):
    """What a viewer sees as the same video: the research category, or the mechanic itself."""
    return category(mech) or mech


def videos_per_day(rules):
    """Posting slots a day (rules["posting"]["utc_slots"]); next_slot.py falls back to four."""
    return len((rules.get("posting") or {}).get("utc_slots") or ()) or 4


def melody_of(row):
    """The tune a logged video played. Log rows keep it as the fifth field of the signature
    (mechanic|palette|instrument|scale|melody|...); rows from before melodies have none."""
    tune = (row.get("music") or {}).get("melody")
    if tune:
        return tune
    parts = str(row.get("signature", "")).split("|")
    return parts[4] if len(parts) > 4 and parts[4] in MELODIES else None


def palette_of(row):
    """The palette a logged video used: the second field of its signature."""
    parts = str(row.get("signature", "")).split("|")
    return parts[1] if len(parts) > 1 and parts[1] in ALL_PALETTES else None


def is_song(row):
    """Whether a logged video (or a concept's template) is a 'Guess the song'."""
    return str(row.get("title", "")).split(" #")[0] == SONG_TEMPLATE


def next_song_no(history):
    """The number the next 'Guess the song' shows ("SONG 65"): one more than the last numbered
    song in the log, which itself starts from the count of songs made before numbering."""
    last = max((int(h.get("song_no") or 0) for h in history), default=0)
    return max(last, sum(is_song(h) for h in history)) + 1


def song_due(draw, share, today):
    """Whether this video is a 'Guess the song': the draw against the share decides, except that a
    day of posting slots stays near share x slots songs. Once the videos before this one in the day
    are a song behind, this one is a song; once they are a song ahead, it is not. So every day of
    six slots at a 0.55 share gets two to four songs instead of anywhere from none to six."""
    had = sum(is_song(h) for h in today)
    expected = share * len(today)
    if had <= expected - 1:
        return True
    if had >= expected + 1:
        return False
    return draw < share


def song_share(rules):
    """rules["song"]["share"]: the share of videos made as 'Guess the song' (one note of a
    public-domain melody per bounce, on a mechanic in MELODY_OK). 0 or absent: left to chance."""
    try:
        return max(0.0, min(1.0, float((rules.get("song") or {}).get("share", 0) or 0)))
    except (TypeError, ValueError, AttributeError):
        return 0.0


LAST_CAROL_DAY = 25  # December: videos posted after Christmas Day drop the carols and winter skins


def tunes_for(day, winter):
    """The melodies a video posted on this day may play: carols only with the winter look,
    Auld Lang Syne only from Dec 29 to Jan 1, the year-round tunes otherwise."""
    if winter:
        return WINTER_MELODIES
    new_year = (day.month, day.day) in {(12, 29), (12, 30), (12, 31), (1, 1)}
    return YEAR_ROUND_MELODIES + (NEW_YEAR_MELODIES if new_year else [])


def sample_concept(rng, history, rules, force=None, month=None, song=False, day=None):
    """day: the date the video is posted (default today); month alone means the first of it."""
    used = {h["signature"] for h in history}
    recent_titles = {h.get("title", "").split(" #")[0] for h in history[-12:]}
    today_utc = dt.datetime.now(dt.timezone.utc).date()
    day = day or (dt.date(today_utc.year, month, 1) if month else today_utc)
    seasonal = day.month == 12 and day.day <= LAST_CAROL_DAY and "december" in str(rules.get("seasonal", "")).lower()
    share = song_share(rules)
    if song and force and force not in MELODY_OK:
        raise ValueError(f"--song needs a melody mechanic {sorted(MELODY_OK)}, not {force}")
    # "today" is the videos before this one in a day of posting slots
    earlier = videos_per_day(rules) - 1
    today = history[-earlier:] if earlier > 0 else []
    want_song = song or (bool(share) and not force and song_due(rng.random(), share, today))
    kinds_today = collections.Counter(kind(h["mechanic"]) for h in today if h.get("mechanic") in MECHANICS)
    tunes_today = {melody_of(h) for h in today} - {None}
    pals_today = collections.Counter(palette_of(h) for h in today)
    looks_today = {(h.get("mechanic"), palette_of(h)) for h in today}
    heard = {}  # tune -> where it last played in the log, so tunes also take turns across days
    for i, h in enumerate(history):
        tune = melody_of(h)
        if tune:
            heard[tune] = i
    for _ in range(800):
        if force:
            mech = force
        else:
            w = mech_weights(rules, history)
            names = [k for k, v in w.items() if v > 0]
            if want_song:
                # song videos take turns between the melody mechanics and no kind shows up more
                # than twice a day; with no melody mechanic left this video is not a song
                melodic = [k for k in names if k in MELODY_OK]
                roomy = [k for k in melodic if kinds_today[kind(k)] < MAX_KIND_A_DAY]
                melodic = roomy or (melodic if song else [])  # --song still gets its song
                last_song = next((h["mechanic"] for h in reversed(history) if is_song(h)), None)
                if len(melodic) > 1 and last_song in melodic:
                    melodic.remove(last_song)
                want_song = bool(melodic)
                names = melodic or names
            if not want_song:
                # outside songs a kind runs once a day: what today's earlier videos showed sits
                # out while anything else is left
                names = [k for k in names if not kinds_today[kind(k)]] or names
            wt = np.array([w[k] for k in names])
            mech = names[rng.choice(len(names), p=wt / wt.sum())]
        variant, window = pick_length(rng, rules)
        winter = seasonal and (song or rng.random() < 0.6)  # forced song batches in December: carols
        # a mechanic never repeats its palette in a day, and the day's palettes spread out
        pals = list(WINTER_PALETTES if winter else PALETTES)
        rank = {p: ((mech, p) in looks_today, pals_today[p]) for p in pals}
        pal = str(rng.choice([p for p in pals if rank[p] == min(rank.values())]))
        music = {"root": int(rng.integers(55, 67)), "scale": str(rng.choice(list(SCALES))),
                 "instrument": str(rng.choice(INSTRUMENTS)), "melody": None}
        if mech in MELODY_OK and (want_song or rng.random() < (0.5 if winter else 0.2)):
            tunes = tunes_for(day, winter)
            # no tune twice in a day, and the pick is one of the tunes heard longest ago, so
            # tomorrow's songs are not yesterday's (shuffled first: unheard tunes tie)
            fresh = [str(t) for t in rng.permutation([t for t in tunes if t not in tunes_today] or tunes)]
            fresh.sort(key=lambda t: heard.get(t, -1))
            music["melody"] = str(rng.choice(fresh[:max(2, len(fresh) // 2)]))
            music["transpose"] = int(rng.choice([0, 12]))
        short = variant == "short"
        N = None
        cls = MECHANICS[mech]
        if hasattr(cls, "sample_params"):
            # plug-in contract: sample_params(rng, window, short, winter) -> (params, key, N)
            p, key, N = cls.sample_params(rng, window, short, winter)
            key = tuple(key)
        elif mech == "split_shape":
            shapes = [k for k, v in SHAPES.items() if v["winter"] == winter or (not winter and k == "star")]
            p = {"shape": str(rng.choice(shapes)),
                 "target": int(rng.choice([300, 400, 500] if short else [777, 1000, 1200, 1500])),
                 "gravity": float(rng.uniform(500, 1000)), "split_p": 2.0}
            N = p["target"]
            key = (p["shape"], p["target"])
        elif mech == "ring_tunnel":
            rings = int(rng.choice([100, 150, 200, 256] if short else [300, 365, 500, 777, 1000]))
            p = {"rings": rings, "q": float(rng.uniform(1.03, 1.045)), "gap_deg": 70.0,
                 "twist": float(rng.choice([0.02, 0.035, 0.05] if rings >= 365 else [0.05, 0.08, 0.12])),
                 "alternate": bool(rings <= 200 and rng.random() < 0.4),
                 "w0": float(rng.uniform(0.8, 2.0) * rng.choice([-1, 1])),
                 "ball_r": float(rng.uniform(12, 16)), "gravity": float(rng.uniform(900, 1500)),
                 "vmin": float(rng.uniform(950, 1250))}
            N = p["rings"]
            key = (p["rings"], round(p["twist"], 2), p["alternate"])
        elif mech == "giant_ball":
            want = str(rng.choice(["escaped", "stuck"]))
            # an escape needs to stay unlikely for a while, so it starts close to the gap size
            p = {"gap_deg": float(rng.uniform(50, 80)),
                 # the gap edges are real posts that guide a fitting ball out, so an escape run
                 # starts with only a few px to spare (it squeezes out late instead of at once)
                 "fit0": float(rng.uniform(0.955, 0.975) if want == "escaped" else rng.uniform(0.975, 0.99)),
                 "dr": 1.5, "gravity": float(rng.uniform(900, 1500)),
                 "vmin": float(rng.uniform(900, 1200)), "spin": float(rng.uniform(0.5, 1.4) * rng.choice([-1, 1])),
                 "want": want}
            limit = 436.0 * math.sin(math.radians(p["gap_deg"] / 2)) - 11.0
            if want == "escaped":  # reach "too big" only well after the window (~3 bounces/s)
                p["dr"] = (1 - p["fit0"]) * limit / (3.0 * (window[1] + 15.0))
            else:  # reach "too big" in the middle of the window; the tuner fine-tunes it
                p["dr"] = (1 - p["fit0"]) * limit / (3.0 * (window[0] + window[1]) / 2)
            key = (round(p["gap_deg"], -1), round(p["fit0"], 1), p["want"])
        elif mech == "saw_cut":
            p = {"target": int(rng.choice([64, 100, 128] if short else [256, 300, 400, 500])),
                 "saw_r": float(rng.uniform(75, 105)), "saw_spin": float(rng.uniform(4, 9) * rng.choice([-1, 1])),
                 "gravity": float(rng.uniform(850, 1100)), "cut_p": 1.5}
            N = p["target"]
            key = (p["target"], round(p["saw_r"], -1))
        elif mech == "color_war":
            # four teams of three fast balls keep the board moving; a captured ball changes sides
            # (see ColorWar), and big squares (16-20 a side) let a lead grow far enough to see:
            # about half the short wars and two in three long ones end 8+ points clear unpicked
            p = {"cells": 16 if short else int(rng.choice([16, 20])), "teams": 4,
                 "balls_per_team": 3,
                 "speed": float(rng.uniform(1000, 1200) if short else rng.uniform(900, 1100)),
                 "length": int(rng.integers(int(math.ceil(window[0])), int(window[1]) + 1))}
            key = (p["cells"], p["teams"], p["balls_per_team"], p["length"])
        elif mech == "grow_ball":
            p = {"dr": 3.0, "gravity": float(rng.uniform(900, 1800)), "vmin": float(rng.uniform(800, 1200))}
            key = (round(p["gravity"], -2),)
        else:
            p = {"count": int(rng.choice([12, 15, 16, 18, 20, 24])), "length": int(window[1]),
                 "base_cycles": int(rng.integers(14, 30)), "layout": str(rng.choice(["rows", "orbits"]))}
            N = p["count"]
            key = (p["count"], p["layout"], p["base_cycles"])
        sig = "|".join(map(str, (mech, pal, music["instrument"], music["scale"], music["melody"], variant) + key))
        if sig in used:
            continue
        song = bool(music["melody"]) and (want_song or rng.random() < 0.5)
        cands = [SONG_TEMPLATE] if song else templates_for(mech, rules)
        fresh = [c for c in cands if c.split(" #")[0] not in recent_titles] or cands
        numbered = [c for c in fresh if "{N" in c]  # {N} or {N:,}
        if numbered and N is not None and rng.random() < 0.7:  # numbers in titles: 1.33x
            fresh = numbered
        template = str(rng.choice(fresh))
        return {"mechanic": mech, "palette": pal, "music": music, "params": p, "signature": sig,
                "variant": variant, "window": window, "winter": winter, "template": template, "N": N}
    raise RuntimeError("concept space exhausted")


def make_title(concept, rules, rng, mech_obj=None):
    fill = {"N": concept["N"] if concept["N"] is not None else "", "payoff": "reveal"}
    fill.update(concept["params"].get("title_fill", {}))  # plug-ins: team names etc. ({A} or {B}?)
    if concept["mechanic"] == "split_shape":
        fill["EMOJI_SHAPE"] = SHAPES[concept["params"]["shape"]]["emoji"]
    if concept["mechanic"] == "grow_ball" and mech_obj is not None:
        fill["N"] = int(math.ceil(mech_obj.bounces / 10.0) * 10)
    title = concept["template"].format(**fill)
    screen = dict(fill)
    if "EMOJI_SHAPE" in fill:  # on screen the emoji becomes its word ("... inside a tree")
        screen["EMOJI_SHAPE"] = SHAPES[concept["params"]["shape"]]["word"].lower()
    hook = on_screen_hook(concept["template"].format(**screen))
    pool = rules["title"]["hashtags"]["pool"]
    lo, hi = rules["title"]["hashtags"]["count"]
    k = int(rng.integers(lo, hi + 1))
    middle = [str(t) for t in rng.permutation([t for t in pool if t not in ("#satisfying", "#shorts")])]
    tags = (["#satisfying"] + middle[:max(0, k - 2)] + ["#shorts"])[:k]
    full = f"{title} {' '.join(tags)}"
    check_title(full, rules)
    return title, full, tags, hook


def on_screen_hook(title):
    """The title without emoji, hashtags or brackets, for the text on the video. An emoji between
    two sentences ("Guess the song 🎵 One note per bounce") becomes a full stop."""
    core = title.split(" #")[0]
    core = re.sub(rf"(\w)\s*(?:{EMOJI_RE.pattern})+\s+(?=[A-Z])", r"\1. ", core)
    core = EMOJI_RE.sub("", core)
    core = re.sub(r"\s*\(.*?\)", "", core)
    return re.sub(r"\s+", " ", core).strip()


def description(hook, concept):
    extra = ["#christmas", "#winter"] if concept["winter"] else []
    song = ""
    if concept["music"]["melody"]:
        song = "\nAnswer: " + concept["music"]["melody"].replace("_", " ").title() + " (public domain)."
    return (f"{hook}{song}\n\nOriginal physics simulation by {BRAND}, rendered frame by frame with synced sound. "
            f"New satisfying physics every day: subscribe {HANDLE}\n\n"
            + " ".join(["#satisfying", "#oddlysatisfying", "#physics", "#simulation"] + extra
                       + ["#orbitbliss", "#shorts"]))


# --------------------------------------------------------------------- run

def run(mech, tmax, writer=None, hook="", bg=(0, 0, 0), snow=False, check=False):
    sub = mech.substeps
    dt_ = 1.0 / (FPS * sub)
    frame, finished = 0, False
    while True:
        t0 = frame / FPS
        if not finished:
            for s in range(sub):
                if mech.step(dt_, t0 + s * dt_):
                    finished = True
                    break
        else:
            for s in range(sub):
                mech.step(dt_, t0 + s * dt_)
                if hasattr(mech, "after"):
                    mech.after(dt_)
        # draw at the time of the last substep: that is the moment the positions belong to, so a
        # spinning ring is never drawn a few substeps behind the ball that bounced off it
        td = t0 + (sub - 1) * dt_
        if writer is not None or check:
            mech.check(td)  # physics sanity counters (qc rejects a render that crossed a limit)
        if writer is not None:
            mech.parts.step(1 / FPS)
            draw_frame(writer, mech, td, hook, bg, snow)
        frame += 1
        if finished and t0 - mech.done_t >= mech.finale_len:
            return mech.done_t, t0
        if t0 > tmax:
            return None, t0


# The first second decides whether a viewer stays (TikTok: 75% of viewers left within 2 s).
# Frame 0 opens on a close-up of the action that pulls back to the full view, the question pops
# in already readable, and an impact sound starts with the picture.
INTRO_S = 1.0          # the camera settles on the full view after this long
INTRO_ZOOM = 1.3       # close-up scale at frame 0
INTRO_ANCHOR_Y = 520   # zoom anchored at the top of the play area, so it never runs into the HUD
HOOK_Y, HOOK_MAX_W = 250, 920
HOOK_ONE_LINE = (76, 72, 68, 64, 60)  # a question that fits on one line is shown big
HOOK_TWO_LINES = (60, 56, 52)          # two lines stay as small as before: counters sit right below
HOOK_POP_S, HOOK_POP = 0.3, 0.12       # pops in from 12% larger, readable from frame 0


def intro_zoom(t):
    """Camera scale for the opening: INTRO_ZOOM at frame 0, easing out to 1.0 by INTRO_S."""
    if t >= INTRO_S:
        return 1.0
    return 1.0 + (INTRO_ZOOM - 1.0) * (1.0 - t / INTRO_S) ** 2


def hook_layout(cr, hook, t):
    """(size, lines, pop, anchor_y) for the on-screen question at time t. The pop grows the text
    upwards from its last line, so it never runs into the counters below it."""
    s = hook.upper()
    for size in HOOK_ONE_LINE:
        lines = wrap_lines(cr, s, size, HOOK_MAX_W)
        if len(lines) == 1:
            break
    else:
        for size in HOOK_TWO_LINES:
            lines = wrap_lines(cr, s, size, HOOK_MAX_W)
            if len(lines) <= 2:
                break
    pop = 1.0 + HOOK_POP * max(0.0, 1.0 - t / HOOK_POP_S) ** 2
    anchor_y = HOOK_Y + size * 1.18 * (len(lines) - 1) / 2 + size * 0.4
    return size, lines, pop, anchor_y


def draw_hook(cr, hook, t):
    size, lines, pop, anchor_y = hook_layout(cr, hook, t)
    cr.save()
    cr.translate(CX, anchor_y)
    cr.scale(pop, pop)
    cr.translate(-CX, -anchor_y)
    lh = size * 1.18
    y0 = HOOK_Y - lh * (len(lines) - 1) / 2
    for i, ln in enumerate(lines):
        text(cr, ln, CX, y0 + i * lh, size, outline=size * 0.16)
    cr.restore()


SONG_BADGE_Y = 138      # the episode number, above the question
SONG_FOLLOW = "FOLLOW FOR THE NEXT SONG"  # shown over the handle once the payoff lands


def draw_series(cr, mech, t, finale):
    """A numbered song: its episode number all the way through, and a reason to follow at the end."""
    text(cr, f"SONG {mech.song_no}", CX, SONG_BADGE_Y, 44, (0.95, 0.82, 0.45), outline=7)
    if finale:
        a = min(1.0, (t - mech.done_t) / 0.25)
        text(cr, SONG_FOLLOW, CX, 1560, 50, (0.95, 0.82, 0.45), a, outline=8)


def draw_frame(writer, mech, t, hook, bg, snow=False):
    cr = writer.ctx()
    cr.set_source_surface(background_surface(bg), 0, 0)
    cr.paint()
    if snow:
        draw_snow(cr, t)
    z = intro_zoom(t) if getattr(mech, "intro_zoom", True) else 1.0
    if z != 1.0:
        cr.save()
        cr.translate(CX, INTRO_ANCHOR_Y)
        cr.scale(z, z)
        cr.translate(-CX, -INTRO_ANCHOR_Y)
    mech.draw(cr, t)
    mech.parts.draw(cr)
    if z != 1.0:
        cr.restore()
    mech.hud(cr, t)
    finale = mech.done_t is not None and t >= mech.done_t
    if not (finale and mech.hide_hook_in_finale):
        draw_hook(cr, hook, t)
    if getattr(mech, "song_no", None):
        draw_series(cr, mech, t, finale)
    text(cr, HANDLE, CX, 1625, 30, (1, 1, 1), 0.45, shadow=False)
    if finale:
        mech.finale_draw(cr, t)
    writer.push()


TUNE = {"ring_tunnel": ("gap_deg", 12, 175), "split_shape": ("split_p", 0.05, 80.0),
        "giant_ball": ("dr", 0.01, 25.0), "saw_cut": ("cut_p", 0.05, 80.0), "grow_ball": ("dr", 0.3, 30),
        "split_overflow": ("split_p", 0.05, 40.0), "ring_escape": ("gap_deg", 8, 120)}


def make(concept, seed, rng):
    """Build the mechanic, tuning its difficulty knob until the action fits the length window.
    Returns (mechanic, seed) or (None, seed)."""
    mech_name, params = concept["mechanic"], concept["params"]
    lo, hi = concept["window"]
    music = {"root": concept["music"]["root"], "scale": SCALES[concept["music"]["scale"]]}
    if concept["music"]["melody"]:
        music["melody"] = MELODIES[concept["music"]["melody"]]
        music["transpose"] = concept["music"].get("transpose", 0)
    cls = MECHANICS[mech_name]

    def build(s):
        return cls(np.random.default_rng(s), ALL_PALETTES[concept["palette"]], music, params)

    tune = getattr(cls, "tune_knob", None) or TUNE.get(mech_name)  # plug-ins: (param, min, max)
    if not tune:
        return build(seed), seed
    knob, kmin, kmax = tune
    want = params.get("want")  # giant_ball: pick the ending up front so both endings happen
    if want == "escaped":
        # escapes are luck, not tuning: keep the settings, throw again until one lands in the window
        early = late = 0
        for attempt in range(160):
            m = build(seed)
            m.render = False
            done, _ = run(m, hi + 4)
            if done is not None and lo <= done <= hi and m.outcome == "escaped":
                return build(seed), seed
            if done is not None and done < lo and m.outcome == "escaped":
                early += 1
            else:
                late += 1
            if mech_name == "giant_ball" and attempt % 20 == 19:
                # slips out too soon -> less room to spare; never makes it -> a little more room
                f = params["fit0"]
                params["fit0"] = f + (1 - f) * 0.3 if early > late else f - (1 - f) * 0.3
                params["dr"] *= (1 - params["fit0"]) / (1 - f)
                early = late = 0
            seed = int(rng.integers(1 << 31))
        return None, seed
    for attempt in range(60):
        m = build(seed)
        m.render = False
        done, _ = run(m, hi + 4)
        if done is not None and lo <= done <= hi and (want is None or m.outcome == want):
            return build(seed), seed
        if done is not None and (done < lo and m.outcome == "escaped" or
                                 lo <= done <= hi and m.outcome != want):
            seed = int(rng.integers(1 << 31))  # same settings, new throw
            continue
        mid = (lo + hi) / 2
        factor = 1.35 if done is None else (done / mid) ** 0.8
        params[knob] = float(min(kmax, max(kmin, params[knob] * factor)))
        if attempt in (11, 17):
            seed = int(rng.integers(1 << 31))
    return None, seed


def produce(out_dir, rng, history, rules, force=None, song=False, day=None):
    concept = sample_concept(rng, history, rules, force, song=song, day=day)
    seed = int(rng.integers(1 << 31))
    mech, seed = make(concept, seed, rng)
    if mech is None:
        print(f"skip {concept['signature']}: could not tune to the length window", flush=True)
        return None
    probe = None
    if concept["mechanic"] == "grow_ball":  # the title quotes the real bounce count
        probe, _ = make(dict(concept), seed, rng)
        probe.render = False
        run(probe, concept["window"][1] + 4)
    title, full_title, tags, hook = make_title(concept, rules, rng, probe)
    mech.song_no = next_song_no(history) if concept["template"] == SONG_TEMPLATE else None
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    vid = f"{stamp}-{concept['mechanic']}"
    path = os.path.join(out_dir, vid + ".mp4")
    writer = VideoWriter(path)
    t_start = time.time()
    pal = ALL_PALETTES[concept["palette"]]
    done, end_t = run(mech, concept["window"][1] + 8, writer, hook, pal["bg"], snow=concept["winter"])
    wav = path + ".wav"
    mech.events.append((0.0, 60.0, 0.6, "boom"))  # sound from the very first frame
    render_audio(mech.events, end_t + 1 / FPS, Synth(concept["music"]["instrument"]), wav)
    writer.close(wav)
    os.remove(wav)
    physics = mech.sanity.as_dict()
    hard_max = float(rules.get("length", {}).get("hard_max_s", qc.HARD_MAX_S))
    problems = qc.check_video(path, {"payoff_at_s": done}, physics, max_s=hard_max)
    if problems:  # never ship a glitchy render: drop it, the caller renders another
        os.remove(path)
        print(f"qc reject {vid}: " + "; ".join(problems), flush=True)
        return None
    meta = {
        "id": vid, "created_utc": stamp, "mechanic": concept["mechanic"], "signature": concept["signature"],
        "seed": seed, "variant": concept["variant"], "winter": concept["winter"],
        "palette": concept["palette"], "music": concept["music"], "params": concept["params"],
        "hook": hook, "title": full_title, "title_without_hashtags": title,
        "description": description(hook, concept), "hashtags": tags,
        "duration_s": round(end_t, 2), "payoff_at_s": round(done, 2) if done else None,
        "song_no": mech.song_no, "outcome": mech.outcome, "thumbnail_frame_s": 1.0, "file": os.path.basename(path),
        "render_seconds": round(time.time() - t_start, 1),
        "physics": physics, "qc": "pass",
    }
    with open(os.path.join(out_dir, vid + ".json"), "w") as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)
    logged = ["id", "created_utc", "mechanic", "signature", "hook", "title", "duration_s"]
    if mech.song_no:
        logged.append("song_no")
    with open(LOG, "a") as f:
        f.write(json.dumps({k: meta[k] for k in logged}, ensure_ascii=False) + "\n")
    print(json.dumps(meta, ensure_ascii=False), flush=True)
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--mechanic", default=None, help="force one mechanic")
    ap.add_argument("--song", action="store_true", help="force a 'Guess the song' video (melody mechanic)")
    ap.add_argument("--day", type=dt.date.fromisoformat, default=None,
                    help="posting date YYYY-MM-DD, which decides the season (default: today)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    rules = load_rules()
    rng = np.random.default_rng(a.seed)
    made = tries = 0
    while made < a.count:
        tries += 1
        if tries > 4 * a.count + 4:
            sys.exit(f"gave up: only {made}/{a.count} renders passed tuning and qc")
        if produce(a.out, rng, load_log(), rules, a.mechanic, a.song, a.day):
            made += 1


if __name__ == "__main__":
    main()
