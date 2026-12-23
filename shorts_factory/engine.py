"""Shared rendering + audio engine for satisfying physics Shorts.

Frames are drawn with pycairo and piped to ffmpeg as raw BGRA.
Sound events are collected during the simulation and synthesized with numpy
afterwards, so every hit in the picture has a hit in the audio.
"""
from __future__ import annotations

import colorsys
import math
import os
import subprocess
import wave

import cairo
import numpy as np

W, H = 1080, 1920
FPS = 60
SR = 44100
CX, CY = W / 2, 1010  # visual centre (keeps clear of Shorts top/bottom UI)
FONT = "Inter"

# --------------------------------------------------------------------- colour

PALETTES = {
    "neon":      {"bg": (0.02, 0.02, 0.05), "h0": 0.50, "h1": 0.95, "s": 0.85, "v": 1.0},
    "sunset":    {"bg": (0.06, 0.02, 0.05), "h0": 0.95, "h1": 1.15, "s": 0.80, "v": 1.0},
    "ocean":     {"bg": (0.01, 0.03, 0.07), "h0": 0.45, "h1": 0.70, "s": 0.75, "v": 1.0},
    "candy":     {"bg": (0.05, 0.03, 0.07), "h0": 0.75, "h1": 1.10, "s": 0.55, "v": 1.0},
    "rainbow":   {"bg": (0.02, 0.02, 0.03), "h0": 0.00, "h1": 1.00, "s": 0.80, "v": 1.0},
    "gold":      {"bg": (0.03, 0.025, 0.02), "h0": 0.08, "h1": 0.16, "s": 0.70, "v": 1.0},
    "synthwave": {"bg": (0.05, 0.01, 0.08), "h0": 0.78, "h1": 1.02, "s": 0.85, "v": 1.0},
    "mint":      {"bg": (0.01, 0.04, 0.04), "h0": 0.33, "h1": 0.55, "s": 0.70, "v": 1.0},
    "fire":      {"bg": (0.04, 0.01, 0.00), "h0": -0.02, "h1": 0.14, "s": 0.90, "v": 1.0},
    "ice":       {"bg": (0.01, 0.02, 0.05), "h0": 0.52, "h1": 0.66, "s": 0.45, "v": 1.0},
}

# December skins. "colors" makes pal_color pick from a fixed set instead of a hue sweep.
WINTER_PALETTES = {
    "xmas":       {"bg": (0.01, 0.035, 0.03), "h0": 0, "h1": 1, "s": 0.8, "v": 1.0,
                   "colors": [(0.92, 0.16, 0.20), (0.16, 0.74, 0.36), (1.0, 0.80, 0.30), (0.96, 0.96, 0.96)]},
    "frost":      {"bg": (0.01, 0.025, 0.06), "h0": 0, "h1": 1, "s": 0.5, "v": 1.0,
                   "colors": [(0.70, 0.88, 1.0), (0.45, 0.70, 1.0), (0.92, 0.97, 1.0), (0.55, 0.85, 0.95)]},
    "candy_cane": {"bg": (0.04, 0.01, 0.02), "h0": 0, "h1": 1, "s": 0.8, "v": 1.0,
                   "colors": [(0.95, 0.15, 0.22), (0.98, 0.98, 0.98), (0.95, 0.40, 0.45)]},
    "gold_snow":  {"bg": (0.03, 0.025, 0.02), "h0": 0, "h1": 1, "s": 0.7, "v": 1.0,
                   "colors": [(1.0, 0.82, 0.35), (0.98, 0.95, 0.85), (0.95, 0.65, 0.25)]},
}
ALL_PALETTES = {**PALETTES, **WINTER_PALETTES}


def pal_color(pal: dict, u: float):
    """Colour at position u in [0,1] along the palette's hue sweep (or its fixed colour set)."""
    if "colors" in pal:
        cs = pal["colors"]
        return cs[int(u * len(cs) * 7.0001) % len(cs)]
    h = (pal["h0"] + (pal["h1"] - pal["h0"]) * u) % 1.0
    return colorsys.hsv_to_rgb(h, pal["s"], pal["v"])


