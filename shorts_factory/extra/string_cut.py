"""String cut: a ball drops onto a stack of string layers, and every bounce snaps one whole
layer. Each layer holds MULT times the strings of the one above it (1, 3, 9, 27, ...), so the
first bounces cut a single string and the last one cuts a wall of thousands or millions. The
whole stack is in view from the first frame, the layer counts run down the left edge, and a
countdown of the strings left answers the title's question at the payoff: the last layer snapping.

Reference format (competitor scan 2026-12-23: 57 videos on 24 channels, median 88K views):
"every bounce cuts N times more strings". The look here is our own: a glowing well, strands
that swing down from both walls when they snap, a pop-up of each bounce's cut and a countdown.
"""
from __future__ import annotations

import math

import numpy as np

from engine import CX, CY, confetti, glow_circle, pal_color, text
from mechanics import Mechanic, TAU

NAME = "string_cut"
CATEGORY = "string_cut_multiply"
TUNE = ("g", 300.0, 8000.0)   # gravity: stronger gravity bounces faster and finishes sooner
TITLES = [
    "Can 1 ball cut all {N:,} strings? 😳",
    "How many strings does the last bounce cut? 👇",
    "×{M} strings every bounce. Can it finish? 🤯",
]

WL, WR = 170.0, 910.0          # the well's walls; Shorts' buttons sit right of x 960
Y_TOP, Y_BOT = 800.0, 1560.0   # the first layer's string at Y_TOP, the last layer ends at Y_BOT
LABEL_X = 95.0                 # layer counts run down the left edge
NDRAW = 40                     # strings drawn per layer at most; more read as a solid band
MIN_GAP = 4.5                  # px between two drawn strings
BALL_R = 24.0
STRAND_LIFE = 1.0              # a snapped strand swings down and fades out in this long
STRAND_G = 2600.0              # px/s^2 for the swing (visual only)
POPUP_S = 0.9
# layers per (multiplier, short?): enough bounces for the length window at about 1.0-1.5 s a hop.
# Doubling 22 layers is 4.2M strings in all; tripling 19 is 581M.
SIZES = {(2, True): (13, 14, 15), (3, True): (11, 12, 13),
         (2, False): (19, 20, 21, 22), (3, False): (17, 18, 19)}


def compact(n):
    """A layer's label: 6,561 / 59K / 1.6M / 387M / 1.2B."""
    if n < 10_000:
        return f"{n:,}"
    if n < 1_000_000:
        return f"{n // 1000:,}K"
    for unit, d in (("M", 1e6), ("B", 1e9)):
        v = n / d
        if v < 1000 or unit == "B":
            return (f"{v:.1f}" if v < 10 else f"{v:.0f}") + unit


def layer_counts(mult, layers):
    return [mult ** k for k in range(layers)]


