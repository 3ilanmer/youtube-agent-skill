"""Automatic quality gate for a rendered Short. factory.produce() runs it on every render and
throws the video away (and renders another) when it fails, so nothing glitchy reaches a slot.

    python3 qc.py VIDEO.mp4 [...]       # checks each video against its .json sidecar

What it rejects:
  * format: not 1080x1920, not 60 fps, not exactly one video + one audio stream, too long, dropped frames
  * audio: too quiet or clipping
  * picture: an empty first second, a frozen picture while the action runs, single-frame flicker,
    an abrupt ending (payoff shown for too short a time), a black last frame
  * physics (counters the mechanic filled in while rendering, see physics.Sanity): balls stacked
    inside each other, balls outside their wall, a ball sitting inside a ring
"""
from __future__ import annotations

import json
import os
import subprocess
import sys

import numpy as np

W, H, FPS = 1080, 1920, 60
HARD_MAX_S = 40.0

PHYSICS_LIMITS = {
    "overlap_share": 0.08,  # share of balls deeply inside another ball (worst frame)
    "outside_wall": 0.0,    # balls whose centre left the container
    "wall_clip_px": 4.0,    # how deep (px) a ball sat inside a solid ring or gap post; <4 px is invisible
}

# picture thresholds, on a 135x240 grey proxy (0-255)
FREEZE_DIFF = 0.02      # mean abs frame difference below this counts as "no change"
FREEZE_MAX_S = 0.5      # longest allowed frozen stretch before the payoff
FLICKER_JUMP = 10.0     # one-frame brightness spike (up then straight back down)
MIN_TAIL_S = 1.5        # payoff must stay on screen at least this long
FIRST_SECOND_MIN = 0.004  # share of proxy pixels that differ clearly from the background


def physics_problems(sanity: dict) -> list[str]:
    out = []
    for k, lim in PHYSICS_LIMITS.items():
        v = sanity.get(k)
        if v is not None and v > lim:
            out.append(f"physics: {k}={v:g} (limit {lim:g})")
    return out


def probe(path: str) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "stream=codec_type,width,height,avg_frame_rate,nb_frames,duration:format=duration",
                        "-of", "json", path], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)


def format_problems(path: str, max_s: float = HARD_MAX_S) -> list[str]:
    info = probe(path)
    st = info.get("streams", [])
    v = [s for s in st if s["codec_type"] == "video"]
    a = [s for s in st if s["codec_type"] == "audio"]
    out = []
    if len(v) != 1 or len(a) != 1:
        out.append(f"format: {len(v)} video / {len(a)} audio streams")
        return out
    v = v[0]
    if (v.get("width"), v.get("height")) != (W, H):
        out.append(f"format: {v.get('width')}x{v.get('height')}")
    num, den = (int(x) for x in v["avg_frame_rate"].split("/"))
    fps = num / max(den, 1)
    if abs(fps - FPS) > 0.01:
        out.append(f"format: {fps:.2f} fps")
    dur = float(info["format"]["duration"])
    if dur > max_s:
        out.append(f"format: {dur:.1f}s is over {max_s:g}s")
    n = int(v.get("nb_frames") or 0)
    vdur = float(v.get("duration") or dur)
    if n and abs(n - vdur * FPS) > 2:
        out.append(f"format: {n} frames for {vdur:.2f}s of video (dropped or duplicated frames)")
    return out


def audio_problems(path: str) -> list[str]:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af", "volumedetect",
                        "-vn", "-f", "null", "-"], capture_output=True, text=True)
    mean = mx = None
    for ln in r.stderr.splitlines():
        if "mean_volume:" in ln:
            mean = float(ln.split("mean_volume:")[1].split()[0])
        if "max_volume:" in ln:
            mx = float(ln.split("max_volume:")[1].split()[0])
    out = []
    if mean is None:
        return ["audio: no level found"]
    if mean < -24 or mean > -9:
        out.append(f"audio: mean {mean:.1f} dB")
    if mx is not None and mx > -0.5:
        out.append(f"audio: peak {mx:.1f} dB (clipping)")
    return out


def grey_frames(path: str, w: int = 135, h: int = 240) -> np.ndarray:
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-vf", f"scale={w}:{h}:flags=area",
                        "-pix_fmt", "gray", "-f", "rawvideo", "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w).astype(np.float32)


def picture_problems(frames: np.ndarray, payoff_s: float | None) -> list[str]:
    out = []
    n = len(frames)
    if n < FPS:
        return ["picture: shorter than a second"]
    diff = np.abs(np.diff(frames, axis=0)).mean(axis=(1, 2))      # change between frame i and i+1
    lum = frames.mean(axis=(1, 2))
    act_end = int(payoff_s * FPS) if payoff_s else n - 1
    # frozen stretch while the action runs
    still = diff[:max(1, act_end)] < FREEZE_DIFF
    run = best = 0
    for s in still:
        run = run + 1 if s else 0
        best = max(best, run)
    if best / FPS > FREEZE_MAX_S:
        out.append(f"picture: frozen for {best / FPS:.2f}s during the action")
    # one-frame flicker: brightness jumps and comes straight back (skip the payoff burst)
    d = np.diff(lum)
    spikes = np.nonzero((np.abs(d[:-1]) > FLICKER_JUMP) & (np.abs(d[1:]) > FLICKER_JUMP)
                        & (np.sign(d[:-1]) != np.sign(d[1:])))[0] + 1
    if payoff_s:
        p = int(payoff_s * FPS)
        spikes = spikes[(spikes < p - 6) | (spikes > p + 45)]
    if len(spikes):
        out.append(f"picture: {len(spikes)} single-frame flicker(s), first at {spikes[0] / FPS:.2f}s")
    # empty first second: almost nothing differs from the background
    bg = np.median(frames[0])
    early = frames[min(n - 1, 3)]
    if (np.abs(early - bg) > 40).mean() < FIRST_SECOND_MIN:
        out.append("picture: empty first frames")
    # ending
    if payoff_s is not None:
        tail = n / FPS - payoff_s
        if tail < MIN_TAIL_S:
            out.append(f"picture: payoff only {tail:.2f}s on screen (abrupt ending)")
    if frames[-1].mean() < 2.0:
        out.append("picture: black last frame")
    return out


def check_video(path: str, meta: dict | None = None, sanity: dict | None = None,
                max_s: float = HARD_MAX_S) -> list[str]:
    """All problems found (empty list = pass)."""
    meta = meta or {}
    problems = format_problems(path, max_s)
    problems += audio_problems(path)
    problems += picture_problems(grey_frames(path), meta.get("payoff_at_s"))
    problems += physics_problems(sanity if sanity is not None else meta.get("physics", {}))
    return problems


def main(argv):
    bad = 0
    for p in argv:
        side = os.path.splitext(p)[0] + ".json"
        meta = json.load(open(side)) if os.path.exists(side) else {}
        probs = check_video(p, meta)
        bad += bool(probs)
        print(("FAIL " if probs else "PASS ") + os.path.basename(p))
        for q in probs:
            print("   - " + q)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