# ---------------------------------------------------------------------- audio

SCALES = {
    "major_penta": [0, 2, 4, 7, 9],
    "minor_penta": [0, 3, 5, 7, 10],
    "lydian": [0, 2, 4, 6, 7, 9, 11],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
    "hirajoshi": [0, 2, 3, 7, 8],
    "major": [0, 2, 4, 5, 7, 9, 11],
    "whole_tone": [0, 2, 4, 6, 8, 10],
}

INSTRUMENTS = ["marimba", "bell", "glass", "pluck", "kalimba"]

# Public-domain melodies (MIDI note numbers) for "one note per bounce".
MELODIES = {
    "jingle_bells": [64, 64, 64, 64, 64, 64, 64, 67, 60, 62, 64, 65, 65, 65, 65, 65, 64, 64, 64, 64, 62, 62,
                     64, 62, 67, 64, 64, 64, 64, 64, 64, 64, 67, 60, 62, 64, 65, 65, 65, 65, 65, 64, 64, 64,
                     67, 67, 65, 62, 60],
    "we_wish_you": [62, 67, 67, 69, 67, 66, 64, 64, 64, 69, 69, 71, 69, 67, 66, 62, 62, 71, 71, 72, 71, 69,
                    67, 64, 62, 62, 64, 69, 66, 67],
    "deck_the_halls": [67, 65, 64, 62, 60, 62, 64, 60, 62, 64, 65, 62, 64, 62, 60, 59, 60,
                       67, 65, 64, 62, 60, 62, 64, 60, 62, 64, 65, 62, 64, 62, 60, 59, 60],
    "ode_to_joy": [64, 64, 65, 67, 67, 65, 64, 62, 60, 60, 62, 64, 64, 62, 62,
                   64, 64, 65, 67, 67, 65, 64, 62, 60, 60, 62, 64, 62, 60, 60],
    "fur_elise": [76, 75, 76, 75, 76, 71, 74, 72, 69, 60, 64, 69, 71, 64, 68, 71, 72,
                  64, 76, 75, 76, 75, 76, 71, 74, 72, 69, 60, 64, 69, 71, 64, 72, 71, 69],
    # more public-domain carols (19th century or older), added 2026-12-11 for the song push
    "silent_night": [67, 69, 67, 64, 67, 69, 67, 64, 74, 74, 71, 72, 72, 67,
                     69, 69, 72, 71, 69, 67, 69, 67, 64, 69, 69, 72, 71, 69, 67, 69, 67, 64,
                     74, 74, 77, 74, 71, 72, 76, 72, 67, 64, 67, 65, 62, 60],
    "joy_to_the_world": [72, 71, 69, 67, 65, 64, 62, 60, 67, 69, 69, 71, 71, 72,
                         72, 72, 71, 69, 67, 67, 65, 64, 72, 72, 71, 69, 67, 67, 65, 64,
                         64, 64, 64, 64, 64, 65, 67, 65, 64, 62, 62, 62, 62, 64, 65, 64, 62, 60],
    "o_christmas_tree": [62, 67, 67, 67, 69, 71, 71, 71, 71, 69, 71, 72, 66, 69, 67,
                         74, 74, 71, 76, 74, 74, 72, 72, 72, 69, 74, 72, 72, 71, 71,
                         62, 67, 67, 67, 69, 71, 71, 71, 71, 69, 71, 72, 66, 69, 67],
    "good_king_wenceslas": [67, 67, 67, 69, 67, 67, 62, 64, 62, 64, 66, 67, 67,
                            67, 67, 67, 69, 67, 67, 62, 64, 62, 64, 66, 67, 67,
                            74, 72, 71, 69, 71, 69, 67, 64, 62, 64, 66, 67, 67,
                            62, 62, 64, 66, 67, 67, 69, 74, 72, 71, 69, 67, 72, 67],
    # year-round tunes everyone knows, all 19th century or older, for when the carols go away
    "twinkle_twinkle": [60, 60, 67, 67, 69, 69, 67, 65, 65, 64, 64, 62, 62, 60,
                        67, 67, 65, 65, 64, 64, 62, 67, 67, 65, 65, 64, 64, 62,
                        60, 60, 67, 67, 69, 69, 67, 65, 65, 64, 64, 62, 62, 60],
    "frere_jacques": [60, 62, 64, 60, 60, 62, 64, 60, 64, 65, 67, 64, 65, 67,
                      67, 69, 67, 65, 64, 60, 67, 69, 67, 65, 64, 60, 60, 55, 60, 60, 55, 60],
    "mary_had_a_little_lamb": [64, 62, 60, 62, 64, 64, 64, 62, 62, 62, 64, 67, 67,
                               64, 62, 60, 62, 64, 64, 64, 64, 62, 62, 64, 62, 60],
    "row_row_row_your_boat": [60, 60, 60, 62, 64, 64, 62, 64, 65, 67, 72, 72, 72, 67, 67, 67,
                              64, 64, 64, 60, 60, 60, 67, 65, 64, 62, 60],
    "yankee_doodle": [60, 60, 62, 64, 60, 64, 62, 60, 60, 62, 64, 60, 59,
                      60, 60, 62, 64, 65, 64, 62, 60, 59, 55, 57, 59, 60, 60],
    "oh_susanna": [60, 62, 64, 67, 67, 69, 67, 64, 60, 62, 64, 64, 62, 60, 62,
                   60, 62, 64, 67, 67, 69, 67, 64, 60, 62, 64, 64, 62, 62, 60,
                   65, 65, 69, 69, 69, 67, 67, 64, 60, 62],
    "can_can": [60, 62, 65, 64, 62, 67, 67, 67, 69, 64, 65, 62, 62, 62, 65, 64, 62, 60,
                72, 71, 69, 67, 65, 64, 62],
    "turkish_march": [59, 57, 56, 57, 60, 62, 60, 59, 60, 64, 65, 64, 63, 64,
                      71, 69, 68, 69, 71, 69, 68, 69, 72,
                      69, 72, 71, 69, 67, 69, 71, 69, 67, 69, 71, 69, 67, 66, 64],
    "mountain_king": [59, 61, 62, 64, 66, 62, 66, 65, 61, 65, 64, 60, 64,
                      59, 61, 62, 64, 66, 62, 66, 71, 69, 66, 62, 66, 69],
    "auld_lang_syne": [60, 65, 65, 65, 69, 67, 65, 67, 69, 65, 65, 69, 72, 74,
                       74, 72, 69, 69, 65, 67, 65, 67, 69, 65, 62, 62, 60, 65],
}
WINTER_MELODIES = ["jingle_bells", "we_wish_you", "deck_the_halls", "silent_night", "joy_to_the_world",
                   "o_christmas_tree", "good_king_wenceslas"]