class StringCut(Mechanic):
    substeps = 2

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        self.m = int(p["mult"])
        self.L = int(p["layers"])
        self.g = float(p["g"])
        self.hop = float(p["hop"])
        self.r = BALL_R
        self.counts = layer_counts(self.m, self.L)
        self.total = sum(self.counts)
        # a layer's band grows with its exponent (the log of its count): thin threads at the top,
        # walls of thousands at the bottom, and the whole stack fits Y_TOP..Y_BOT
        gap = max(5.0, min(16.0, 150.0 / self.L))
        unit = (Y_BOT - Y_TOP - gap * (self.L - 1)) / (self.L * (self.L + 1) / 2)
        self.bands = []
        y = Y_TOP
        for k in range(self.L):
            h = unit * (k + 1)
            self.bands.append((y, h))
            y += h + gap
        # strings drawn per layer: every one while they fit MIN_GAP apart, then a solid band
        self.ndraw = [max(1, min(c, NDRAW, 1 + int(h / MIN_GAP))) for c, (_, h) in zip(self.counts, self.bands)]
        self.cols = [pal_color(pal, 0.06 + 0.88 * k / max(1, self.L - 1)) for k in range(self.L)]
        self.next = 0             # the layer the ball lands on next
        self.cut = 0              # strings cut so far
        self.x = CX + float(rng.uniform(-150, 150))
        self.y = Y_TOP - 150.0
        self.vx = float(p["vx"])
        self.vy = 0.0
        self.finale_y = CY
        # drawing state only: none of it feeds back into the physics
        self.strands = np.zeros((0, 9))   # anchor x, anchor y, dir, length, angle, spin, age, layer, width
        self.popups = []                  # (t, x, y, label, rgb, size)
        self.flashes = []                 # (t, top, height)
        self.shake = (0.0, 0.0)           # (t, amplitude)
        self.trail = []
        self.last_draw_t = None

    def _ys(self, k):
        top, h = self.bands[k]
        n = self.ndraw[k]
        return [top] if n == 1 else list(np.linspace(top, top + h, n))

    def _width(self, k):
        n = self.ndraw[k]
        if n == 1:
            return 3.0
        return float(min(3.0, max(1.2, 0.45 * self.bands[k][1] / (n - 1))))

    # ------------------------------------------------------------ physics
    def step(self, dt, t):
        self.vy += self.g * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        if self.x - self.r < WL:
            self.x, self.vx = WL + self.r, abs(self.vx)
            self.play(t, None, 0.14, "pop")   # a soft tick off the wall
        elif self.x + self.r > WR:
            self.x, self.vx = WR - self.r, -abs(self.vx)
            self.play(t, None, 0.14, "pop")
        if self.done_t is not None:
            return True   # after the last layer the ball drops out of the open well
        top = self.bands[self.next][0]
        if self.vy > 0 and self.y + self.r >= top:
            self.y = top - self.r
            self.vy = -math.sqrt(2.0 * self.g * self.hop)
            self._snap(self.next, t)
            self.next += 1
            if self.next == self.L:
                self.done_t = t
                self.vy *= 0.7
                self.fanfare(t)
                if self.render:
                    confetti(self.parts, self.fx, self.pal, n=220, x=CX, y=Y_BOT - 160, speed=1200)
                return True
            # a nudge sideways, so the cuts land all over the width
            self.vx = float(np.clip(self.vx + self.rng.uniform(-70.0, 70.0), -320.0, 320.0))
            if abs(self.vx) < 90.0:
                self.vx = math.copysign(90.0, self.vx or 1.0)
        return False

    def _snap(self, k, t):
        c = self.counts[k]
        self.cut += c
        top, h = self.bands[k]
        if self.music.get("melody"):
            self.play(t, None, 0.6)   # one note of the song per cut
        else:   # a note that climbs two octaves over the stack
            self.play(t, int(round(k * 2 * len(self.music["scale"]) / max(1, self.L - 1))), 0.55)
        # then a run of snaps that grows with the layer: the strings giving way one after another
        for j in range(min(3 + 2 * k, 24)):
            self.play(t + 0.013 * (j + 1), None, 0.24 + 0.03 * min(k, 6), "pop")
        if c >= 100 and self.render:   # big layers land with a thump
            self.events.append((t, 60.0, min(0.6, 0.12 * math.log10(c)), "boom"))
        if not self.render:
            return
        xc = self.x
        width = self._width(k)
        rows = []
        for y in self._ys(k):
            for ax, d, length in ((WL, 1.0, xc - WL), (WR, -1.0, WR - xc)):
                rows.append([ax, y, d, max(8.0, length), 0.0, self.fx.uniform(1.5, 4.0), 0.0, k, width])
        self.strands = np.vstack([self.strands, np.array(rows)])
        label = f"{c:,}"
        light = tuple(0.45 * v + 0.55 for v in self.cols[k])   # readable on the dark background
        # just under the cut, where the layer was: the ball flies up out of it, the count stays readable
        self.popups.append((t, xc, top + 34.0, label, light, min(100.0, 54.0 + 6.0 * len(label))))
        self.flashes.append((t, top, max(h, 6.0)))
        if c >= 100:
            self.shake = (t, min(12.0, 2.0 * math.log10(c)))
        npart = int(min(170, 10 + 12 * math.log2(c + 1)))
        ang = self.fx.uniform(0, TAU, npart)
        sp = self.fx.uniform(150, 650, npart)
        pts = np.stack([np.full(npart, xc), self.fx.uniform(top, top + max(h, 4.0), npart)], 1)
        self.parts.burst(pts, np.stack([np.cos(ang) * sp, np.sin(ang) * sp], 1),
                         np.tile(self.cols[k], (npart, 1)), size=3, life=0.6)

    def check(self, t):
        if self.done_t is None:
            out = self.x < WL - 1.0 or self.x > WR + 1.0
            self.sanity.worst("outside_wall", 1.0 if out else 0.0)

    # ------------------------------------------------------------ drawing
    def _move_strands(self, dt):
        s = self.strands
        if not len(s) or dt <= 0:
            return
        # a rod hinged at the wall: angular acceleration 3g/(2L) cos(angle), lightly damped
        acc = 1.5 * STRAND_G / s[:, 3] * np.cos(s[:, 4]) - 2.5 * s[:, 5]
        s[:, 5] += acc * dt
        s[:, 4] += s[:, 5] * dt
        down = s[:, 4] > math.pi / 2   # hanging straight down: a small bounce, never through the wall
        s[down, 4] = math.pi / 2
        s[down, 5] *= -0.25
        s[:, 6] += dt
        self.strands = s[s[:, 6] < STRAND_LIFE]

    def draw(self, cr, t):
        dtv = 0.0 if self.last_draw_t is None else max(0.0, min(0.05, t - self.last_draw_t))
        self.last_draw_t = t
        self._move_strands(dtv)
        st, amp = self.shake
        age = t - st
        shaken = amp > 0 and 0 <= age < 0.25
        if shaken:
            a = amp * (1 - age / 0.25)
            cr.save()
            cr.translate(self.fx.uniform(-a, a), self.fx.uniform(-a, a))
        self._well(cr)
        self._layers(cr)
        self._strands(cr)
        for t0, top, h in self.flashes:
            f = (t - t0) / 0.15
            if 0 <= f < 1:
                cr.set_source_rgba(1, 1, 1, 0.55 * (1 - f))
                cr.rectangle(WL, top - 3, WR - WL, h + 6)
                cr.fill()
        self._ball(cr)
        self._popups(cr, t)
        self._labels(cr)
        if shaken:
            cr.restore()

    def _well(self, cr):
        cr.set_line_width(6)
        cr.set_source_rgba(1, 1, 1, 0.85)
        for x in (WL - 3, WR + 3):
            cr.move_to(x, Y_TOP - 70)
            cr.line_to(x, Y_BOT + 14)
        cr.stroke()
        for x in (WL - 3, WR + 3):
            for y in (Y_TOP - 70, Y_BOT + 14):
                cr.arc(x, y, 5, 0, TAU)
                cr.fill()

    def _layers(self, cr):
        for k in range(self.next, self.L):
            top, h = self.bands[k]
            c, col, n = self.counts[k], self.cols[k], self.ndraw[k]
            if c > n:   # more strings than we draw: a solid wall behind them
                cr.set_source_rgba(*col, min(0.55, 0.12 * math.log10(c)))
                cr.rectangle(WL, top, WR - WL, h)
                cr.fill()
            cr.set_source_rgba(*col, 0.95)
            cr.set_line_width(self._width(k))
            ys = self._ys(k)
            for y in ys:
                cr.move_to(WL, y)
                cr.line_to(WR, y)
            cr.stroke()
            if n <= 12 and c == n:   # pegs where each string is tied
                for y in ys:
                    for x in (WL, WR):
                        cr.arc(x, y, 3.5, 0, TAU)
                        cr.fill()

    def _strands(self, cr):
        for ax, ay, d, length, ang, _, age, k, width in self.strands:
            a = min(1.0, (STRAND_LIFE - age) / 0.55)
            if a <= 0:
                continue
            cr.set_source_rgba(*self.cols[int(k)], 0.95 * a)
            cr.set_line_width(width)
            cr.move_to(ax, ay)
            cr.line_to(ax + d * length * math.cos(ang), ay + length * math.sin(ang))
            cr.stroke()

    def _ball(self, cr):
        self.trail.append((self.x, self.y))
        self.trail = self.trail[-8:]
        for j, (x, y) in enumerate(self.trail[:-1]):
            f = (j + 1) / len(self.trail)
            cr.set_source_rgba(1, 1, 1, 0.18 * f)
            cr.arc(x, y, self.r * (0.45 + 0.4 * f), 0, TAU)
            cr.fill()
        glow_circle(cr, self.x, self.y, self.r, (1.0, 1.0, 1.0))

    def _popups(self, cr, t):
        for t0, x, y, label, col, size in self.popups:
            f = (t - t0) / POPUP_S
            if not 0 <= f < 1:
                continue
            s = size * (1 + 0.3 * math.exp(-(t - t0) * 10))
            half = 0.32 * s * len(label)
            xx = min(max(x, WL + half), WR - half)
            text(cr, label, xx, y - 50 * f, s, col, 1 - f * f, outline=s * 0.12)

    def _labels(self, cr):
        """Layer counts down the left edge, biggest first so they always show; the layer the ball
        lands on next is the big white one."""
        nxt = self.bands[self.next][0] + self.bands[self.next][1] / 2 if self.next < self.L else None
        last = None
        for k in range(self.L - 1, self.next, -1):
            top, h = self.bands[k]
            y = top + h / 2
            if last is not None and last - y < 34 or nxt is not None and y - nxt < 40:
                continue
            text(cr, compact(self.counts[k]), LABEL_X, y, 30, self.cols[k], 0.95)
            last = y
        if nxt is not None:
            text(cr, compact(self.counts[self.next]), LABEL_X, nxt, 38, (1, 1, 1), 1.0)

    def hud(self, cr, t):
        left = self.total - self.cut
        s = f"{left:,}"
        text(cr, s, CX, 405, 112 if len(s) <= 7 else 96)
        text(cr, "STRINGS LEFT", CX, 472, 32, (0.8, 0.8, 0.85))
        text(cr, f"×{self.m} EVERY BOUNCE", CX, 518, 28, (0.95, 0.82, 0.45))

    def finale_text(self):
        return f"{self.total:,} CUT!"


CLASS = StringCut


def sample(rng, winter=False):
    p = {"mult": int(rng.choice([2, 3])), "size": int(rng.integers(0, 4)),
         "hop": float(rng.uniform(170.0, 210.0)), "g": float(rng.uniform(1300.0, 1900.0)),
         "vx": float(rng.uniform(140.0, 280.0) * rng.choice([-1, 1]))}
    p["title_fill"] = {"M": p["mult"]}
    key = (p["mult"], p["size"], round(p["hop"], -1))
    return p, key


def adjust(p, rng, window, short, winter):
    sizes = SIZES[(p["mult"], bool(short))]
    p["layers"] = int(sizes[p["size"] % len(sizes)])
    p["target"] = sum(layer_counts(p["mult"], p["layers"]))
    if not short:
        p["g"] *= 0.55   # about 1.4 s a hop: the tuner starts near the long window
