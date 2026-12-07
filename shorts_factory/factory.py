"""Generate original, non-repeating satisfying-physics Shorts.

    python3 factory.py --count 2 --out ./out

Every video gets a fresh concept (mechanic x parameters x palette x sound),
checked against log.jsonl so no signature is ever made twice. Each run writes
<id>.mp4 plus <id>.json with title, description and hashtags. Nothing is
uploaded anywhere.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import os
import sys
import time

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from engine import (CX, FPS, H, INSTRUMENTS, PALETTES, SCALES, W, Synth,  # noqa: E402
                    VideoWriter, render_audio, text, wrap_text)
import cairo  # noqa: E402
from mechanics import MECHANICS  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.environ.get("SHORTS_LOG", os.path.join(HERE, "log.jsonl"))

HOOKS = {
    "ring_escape": ["Can it escape all {rings} rings?", "{rings} rings. One ball. Will it make it out?",
                    "Guess how long it takes to escape", "Don't skip the last ring",
                    "This ball refuses to give up", "Escape or stuck forever?"],
    "split_overflow": ["Every bounce = +1 ball. Will it reach {target}?", "1 ball becomes {target}...",
                       "Will it overflow at {target}?", "Wait for {target}", "When it hits {target}, it breaks"],
    "grow_ball": ["Every bounce makes it bigger", "Can it fill the whole circle?", "Watch it grow till it's FULL",
                  "It grows on every hit", "How many bounces to fill it? Guess now"],
    "color_war": ["Which color wins? Pick one NOW", "{teams} colors. {length} seconds. One winner.",
                  "Comment your color before it ends", "Bet on a color"],
    "pendulum_wave": ["Wait for them to line up again", "{count} balls. Different speeds. Watch the end.",
                      "They WILL line up. Wait for it", "How many patterns can you spot?"],
}

TAGS = {
    "ring_escape": ["#satisfying", "#ballescape", "#physics", "#oddlysatisfying", "#shorts"],
    "split_overflow": ["#satisfying", "#oddlysatisfying", "#physics", "#asmr", "#shorts"],
    "grow_ball": ["#satisfying", "#bouncingball", "#oddlysatisfying", "#asmr", "#shorts"],
    "color_war": ["#colorbattle", "#satisfying", "#simulation", "#whowins", "#shorts"],
    "pendulum_wave": ["#pendulumwave", "#satisfying", "#physics", "#asmr", "#shorts"],
}

BRAND = "Orbit Bliss"
HANDLE = "@orbitbliss"

TARGET = (32.0, 55.0)  # seconds of action before the finale


def description(hook, mech_name):
    return (f"{hook}\n\nOriginal physics simulation by {BRAND}, rendered frame by frame with synced sound. "
            f"New satisfying physics every day: subscribe {HANDLE}\n\n"
            + " ".join(TAGS[mech_name] + ["#orbitbliss"]))


def load_log():
    if not os.path.exists(LOG):
        return []
    with open(LOG) as f:
        return [json.loads(l) for l in f if l.strip()]


def sample_concept(rng, history, force=None):
    used = {h["signature"] for h in history}
    recent_mech = [h["mechanic"] for h in history[-3:]]
    recent_hooks = {h["hook"] for h in history[-30:]}
    for _ in range(500):
        names = [force] if force else ([m for m in MECHANICS if m not in recent_mech[-1:]] or list(MECHANICS))
        # prefer mechanics we have made least often
        counts = np.array([sum(h["mechanic"] == m for h in history) + 1 for m in names], float)
        mech = names[rng.choice(len(names), p=(1 / counts) / (1 / counts).sum())]
        pal = str(rng.choice(list(PALETTES)))
        music = {"root": int(rng.integers(55, 67)), "scale": str(rng.choice(list(SCALES))),
                 "instrument": str(rng.choice(INSTRUMENTS))}
        if mech == "ring_escape":
            p = {"rings": int(rng.choice([12, 15, 18, 20, 24, 25, 30, 36])), "alternate": bool(rng.random() < 0.6),
                 "w0": float(rng.uniform(0.6, 1.6) * rng.choice([-1, 1])), "w_inc": float(rng.uniform(0, 0.06)),
                 "twist": float(rng.choice([0.0, 0.15, 0.3, 0.5, 1.0])), "gap_deg": 40.0,
                 "ball_r": float(rng.uniform(13, 20)), "gravity": float(rng.uniform(900, 1700)),
                 "vmin": float(rng.uniform(900, 1300))}
            key = (p["rings"], p["alternate"], round(p["twist"], 2))
        elif mech == "split_overflow":
            p = {"target": int(rng.choice([256, 300, 365, 400, 500, 512, 666, 777, 999])),
                 "gravity": float(rng.uniform(600, 1300)), "split_p": 1.5,
                 "bar": bool(rng.random() < 0.6), "bar_speed": float(rng.uniform(0.8, 2.2) * rng.choice([-1, 1]))}
            key = (p["target"], p["bar"])
        elif mech == "grow_ball":
            p = {"dr": 2.0, "gravity": float(rng.uniform(900, 1800)), "vmin": float(rng.uniform(800, 1200))}
            key = (round(p["gravity"], -2),)
        elif mech == "color_war":
            p = {"cells": int(rng.choice([16, 20, 24, 30])), "teams": int(rng.choice([2, 4])),
                 "balls_per_team": int(rng.choice([1, 1, 2])), "speed": float(rng.uniform(650, 1000)),
                 "length": int(rng.choice([35, 40, 45, 50]))}
            key = (p["cells"], p["teams"], p["balls_per_team"])
        else:
            p = {"count": int(rng.choice([12, 15, 16, 18, 20, 24])), "length": int(rng.choice([40, 45, 50, 55])),
                 "base_cycles": int(rng.integers(14, 30)), "layout": str(rng.choice(["rows", "orbits"]))}
            key = (p["count"], p["layout"], p["base_cycles"])
        sig = "|".join(map(str, (mech, pal, music["instrument"], music["scale"]) + key))
        if sig in used:
            continue
        hooks = [h for h in HOOKS[mech] if h.format(**p) not in recent_hooks] or HOOKS[mech]
        hook = str(rng.choice(hooks)).format(**p)
        return mech, pal, music, p, hook, sig
    raise RuntimeError("concept space exhausted")


# --------------------------------------------------------------------- run

def run(mech, tmax, writer=None, hook="", bg=(0, 0, 0)):
    sub = mech.substeps
    dt = 1.0 / (FPS * sub)
    frame, finished = 0, False
    while True:
        t0 = frame / FPS
        if not finished:
            for s in range(sub):
                if mech.step(dt, t0 + s * dt):
                    finished = True
                    break
        else:
            for s in range(sub):
                mech.step(dt, t0 + s * dt)
                if hasattr(mech, "after"):
                    mech.after(dt)
        if writer is not None:
            mech.parts.step(1 / FPS)
            draw_frame(writer, mech, t0, hook, bg)
        frame += 1
        if finished and t0 - mech.done_t >= mech.finale_len:
            return mech.done_t, t0
        if t0 > tmax:
            return None, t0


def draw_frame(writer, mech, t, hook, bg):
    cr = writer.ctx()
    grad = cairo.RadialGradient(CX, 1000, 100, CX, 1000, 1300)
    grad.add_color_stop_rgb(0, *(min(1, c * 2.2 + 0.02) for c in bg))
    grad.add_color_stop_rgb(1, *bg)
    cr.set_source(grad)
    cr.paint()
    mech.draw(cr, t)
    mech.parts.draw(cr)
    mech.hud(cr, t)
    wrap_text(cr, hook.upper(), CX, 250, 60 if len(hook) < 28 else 52)
    text(cr, HANDLE, CX, 1625, 30, (1, 1, 1), 0.45, shadow=False)
    if mech.done_t is not None and t >= mech.done_t:
        mech.finale_draw(cr, t)
    writer.push()


TUNE = {"ring_escape": ("gap_deg", 1, 8, 120), "split_overflow": ("split_p", 1, 0.05, 40.0),
        "grow_ball": ("dr", 1, 0.3, 30)}


def make(mech_name, pal, music, params, hook, seed):
    cls = MECHANICS[mech_name]

    def build():
        m = cls(np.random.default_rng(seed), PALETTES[pal], {"root": music["root"],
                "scale": SCALES[music["scale"]]}, params)
        return m

    if mech_name in TUNE:
        knob, _, lo, hi = TUNE[mech_name]
        for attempt in range(14):
            m = build()
            m.render = False
            done, _ = run(m, TARGET[1] + 20)
            if done is not None and TARGET[0] <= done <= TARGET[1]:
                break
            # too slow (or never finished) -> make it easier; too fast -> harder
            mid = sum(TARGET) / 2
            factor = 1.35 if done is None else (done / mid) ** 0.7
            params[knob] = float(min(hi, max(lo, params[knob] * factor)))
        else:
            return None
    return build()


def produce(out_dir, rng, history, force=None):
    mech_name, pal, music, params, hook, sig = sample_concept(rng, history, force)
    seed = int(rng.integers(1 << 31))
    mech = make(mech_name, pal, music, params, hook, seed)
    if mech is None:
        print(f"skip {sig}: could not tune to target length", flush=True)
        return None
    stamp = dt.datetime.now(dt.timezone.utc).strftime("%Y%m%d-%H%M%S")
    vid = f"{stamp}-{mech_name}"
    path = os.path.join(out_dir, vid + ".mp4")
    writer = VideoWriter(path)
    t_start = time.time()
    done, end_t = run(mech, TARGET[1] + 25, writer, hook, PALETTES[pal]["bg"])
    wav = path + ".wav"
    render_audio(mech.events, end_t + 1 / FPS, Synth(music["instrument"]), wav)
    writer.close(wav)
    os.remove(wav)
    title = f"{hook} {' '.join(TAGS[mech_name][:2])}"
    meta = {
        "id": vid, "created_utc": stamp, "mechanic": mech_name, "signature": sig, "seed": seed,
        "palette": pal, "music": music, "params": params, "hook": hook,
        "title": title[:100],
        "description": description(hook, mech_name),
        "hashtags": TAGS[mech_name], "duration_s": round(end_t, 2), "file": os.path.basename(path),
        "render_seconds": round(time.time() - t_start, 1),
        "loop_note": "Ends on the payoff; first frame shows the hook so a replay reads as a loop.",
    }
    with open(os.path.join(out_dir, vid + ".json"), "w") as f:
        json.dump(meta, f, indent=2)
    with open(LOG, "a") as f:
        f.write(json.dumps({k: meta[k] for k in ("id", "created_utc", "mechanic", "signature", "hook",
                                                   "title", "duration_s")}) + "\n")
    print(json.dumps(meta), flush=True)
    return meta


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--count", type=int, default=1)
    ap.add_argument("--out", default=os.path.join(HERE, "out"))
    ap.add_argument("--seed", type=int, default=None)
    ap.add_argument("--mechanic", default=None, help="force one mechanic (testing)")
    a = ap.parse_args()
    os.makedirs(a.out, exist_ok=True)
    rng = np.random.default_rng(a.seed)
    made = 0
    while made < a.count:
        if produce(a.out, rng, load_log(), a.mechanic):
            made += 1


if __name__ == "__main__":
    main()