NEW_YEAR_MELODIES = ["auld_lang_syne"]
YEAR_ROUND_MELODIES = [t for t in MELODIES if t not in WINTER_MELODIES + NEW_YEAR_MELODIES]


def midi_freq(m: float) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def scale_freq(root_midi: int, scale: list[int], idx: int) -> float:
    octave, deg = divmod(idx, len(scale))
    midi = root_midi + 12 * octave + scale[deg]
    return 440.0 * 2 ** ((midi - 69) / 12)


class Synth:
    def __init__(self, instrument: str):
        self.instrument = instrument
        self.cache: dict[tuple, np.ndarray] = {}

    def note(self, freq: float, kind: str = "hit") -> np.ndarray:
        key = (round(freq, 1), kind)
        if key in self.cache:
            return self.cache[key]
        inst = self.instrument
        if kind == "boom":
            dur = 1.6
            t = np.arange(int(SR * dur)) / SR
            sig = np.sin(2 * np.pi * (55 + 40 * np.exp(-t * 8)) * t) * np.exp(-t * 3)
            noise = np.random.default_rng(1).standard_normal(len(t)) * np.exp(-t * 10) * 0.35
            sig = sig + noise
        elif kind == "pop":
            dur = 0.25
            t = np.arange(int(SR * dur)) / SR
            sig = np.sin(2 * np.pi * freq * t * (1 + 0.6 * np.exp(-t * 40))) * np.exp(-t * 22)
        else:
            dur = {"marimba": 0.6, "bell": 1.4, "glass": 1.1, "pluck": 0.5, "kalimba": 0.9}[inst]
            t = np.arange(int(SR * dur)) / SR
            if inst == "marimba":
                sig = (np.sin(2 * np.pi * freq * t) * np.exp(-t * 7)
                       + 0.35 * np.sin(2 * np.pi * freq * 4 * t) * np.exp(-t * 22))
            elif inst == "bell":
                sig = (np.sin(2 * np.pi * freq * t) * np.exp(-t * 2.5)
                       + 0.5 * np.sin(2 * np.pi * freq * 2.76 * t) * np.exp(-t * 4)
                       + 0.25 * np.sin(2 * np.pi * freq * 5.4 * t) * np.exp(-t * 7))
            elif inst == "glass":
                sig = (np.sin(2 * np.pi * freq * 2 * t) * np.exp(-t * 3.2)
                       + 0.3 * np.sin(2 * np.pi * freq * 3 * t + 0.4) * np.exp(-t * 5))
            elif inst == "pluck":
                sig = sum((0.6 ** k) * np.sin(2 * np.pi * freq * (k + 1) * t) * np.exp(-t * (6 + 4 * k))
                          for k in range(5))
            else:  # kalimba
                sig = (np.sin(2 * np.pi * freq * t) * np.exp(-t * 4.5)
                       + 0.4 * np.sin(2 * np.pi * freq * 5.95 * t) * np.exp(-t * 18))
            attack = np.minimum(1.0, t / 0.003)
            sig = sig * attack
        sig = sig / (np.max(np.abs(sig)) + 1e-9)
        self.cache[key] = sig.astype(np.float32)
        return self.cache[key]


