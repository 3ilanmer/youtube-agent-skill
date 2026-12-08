"""Rising cut: a laser slices a solid shape again and again until it is a mosaic of
N pieces, then the pieces explode.

Every cut is a straight line swept across the shape by a glowing blade; each convex
piece the blade passes is split along the line (half-plane clipping), the two halves
get a tiny push apart along the cut normal and spring back, so the cracks show.
Concave shapes (star, heart) start as a few convex parts. Cuts speed up over time;
the counter stops exactly on the target piece count (mid-sweep), which is the payoff.
"""
from __future__ import annotations

import math

import numpy as np

from engine import CX, CY, W, H, confetti, pal_color, text
from mechanics import Mechanic, TAU

NAME = "cut_crush"

HOOKS = [
    "How many cuts to make {target} pieces?",
    "1 {shape}. {target} pieces. Guess the cuts!",
    "Wait for piece #{target}",
    "Cut until it hits {target} pieces",
    "Will it still look like a {shape}?",
    "Guess how many cuts it takes",
]
TAGS = ["#satisfying", "#oddlysatisfying", "#asmr", "#simulation", "#shorts"]
TUNE = ("speed", 0.12, 9.0)
TARGET = (25.0, 33.0)

SHAPES = ["circle", "square", "star", "heart", "hexagon"]
STYLES = ["random", "rotating", "grid"]
COLOURS = ["position", "area", "random", "rings"]
GOLD = 0.6180339887


# ------------------------------------------------------------------ geometry

def _hull(pts):
    pts = sorted(map(tuple, pts))
    if len(pts) < 3:
        return np.array(pts, float)

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lo, up = [], []
    for p in pts:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(pts):
        while len(up) >= 2 and cross(up[-2], up[-1], p) <= 0:
            up.pop()
        up.append(p)
    return np.array(lo[:-1] + up[:-1], float)


def _area(P):
    x, y = P[:, 0], P[:, 1]
    return 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def _centroid(P):
    x, y = P[:, 0], P[:, 1]
    x1, y1 = np.roll(x, -1), np.roll(y, -1)
    c = x * y1 - x1 * y
    a = c.sum() / 2
    if abs(a) < 1e-9:
        return P.mean(0)
    return np.array([((x + x1) * c).sum(), ((y + y1) * c).sum()]) / (6 * a)


def _split(P, p0, n):
    """Clip convex polygon P by the line through p0 with normal n -> (pos, neg) or None."""
    s = (P - p0) @ n
    if s.max() <= 0.5 or s.min() >= -0.5:
        return None
    pos, neg = [], []
    k = len(P)
    for i in range(k):
        a, b = P[i], P[(i + 1) % k]
        sa, sb = s[i], s[(i + 1) % k]
        if sa >= 0:
            pos.append(a)
        if sa <= 0:
            neg.append(a)
        if (sa > 0 and sb < 0) or (sa < 0 and sb > 0):
            q = a + (b - a) * (sa / (sa - sb))
            pos.append(q)
            neg.append(q)
    if len(pos) < 3 or len(neg) < 3:
        return None
    A, B = np.array(pos), np.array(neg)
    if _area(A) < 1.0 or _area(B) < 1.0:
        return None
    return A, B