def render_audio(events, duration: float, synth: Synth, path: str, max_per_frame: int = 3):
    """events: list of (t, freq, gain, kind)."""
    n = int(SR * (duration + 2.0))
    out = np.zeros(n, dtype=np.float32)
    # limit simultaneous notes so hundreds of balls don't turn into noise
    by_frame: dict[int, list] = {}
    for ev in events:
        by_frame.setdefault(int(ev[0] * FPS), []).append(ev)
    for fr, evs in by_frame.items():
        if len(evs) > max_per_frame:
            evs = sorted(evs, key=lambda e: -e[2])[:max_per_frame]
        for t, freq, gain, kind in evs:
            s = synth.note(freq, kind)
            i = int(t * SR)
            j = min(n, i + len(s))
            out[i:j] += s[: j - i] * gain
    peak = np.percentile(np.abs(out), 99.9) + 1e-9
    out = np.tanh(out / peak * 0.9) * 0.89
    out = out[: int(SR * duration)]
    fade = int(SR * 0.05)
    out[-fade:] *= np.linspace(1, 0, fade)
    pcm = (out * 32767).astype(np.int16)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())


# ------------------------------------------------------------------- drawing

def glow_circle(cr, x, y, r, rgb, alpha=1.0, glow=True):
    if glow:
        for k, a in ((2.4, 0.06), (1.7, 0.12)):
            cr.set_source_rgba(*rgb, a * alpha)
            cr.arc(x, y, r * k, 0, 2 * math.pi)
            cr.fill()
    cr.set_source_rgba(*rgb, alpha)
    cr.arc(x, y, r, 0, 2 * math.pi)
    cr.fill()


def text(cr, s, x, y, size, rgb=(1, 1, 1), alpha=1.0, anchor="center", shadow=True, outline=0.0):
    """outline > 0 strokes a black edge of that width under the letters, so the text stays
    readable over anything drawn behind it."""
    cr.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(size)
    ext = cr.text_extents(s)
    if anchor == "center":
        tx = x - ext.width / 2 - ext.x_bearing
    else:
        tx = x
    ty = y - ext.height / 2 - ext.y_bearing
    if shadow:
        cr.set_source_rgba(0, 0, 0, 0.55 * alpha)
        cr.move_to(tx + 4, ty + 5)
        cr.show_text(s)
    if outline > 0:
        cr.move_to(tx, ty)
        cr.text_path(s)
        cr.set_source_rgba(0, 0, 0, 0.92 * alpha)
        cr.set_line_width(outline)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.stroke()
    cr.set_source_rgba(*rgb, alpha)
    cr.move_to(tx, ty)
    cr.show_text(s)


def wrap_lines(cr, s, size, max_w=940):
    """Split s into lines no wider than max_w at this size; two lines are balanced."""
    cr.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(size)
    words, lines, cur = s.split(), [], ""
    for wd in words:
        trial = (cur + " " + wd).strip()
        if cr.text_extents(trial).x_advance > max_w and cur:
            lines.append(cur)
            cur = wd
        else:
            cur = trial
    if cur:
        lines.append(cur)
    if len(lines) == 2:
        # balance two lines so a single word is never left alone on the second, and never end
        # the first line on a number that belongs to the next word ("5 MARBLES, 1 / WINNER")
        # a break after a sentence or clause ("WHICH COLOR SURVIVES? / PICK ONE") wins over the
        # most even split when it is at most 30% wider
        best = best_stop = None
        for numbers_ok in (False, True):
            for k in range(1, len(words)):
                if not numbers_ok and words[k - 1].strip(",.?!:").isdigit():
                    continue
                a, b = " ".join(words[:k]), " ".join(words[k:])
                wmax = max(cr.text_extents(a).x_advance, cr.text_extents(b).x_advance)
                if wmax > max_w:
                    continue
                if best is None or wmax < best[0]:
                    best = (wmax, [a, b])
                if words[k - 1][-1] in ",.?!:" and (best_stop is None or wmax < best_stop[0]):
                    best_stop = (wmax, [a, b])
            if best:
                break
        if best_stop and best_stop[0] <= 1.3 * best[0]:
            best = best_stop
        if best:
            lines = best[1]
    return lines


def wrap_text(cr, s, x, y, size, max_w=940, rgb=(1, 1, 1), alpha=1.0, outline=0.0):
    lines = wrap_lines(cr, s, size, max_w)
    lh = size * 1.18
    y0 = y - lh * (len(lines) - 1) / 2
    for i, ln in enumerate(lines):
        text(cr, ln, x, y0 + i * lh, size, rgb, alpha, outline=outline)


_SNOW = np.random.default_rng(7).random((110, 5))


def draw_snow(cr, t):
    """Stateless falling snow, drawn behind everything."""
    for x0, y0, sp, sz, ph in _SNOW:
        y = (y0 * H + (40 + 90 * sp) * t) % (H + 40) - 20
        x = (x0 * W + 25 * math.sin(t * (0.6 + sp) + ph * 6.28)) % W
        cr.set_source_rgba(1, 1, 1, 0.18 + 0.35 * sz)
        cr.arc(x, y, 1.5 + 3.5 * sz, 0, 2 * math.pi)
        cr.fill()