def _shape_parts(shape):
    """Convex parts (absolute coords) of the starting shape and its outline."""
    c = np.array([CX, CY])
    if shape == "circle":
        a = np.linspace(0, TAU, 72, endpoint=False)
        P = c + 430 * np.stack([np.cos(a), np.sin(a)], 1)
        return [P], P
    if shape == "hexagon":
        a = np.linspace(0, TAU, 6, endpoint=False) + TAU / 12
        P = c + 455 * np.stack([np.cos(a), np.sin(a)], 1)
        return [P], P
    if shape == "square":
        h, r = 370.0, 80.0
        pts = []
        for (sx, sy), a0 in (((1, 1), 0.0), ((-1, 1), TAU / 4), ((-1, -1), TAU / 2), ((1, -1), 3 * TAU / 4)):
            for a in np.linspace(a0, a0 + TAU / 4, 8):
                pts.append((sx * (h - r) + r * math.cos(a), sy * (h - r) + r * math.sin(a)))
        P = c + np.array(pts)
        return [P], P
    if shape == "star":
        Ro, Ri = 480.0, 215.0
        outline, parts = [], []
        for k in range(5):
            ao = -TAU / 4 + k * TAU / 5
            outline.append((math.cos(ao) * Ro, math.sin(ao) * Ro + 30))
            ai = ao + TAU / 10
            outline.append((math.cos(ai) * Ri, math.sin(ai) * Ri + 30))
        outline = np.array(outline)
        ctr = np.array([0.0, 30.0])
        for k in range(5):
            prev = outline[(2 * k - 1) % 10]
            parts.append(c + np.array([ctr, prev, outline[2 * k], outline[2 * k + 1]]))
        return parts, c + outline
    # heart
    t = np.linspace(0, TAU, 120, endpoint=False)
    x = 16 * np.sin(t) ** 3
    y = -(13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t))
    s = 27.0
    P = np.stack([x * s, (y - 2.5) * s], 1)
    left = _hull(np.vstack([P[P[:, 0] <= 0], [[0, -5 * s - 2.5 * s], [0, 17 * s - 2.5 * s]]]))
    right = _hull(np.vstack([P[P[:, 0] >= 0], [[0, -5 * s - 2.5 * s], [0, 17 * s - 2.5 * s]]]))
    return [c + left, c + right], c + P


# ------------------------------------------------------------------ mechanic

class CutCrush(Mechanic):
    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        self.target = int(p["target"])
        self.style = p["style"]
        self.cmode = p["colour"]
        self.xmas = p.get("theme") == "xmas"
        parts, self.outline = _shape_parts(p["shape"])
        self.C = np.array([CX, CY])
        self.ext = float(np.max(np.hypot(*(self.outline - self.C).T)))
        self.A0 = sum(_area(q) for q in parts)
        self.polys = list(parts)
        self.cen = np.array([_centroid(q) for q in parts])
        self.rad = np.array([np.max(np.hypot(*(q - c).T)) for q, c in zip(parts, self.cen)])
        n = len(parts)
        self.D = np.zeros((n, 2))
        self.V = np.zeros((n, 2))
        self.flash = np.zeros(n)
        self.cidx = list(range(n))
        self.col = [self._colour(i) for i in range(n)]
        self.cuts = 0
        self.next_cut = 0.0
        self.cut = None  # active sweep
        self.base_ang = float(rng.uniform(0, math.pi))
        self.expand = 0.0
        # finale
        self.ang = None
        self.w = None

    # colouring -------------------------------------------------------
    def _colour(self, i):
        c = self.cen[i] - self.C
        if self.cmode == "position":
            u = (math.atan2(c[1], c[0]) / TAU + 0.5 + 0.35 * math.hypot(*c) / self.ext) % 1.0
            u = 1 - abs(2 * u - 1)
        elif self.cmode == "area":
            a = max(_area(self.polys[i]), 1e-3)
            u = min(1.0, max(0.0, math.log(self.A0 / a) / math.log(self.target * 4)))
        elif self.cmode == "rings":
            u = (math.hypot(*c) / self.ext * 2.2) % 1.0
            u = 1 - abs(2 * u - 1)
        else:
            u = (self.cidx[i] * GOLD) % 1.0
        rgb = pal_color(self.pal, u)
        if self.xmas:
            rgb = ((0.9, 0.12, 0.15), (0.1, 0.7, 0.3), (1.0, 0.85, 0.3), (0.95, 0.95, 1.0))[self.cidx[i] % 4]
        return rgb

    # cuts ------------------------------------------------------------
    def rate(self, t):
        return self.p["speed"] * (0.75 + 0.035 * t)

    def _new_cut(self, t):
        k = self.cuts
        rng = self.rng
        if self.style == "grid":
            ang = self.base_ang + (math.pi / 2 if k % 2 else 0.0) + rng.uniform(-0.04, 0.04)
            off = rng.uniform(-0.8, 0.8) * self.ext * 0.85
        elif self.style == "rotating":
            ang = self.base_ang + k * math.pi * GOLD * 1.0 + rng.uniform(-0.1, 0.1)
            off = rng.uniform(-0.55, 0.55) * self.ext
        else:
            ang = rng.uniform(0, math.pi)
            off = rng.uniform(-0.6, 0.6) * self.ext
        u = np.array([math.cos(ang), math.sin(ang)])
        if rng.random() < 0.5:
            u = -u
        nrm = np.array([-u[1], u[0]])
        p0 = self.C + nrm * off
        dur = min(0.42, 0.75 / self.rate(t))
        # pieces crossed by the line, ordered along the blade direction
        d = (self.cen - p0) @ nrm
        cand = np.nonzero(np.abs(d) < self.rad)[0]
        queue = []
        for i in cand:
            P = self.polys[i]
            sd = (P - p0) @ nrm
            Q = np.roll(P, -1, 0)
            sq = np.roll(sd, -1)
            x = (sd > 0) != (sq > 0)
            if not x.any():
                continue
            k = sd[x] / (sd[x] - sq[x])
            pr = ((P[x] + (Q[x] - P[x]) * k[:, None]) - p0) @ u
            queue.append((float(pr.min()), float(pr.max()), int(i)))
        queue.sort(key=lambda e: e[0] + e[1])
        if queue:
            s0 = min(e[0] for e in queue) - 30.0
            s1 = max(e[1] for e in queue) + 30.0
        else:
            s0, s1 = -self.ext, self.ext
        # split each piece when the blade tip reaches the middle of its chord
        queue = [(0.5 * (a + b), i) for a, b, i in queue]
        self.cut = {"t0": t, "dur": dur, "p0": p0, "u": u, "n": nrm, "queue": queue, "qi": 0, "end": None,
                    "s0": s0, "s1": s1}
        self.cuts += 1
        self.play(t, None, 0.6)
        self.play(t, 7, 0.22, "pop")
        self.next_cut = t + 1.0 / self.rate(t)

    def _tip(self, t):
        c = self.cut
        k = min(1.0, (t - c["t0"]) / c["dur"])
        k = 1 - (1 - k) ** 1.6
        return c["s0"] + (c["s1"] - c["s0"]) * k

    def _do_split(self, i, t):
        c = self.cut
        r = _split(self.polys[i], c["p0"], c["n"])
        if r is None:
            return False
        A, B = r
        j = len(self.polys)
        self.polys[i] = A
        self.polys.append(B)
        ca, cb = _centroid(A), _centroid(B)
        self.cen[i] = ca
        self.cen = np.vstack([self.cen, cb])
        self.rad[i] = np.max(np.hypot(*(A - ca).T))
        self.rad = np.append(self.rad, np.max(np.hypot(*(B - cb).T)))
        kick = 110.0
        self.D = np.vstack([self.D, self.D[i]])
        self.V = np.vstack([self.V, self.V[i] - c["n"] * kick])
        self.V[i] += c["n"] * kick
        self.flash[i] = 1.0
        self.flash = np.append(self.flash, 1.0)
        self.cidx.append(j)
        self.col[i] = self._colour(i)
        self.col.append(self._colour(j))
        if self.render and self.fx.random() < 0.5:
            q = c["p0"] + c["u"] * self._tip(t)
            n = 3
            ang = self.fx.uniform(0, TAU, n)
            sp = self.fx.uniform(150, 520, n)
            vel = np.stack([np.cos(ang) * sp, np.sin(ang) * sp - 120], 1)
            self.parts.burst(np.tile(q, (n, 1)), vel, np.tile((1.0, 0.95, 0.8), (n, 1)), size=3.5, life=0.45)
        return True

    def step(self, dt, t):
        if self.done_t is not None:
            self._explode_step(dt)
            return False
        # springs: pieces settle on a slowly opening mosaic
        prog = min(1.0, len(self.polys) / self.target)
        self.expand = 0.012 + 0.03 * prog
        rest = (self.cen - self.C) * self.expand
        self.V += (-160.0 * (self.D - rest) - 13.0 * self.V) * dt
        self.D += self.V * dt
        self.flash *= math.exp(-7.0 * dt)
        if self.cut is None and t >= self.next_cut:
            self._new_cut(t)
        c = self.cut
        if c is not None:
            tip = self._tip(t)
            q = c["queue"]
            while c["qi"] < len(q) and q[c["qi"]][0] <= tip:
                if self._do_split(q[c["qi"]][1], t) and len(self.polys) >= self.target:
                    return self._payoff(t)
                c["qi"] += 1
            if t - c["t0"] >= c["dur"]:
                if c["end"] is None:
                    c["end"] = t
                    while c["qi"] < len(q):
                        if self._do_split(q[c["qi"]][1], t) and len(self.polys) >= self.target:
                            return self._payoff(t)
                        c["qi"] += 1
                if t - c["end"] > 0.12 or t >= self.next_cut:
                    self.cut = None
        return False

    def _payoff(self, t):
        self.done_t = t
        self.cut_end_t = t
        n = len(self.polys)
        rel = self.cen + self.D - self.C
        d = np.hypot(rel[:, 0], rel[:, 1])[:, None] + 1e-6
        sp = self.rng.uniform(250, 900, (n, 1))
        self.V_boom = rel / d * sp + self.rng.normal(0, 90, (n, 2)) + np.array([0, -380.0])
        self.V = np.zeros((n, 2))
        self.hold = 0.35  # the finished mosaic flashes for a beat, then bursts
        self.flash[:] = 0.6
        self.ang = np.zeros(n)
        self.w = self.rng.uniform(-7, 7, n)
        self.fanfare(t)
        self.play(t, None, 0.6, "pop")
        return True

    def _explode_step(self, dt):
        if self.hold > 0:
            self.hold -= dt
            if self.hold <= 0:
                self.V = self.V_boom
                self.flash[:] = 0.6
                if self.render:
                    confetti(self.parts, self.fx, self.pal, 220)
            return
        self.V[:, 1] += 1100.0 * dt
        self.D += self.V * dt
        self.ang += self.w * dt
        self.flash *= math.exp(-5.0 * dt)

    # drawing ---------------------------------------------------------
    def draw(self, cr, t):
        done = self.done_t is not None
        # soft halo of the original silhouette
        if not done or t - self.done_t < 0.7:
            a = 1.0 if not done else min(1.0, 1 - (t - self.done_t - 0.35) / 0.35)
            rgb = pal_color(self.pal, 0.5)
            cr.set_line_join(1)
            for lw, al in ((70, 0.05), (34, 0.08), (14, 0.12)):
                cr.set_line_width(lw)
                cr.set_source_rgba(*rgb, al * a)
                cr.move_to(*self.outline[0])
                for x, y in self.outline[1:]:
                    cr.line_to(x, y)
                cr.close_path()
                cr.stroke()
        n = len(self.polys)
        bg = self.pal["bg"]
        crack = max(1.3, 3.2 - 0.6 * math.log10(max(n, 1)))
        cr.set_line_join(1)
        for i in range(n):
            P = self.polys[i]
            if done:
                cc = self.cen[i]
                ca, sa = math.cos(self.ang[i]), math.sin(self.ang[i])
                Q = P - cc
                P = cc + np.stack([Q[:, 0] * ca - Q[:, 1] * sa, Q[:, 0] * sa + Q[:, 1] * ca], 1) + self.D[i]
                c = self.cen[i] + self.D[i]
                if not (-80 < c[0] < W + 80 and -80 < c[1] < H + 80):
                    continue
            else:
                P = P + self.D[i]
            f = self.flash[i] * 0.65
            r, g, b = self.col[i]
            cr.set_source_rgb(r + (1 - r) * f, g + (1 - g) * f, b + (1 - b) * f)
            cr.move_to(*P[0])
            for x, y in P[1:]:
                cr.line_to(x, y)
            cr.close_path()
            cr.fill_preserve()
            cr.new_sub_path()
            cr.set_source_rgba(bg[0], bg[1], bg[2], 0.9)
            cr.set_line_width(crack)
            cr.stroke()
        if not done:
            self._draw_laser(cr, t)

    def _draw_laser(self, cr, t):
        c = self.cut
        cr.set_line_cap(1)
        # thin guide line for the upcoming / current cut
        if c is None:
            return
        p0, u = c["p0"], c["u"]
        a0 = p0 + u * (c["s0"] - 40)
        a1 = p0 + u * (c["s1"] + 40)
        cr.save()
        cr.rectangle(0, 540, W, 1030)
        cr.clip()
        fade = 1.0 if c["end"] is None else max(0.0, 1 - (t - c["end"]) / 0.12)
        cr.set_source_rgba(1, 1, 1, 0.14 * fade)
        cr.set_line_width(2)
        cr.set_dash([14, 12])
        cr.move_to(*a0)
        cr.line_to(*a1)
        cr.stroke()
        cr.set_dash([])
        tip = p0 + u * self._tip(t)
        glow = (1.0, 0.25, 0.35) if self.xmas else pal_color(self.pal, 0.15)
        for lw, col, al in ((30, glow, 0.16), (14, glow, 0.4), (6, (1, 1, 1), 0.95)):
            cr.set_line_width(lw)
            cr.set_source_rgba(*col, al * fade)
            cr.move_to(*a0)
            cr.line_to(*tip)
            cr.stroke()
        if c["end"] is None:
            for r, al in ((34, 0.15), (18, 0.35), (8, 1.0)):
                cr.set_source_rgba(*(glow if r > 10 else (1, 1, 1)), al)
                cr.arc(*tip, r, 0, TAU)
                cr.fill()
        cr.restore()

    def hud(self, cr, t):
        n = min(len(self.polys), self.target)
        text(cr, f"{n}", CX, 405, 120)
        text(cr, f"PIECES / {self.target}", CX, 475, 34, (0.8, 0.8, 0.85))
        text(cr, f"CUTS: {self.cuts}", CX, 1545, 40, (1, 1, 1), 0.8)

    def finale_text(self):
        return f"{self.target} PIECES!"


CLASS = CutCrush


CATEGORY = "crush_cut_saw"
TITLES = ["Cutting it into {N} pieces 😳", "How many cuts for {N} pieces? 🤔", "1 shape, {N} pieces 🤯"]


def adjust(p, rng, window, short, winter):
    if short:  # 12-20 s variant: fewer pieces, same look
        p["target"] = int(rng.choice([100, 128, 200, 256]))
        p["speed"] = float(0.06 * math.sqrt(p["target"]) * 1.8)


def sample(rng):
    target = int(rng.choice([256, 300, 365, 400, 500, 512, 666, 777, 999, 1000]))
    shape = str(rng.choice(SHAPES))
    style = str(rng.choice(STYLES, p=[0.45, 0.35, 0.2]))
    colour = str(rng.choice(COLOURS))
    # cuts needed grow ~ sqrt(target); start the tuner close to the answer
    speed = float(0.06 * math.sqrt(target) * (1.25 if style == "grid" else 1.0) * rng.uniform(0.9, 1.1))
    p = {"target": target, "shape": shape, "style": style, "colour": colour, "speed": speed}
    return p, (target, shape, style, colour)