class Particles:
    def __init__(self):
        self.p = np.zeros((0, 2))
        self.v = np.zeros((0, 2))
        self.life = np.zeros(0)
        self.col = np.zeros((0, 3))
        self.size = np.zeros(0)

    def burst(self, pts, vels, cols, size=6.0, life=1.2):
        self.p = np.vstack([self.p, pts])
        self.v = np.vstack([self.v, vels])
        self.life = np.concatenate([self.life, np.full(len(pts), life)])
        self.col = np.vstack([self.col, cols])
        self.size = np.concatenate([self.size, np.full(len(pts), size)])

    def step(self, dt, g=600.0):
        if not len(self.life):
            return
        self.v[:, 1] += g * dt
        self.v *= 0.995
        self.p += self.v * dt
        self.life -= dt
        keep = self.life > 0
        self.p, self.v, self.life = self.p[keep], self.v[keep], self.life[keep]
        self.col, self.size = self.col[keep], self.size[keep]

    def draw(self, cr):
        for (x, y), c, l, s in zip(self.p, self.col, self.life, self.size):
            a = min(1.0, l / 0.6)
            cr.set_source_rgba(c[0], c[1], c[2], a)
            cr.arc(x, y, s * (0.5 + 0.5 * a), 0, 2 * math.pi)
            cr.fill()


def confetti(parts: Particles, rng, pal, n=260, x=CX, y=CY, speed=1400):
    ang = rng.uniform(0, 2 * np.pi, n)
    sp = rng.uniform(0.2, 1.0, n) * speed
    vel = np.stack([np.cos(ang) * sp, np.sin(ang) * sp - 300], 1)
    pts = np.tile([x, y], (n, 1)) + rng.normal(0, 8, (n, 2))
    cols = np.array([pal_color(pal, u) for u in rng.uniform(0, 1, n)])
    parts.burst(pts, vel, cols, size=7, life=2.2)


# ------------------------------------------------------------------- background

_BG_CACHE: dict = {}


def background_surface(bg, cx=CX, cy=1000.0, r0=100.0, r1=1300.0):
    """The radial backdrop as a cached surface, with a fixed +-1 level dither so the dark
    gradient has no visible bands (8-bit video posterises smooth dark gradients)."""
    key = (tuple(round(c, 4) for c in bg), cx, cy, r0, r1)
    surf = _BG_CACHE.get(key)
    if surf is not None:
        return surf
    inner = np.array([min(1.0, c * 2.2 + 0.02) for c in bg])
    outer = np.array(bg, float)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    u = np.clip((np.hypot(xx + 0.5 - cx, yy + 0.5 - cy) - r0) / (r1 - r0), 0, 1)[..., None]
    rgb = (inner * (1 - u) + outer * u) * 255.0
    noise = np.random.default_rng(12345).random((H, W, 1)) + np.random.default_rng(54321).random((H, W, 1)) - 1.0
    rgb = np.clip(np.round(rgb + noise), 0, 255).astype(np.uint8)
    arr = np.empty((H, W, 4), np.uint8)
    arr[..., 0], arr[..., 1], arr[..., 2], arr[..., 3] = rgb[..., 2], rgb[..., 1], rgb[..., 0], 255  # BGRA
    surf = cairo.ImageSurface.create_for_data(memoryview(arr).cast("B"), cairo.FORMAT_ARGB32, W, H, W * 4)
    _BG_CACHE[key] = surf
    _BG_CACHE[(key, "buf")] = arr  # keep the pixel buffer alive as long as the surface
    return surf


# ------------------------------------------------------------------- video io

class VideoWriter:
    def __init__(self, path: str, audio_path: str | None = None):
        self.path = path
        self.tmp = path + ".silent.mp4"
        self.audio_path = audio_path
        self.proc = subprocess.Popen(
            ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgra",
             "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
             "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
             # aq-mode 3 spends bits on dark flat areas: no colour banding in the dark gradients
             "-x264-params", "aq-mode=3:aq-strength=0.9",
             "-movflags", "+faststart", self.tmp],
            stdin=subprocess.PIPE)
        self.surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, W, H)

    def ctx(self):
        return cairo.Context(self.surface)

    def push(self):
        self.surface.flush()
        self.proc.stdin.write(bytes(self.surface.get_data()))

    def close(self, audio_path: str):
        self.proc.stdin.close()
        self.proc.wait()
        subprocess.run(
            ["ffmpeg", "-y", "-loglevel", "error", "-i", self.tmp, "-i", audio_path,
             "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
             "-movflags", "+faststart", self.path], check=True)
        os.remove(self.tmp)
