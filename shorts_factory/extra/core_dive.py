"""Core dive: gravity pulls the ball INWARD, toward a glowing core behind 6-10 rotating
rings. Every ring has one gap; the ball has to drop through all of them to reach the
core. A ball that bounces back out through the ring above loses a level, which is
where most of the tension comes from ("NO! it went back").

Built for the format that is winning right now in the niche ("Can the ball reach
the centre?" spiral videos, 0.4-1.9M views in Oct-Dec 2026), with our own look:
radial gravity, rotating gap rings, a live RINGS LEFT counter, a pulsing core that
explodes at the payoff.

The run is deterministic for a seed. __init__ pre-runs up to 40 launch variations
(on self.rng only, so the tuning run and the render match) and keeps the most
dramatic one that lands in the length window: most setbacks, then latest finish.
"""
from __future__ import annotations

import math
import random

import cairo
import numpy as np

from engine import CX, CY, FPS, confetti, pal_color, text
from mechanics import Mechanic, TAU
from physics import gap_half_angle, ring_contact, ring_overlap

from extra._teams import TEAMS, ball as draw_ball, chips, pick_teams

NAME = "core_dive"
CATEGORY = "spiral_reach_center"
TUNE = ("gap", 40.0, 260.0)   # px gap width: a wider gap gets the ball in sooner
TITLES = ["Can the ball reach the center? 🤔", "{N} rings to the center. Can it? 😳",
          "Guess when it reaches the center 👇"]

LW = 12.0
R_OUT = 470.0
CORE = 58.0
CAPR = LW * 0.7   # the glowing gap edges are solid posts; the gap is the clear space between them


def _wrap(a):
    return (a + math.pi) % TAU - math.pi


def sample(rng, winter=False):
    rings = int(rng.choice([6, 7, 8, 9, 10]))
    p = {
        "rings": rings, "target": rings, "balls": 1,
        "gap": float(rng.uniform(70, 110)),
        "gravity": float(rng.uniform(900, 1400)),
        "vmin": float(rng.uniform(480, 620)),
        "omega": float(rng.uniform(0.55, 1.1)),
        "alternate": bool(rng.random() < 0.7),
        "back_out": bool(rng.random() < 0.75),
    }
    key = (rings, p["alternate"], p["back_out"])
    return p, key


def adjust(p, rng, window, short, winter):
    p["aim"] = [float(window[0]) + 0.8, float(window[1]) - 0.4]
    if short:
        p["rings"] = p["target"] = min(p["rings"], 5)
        p["gap"] = float(rng.uniform(55, 80))


class _Sim:
    """Pure physics for 1-4 balls. step() returns the index of the first ball that hits the core."""

    def __init__(self, p, seed):
        rr = random.Random(seed)
        n = p["rings"]
        self.n = n
        # ring i (0 = outermost); the core sits inside ring n-1
        self.R = [CORE + (R_OUT - CORE) * (n - i) / (n + 1) for i in range(n)]
        sp = (R_OUT - CORE) / (n + 1)
        self.br = min(17.0, sp * 0.30)
        gap = max(p["gap"], 2 * self.br + 10)
        self.gap = gap
        self.h = [gap_half_angle(R, gap, CAPR) for R in self.R]
        self.om, self.ph = [], []
        sgn = 1.0
        for i in range(n):
            self.om.append(p["omega"] * (1 + 0.18 * (i % 3)) * sgn * (1 + 0.6 * i / n))
            self.ph.append(rr.uniform(0, TAU))
            if p["alternate"]:
                sgn = -sgn
        self.g = p["gravity"]
        self.vmin = p["vmin"]
        self.vmax = p["vmin"] * 1.9
        self.back_out = p["back_out"]
        self.balls = []
        nb = p["balls"]
        a0 = rr.uniform(0, TAU)
        for k in range(nb):
            a = a0 + TAU * k / nb + rr.uniform(-0.2, 0.2)
            d = (R_OUT + self.R[0]) / 2
            v = rr.uniform(300, 600)
            va = rr.uniform(0, TAU)
            self.balls.append({"x": CX + math.cos(a) * d, "y": CY + math.sin(a) * d,
                               "vx": math.cos(va) * v, "vy": math.sin(va) * v, "c": 0, "best": 0,
                               "setbacks": 0, "jit": random.Random(rr.random()), "sealed": True})
        self.events = []   # (kind, ball, ring) since the last step
        self.winner = None

    def gap_angle(self, i, t):
        return self.ph[i] + self.om[i] * t

    def walls(self, c):
        outer = R_OUT if c == 0 else self.R[c - 1]
        inner = self.R[c] if c < self.n else CORE
        return outer, inner

    def _kick(self, b):
        """After a wall hit: a little angular jitter and the speed kept inside [vmin, vmax]."""
        j = b["jit"].uniform(-0.22, 0.22)
        cj, sj = math.cos(j), math.sin(j)
        b["vx"], b["vy"] = cj * b["vx"] - sj * b["vy"], sj * b["vx"] + cj * b["vy"]
        s = math.hypot(b["vx"], b["vy"])
        k = min(max(s, self.vmin), self.vmax) / max(s, 1e-6)
        b["vx"] *= k
        b["vy"] *= k

    def _ring(self, b, i, t, solid=False):
        """Contact with ring i (i = -1: the outer containment wall). Returns (kind, bounced)."""
        if i < 0:
            R, gc, h, om, solid = R_OUT, 0.0, 0.0, 0.0, True
        else:
            R, gc, h, om = self.R[i], self.gap_angle(i, t), self.h[i], self.om[i]
        x, y, vx, vy, kind = ring_contact(b["x"], b["y"], b["vx"], b["vy"], self.br, CX, CY, R, LW, gc, h,
                                          omega=om, cap_r=CAPR, solid=solid)
        bounced = kind is not None and (vx != b["vx"] or vy != b["vy"])
        b["x"], b["y"], b["vx"], b["vy"] = x, y, vx, vy
        if bounced:
            self._kick(b)
        return kind, bounced

    def ring_solid(self, b, i):
        """The ring just behind the ball closes once the ball is clear of it (no back-out runs)."""
        return (not self.back_out) and i == b["c"] - 1 and b["sealed"]

    def step(self, dt, t):
        self.events = []
        r = self.br
        for i, b in enumerate(self.balls):
            dx, dy = b["x"] - CX, b["y"] - CY
            d = math.hypot(dx, dy) or 1e-6
            nx, ny = dx / d, dy / d
            b["vx"] -= self.g * nx * dt
            b["vy"] -= self.g * ny * dt
            b["x"] += b["vx"] * dt
            b["y"] += b["vy"] * dt
            c = b["c"]
            if c == self.n:
                d = math.hypot(b["x"] - CX, b["y"] - CY)
                if d - r <= CORE:
                    if self.winner is None:
                        self.winner = i
                        self.events.append(("core", i, c))
                    continue
            else:
                # inner ring: its gap is the way in, its gap edges are solid posts
                kind, hit = self._ring(b, c, t)
                d = math.hypot(b["x"] - CX, b["y"] - CY)
                if d < self.R[c]:   # the centre is through the gap
                    b["c"] += 1
                    b["best"] = max(b["best"], b["c"])
                    b["sealed"] = False
                    self.events.append(("through", i, c))
                    continue
                if hit:
                    ang = math.atan2(b["y"] - CY, b["x"] - CX)
                    near = kind == "cap" or abs(_wrap(ang - self.gap_angle(c, t))) < self.h[c] + 0.12
                    self.events.append(("near" if near else "bounce", i, c))
            # outer ring (or the containment wall)
            o = c - 1
            if o >= 0 and not b["sealed"]:
                d = math.hypot(b["x"] - CX, b["y"] - CY)
                b["sealed"] = d + r < self.R[o] - LW / 2 - 1
            kind, hit = self._ring(b, o, t, solid=o >= 0 and self.ring_solid(b, o))
            if o >= 0 and self.back_out:
                d = math.hypot(b["x"] - CX, b["y"] - CY)
                if d > self.R[o]:   # the centre slipped back out through the gap
                    b["c"] -= 1
                    b["setbacks"] += 1
                    self.events.append(("setback", i, o))
                    continue
            if hit:
                self.events.append(("bounce", i, c))
        # balls bounce off each other (equal mass, elastic)
        bs = self.balls
        for i in range(len(bs)):
            for j in range(i + 1, len(bs)):
                a, c_ = bs[i], bs[j]
                dx, dy = c_["x"] - a["x"], c_["y"] - a["y"]
                dd = math.hypot(dx, dy)
                if dd >= 2 * r or dd < 1e-9:
                    continue
                nx, ny = dx / dd, dy / dd
                rel = (c_["vx"] - a["vx"]) * nx + (c_["vy"] - a["vy"]) * ny
                if rel < 0:
                    a["vx"] += rel * nx
                    a["vy"] += rel * ny
                    c_["vx"] -= rel * nx
                    c_["vy"] -= rel * ny
                push = (2 * r - dd) / 2
                a["x"] -= nx * push
                a["y"] -= ny * push
                c_["x"] += nx * push
                c_["y"] += ny * push
        return self.winner


def _presim(p, seed, tmax, sub):
    sim = _Sim(p, seed)
    dt = 1.0 / (FPS * sub)
    frame = 0
    while True:
        t0 = frame / FPS
        if t0 > tmax:
            return None, None, sim
        for s in range(sub):
            if sim.step(dt, t0 + s * dt) is not None:
                return sim.winner, t0 + s * dt, sim
        frame += 1


def _lead_changes(p, seed, tmax, sub):
    """Race drama: how often the leader changes (only computed for picked candidates)."""
    sim = _Sim(p, seed)
    dt = 1.0 / (FPS * sub)
    lead, changes, frame = None, 0, 0
    while frame / FPS <= tmax:
        for s in range(sub):
            if sim.step(dt, frame / FPS + s * dt) is not None:
                return changes
        best = max(b["c"] for b in sim.balls)
        leaders = [i for i, b in enumerate(sim.balls) if b["c"] == best]
        if len(leaders) == 1 and leaders[0] != lead:
            if lead is not None:
                changes += 1
            lead = leaders[0]
        frame += 1
    return changes


class CoreDive(Mechanic):
    substeps = 4

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        aim = tuple(p.get("aim", (24.0, 31.0)))
        mid = sum(aim) / 2
        seeds = [int(s) for s in rng.integers(1 << 30, size=36)]
        best, fallback, fb_score = None, seeds[0], None
        for s in seeds:
            win, tt, sim = _presim(p, s, aim[1] + 3, self.substeps)
            if tt is not None and aim[0] <= tt <= aim[1]:
                drama = sum(b["setbacks"] for b in sim.balls) + tt / 60.0
                if p["balls"] > 1:
                    drama += 2 * _lead_changes(p, s, aim[1] + 3, self.substeps)
                if best is None or drama > best[0]:
                    best = (drama, s)
                if drama >= (3 if p["balls"] == 1 else 6):
                    break
            else:
                score = abs((tt if tt is not None else aim[1] + 6) - mid)
                if fb_score is None or score < fb_score:
                    fb_score, fallback = score, s
        seed = best[1] if best else fallback
        p["picked"] = seed
        self.sim = _Sim(p, seed)
        n = self.sim.n
        self.ring_cols = [pal_color(pal, 0.1 + 0.8 * i / max(1, n - 1)) for i in range(n)]
        if p["balls"] == 1:
            self.names = [None]
            self.cols = [(1.0, 1.0, 1.0)]
        else:
            self.names = list(p["teams"])
            self.cols = [TEAMS[nm] for nm in self.names]
        self.alive = [True] * n          # solo: a ring shatters once passed for good
        self.flash = [0.0] * n
        self.flash_col = [(1, 1, 1)] * n
        self.trails = [[] for _ in self.sim.balls]
        self.seal_t = {}                 # no back-out: ring index -> time its gap closed behind the ball
        self.core_pulse = 0.0
        self.setback_t = -9.0
        self.winner = None
        self.left_at_end = None
        self.finale_y = CY

    # ---------------------------------------------------------------- physics
    def step(self, dt, t):
        sim = self.sim
        win = sim.step(dt, t)
        for i in range(sim.n):
            self.flash[i] = max(0.0, self.flash[i] - dt * 2.2)
        self.core_pulse = max(0.0, self.core_pulse - dt * 3)
        if self.done_t is not None:
            return True
        for kind, bi, c in sim.events:
            if kind in ("bounce", "near"):
                self.play(t, None, 0.45 if sim.n and len(sim.balls) > 1 else 0.6)
                if kind == "near":
                    self.flash[c] = 1.0
                    self.flash_col[c] = (1.0, 0.85, 0.25)
            elif kind == "through":
                self.play(t, None, 0.65, "pop")
                self.play(t + 0.05, None, 0.5)
                self.flash[c] = 1.0
                self.flash_col[c] = (0.4, 1.0, 0.5)
                self.core_pulse = 1.0
                if len(sim.balls) == 1 and self.render:
                    self._burst(c, self.ring_cols[c], 50)
            elif kind == "setback":
                self.setback_t = t
                self.flash[c] = 1.0
                self.flash_col[c] = (1.0, 0.3, 0.3)
                if self.render:
                    self.events.append((t, 90.0, 0.4, "boom"))
            elif kind == "core":
                self.winner = bi
                self.done_t = t
                self.left_at_end = [0 if i == bi else sim.n - b["c"] for i, b in enumerate(sim.balls)]
                self.outcome = "reached" if len(sim.balls) == 1 else self.names[bi].lower()
                if self.render:
                    for _ in range(3):
                        confetti(self.parts, self.fx, self.pal, 140, CX, CY, 1600)
                    for i in range(sim.n):
                        self._burst(i, self.ring_cols[i], 60)
                self.alive = [False] * sim.n
                self.fanfare(t)
                return True
        if len(sim.balls) == 1:
            # rings above the ball stay only while the ball can still bounce back through them
            b = sim.balls[0]
            for i in range(sim.n):
                # the ring right behind the ball stays: it is still a wall (open, or closed behind it)
                self.alive[i] = i >= b["c"] - 1
            o = b["c"] - 1
            if o >= 0 and sim.ring_solid(b, o) and o not in self.seal_t:
                self.seal_t[o] = t
        return False

    def check(self, t):
        sim = self.sim
        if self.done_t is not None:
            return
        for b in sim.balls:
            for i in range(sim.n):
                if not self.alive[i]:
                    continue
                self.sanity.worst("wall_clip_px", ring_overlap(b["x"], b["y"], sim.br, CX, CY, sim.R[i], LW,
                                                               sim.gap_angle(i, t), sim.h[i], cap_r=CAPR,
                                                               solid=sim.ring_solid(b, i)))

    def _burst(self, i, col, n):
        R = self.sim.R[i]
        ang = self.fx.uniform(0, TAU, n)
        pts = np.stack([CX + np.cos(ang) * R, CY + np.sin(ang) * R], 1)
        sp = self.fx.uniform(150, 650, n)
        vel = np.stack([np.cos(ang) * sp, np.sin(ang) * sp], 1)
        self.parts.burst(pts, vel, np.tile(col, (n, 1)), size=5, life=1.0)

    # ---------------------------------------------------------------- drawing
    def draw(self, cr, t):
        sim = self.sim
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        # containment wall
        cr.set_line_width(LW)
        cr.set_source_rgba(1, 1, 1, 0.18)
        cr.arc(CX, CY, R_OUT, 0, TAU)
        cr.stroke()
        front = min(b["c"] for b in sim.balls) if len(sim.balls) > 1 else sim.balls[0]["c"]
        for i in range(sim.n):
            if not self.alive[i]:
                continue
            R = sim.R[i]
            gc = sim.gap_angle(i, t)
            h = sim.h[i]
            if i in self.seal_t:  # the gap slides shut behind the ball
                h *= max(0.0, 1 - (t - self.seal_t[i]) / 0.25)
            al = 1.0 if i >= front else 0.35
            if h <= 1e-3:
                for lw, a in ((LW * 2.6, 0.10), (LW, 1.0)):
                    cr.set_line_width(lw)
                    cr.set_source_rgba(*self.ring_cols[i], a * al)
                    cr.arc(CX, CY, R, 0, TAU)
                    cr.stroke()
                continue
            rgb = self.ring_cols[i]
            a0, a1 = gc + h, gc + TAU - h
            for lw, a in ((LW * 2.6, 0.10), (LW, 1.0)):
                cr.set_line_width(lw)
                cr.set_source_rgba(*rgb, a * al)
                cr.arc(CX, CY, R, a0, a1)
                cr.stroke()
            f = self.flash[i]
            ec = tuple((1 - f) + f * c for c in self.flash_col[i])
            for a in (a0, a1):
                ex, ey = CX + math.cos(a) * R, CY + math.sin(a) * R
                cr.set_source_rgba(*ec, 0.25 * al)
                cr.arc(ex, ey, LW * (1.5 + f), 0, TAU)
                cr.fill()
                cr.set_source_rgba(*ec, al)
                cr.arc(ex, ey, LW * 0.7, 0, TAU)
                cr.fill()
        self._core(cr, t)
        for k, b in enumerate(sim.balls):
            col = self.cols[k]
            tr = self.trails[k]
            tr.append((b["x"], b["y"]))
            del tr[:-10]
            for j, (x, y) in enumerate(tr[:-1]):
                a = (j + 1) / len(tr)
                cr.set_source_rgba(*col, 0.12 * a)
                cr.arc(x, y, sim.br * (0.5 + 0.5 * a), 0, TAU)
                cr.fill()
            draw_ball(cr, b["x"], b["y"], sim.br, col)

    def _core(self, cr, t):
        done = self.done_t is not None and t >= self.done_t
        k = (t - self.done_t) if done else 0.0
        pulse = 0.5 + 0.5 * math.sin(t * 6) * 0.3 + 0.5 * self.core_pulse
        col = (1.0, 0.85, 0.35)
        if done:
            r = CORE * (1 + 6 * (1 - math.exp(-k * 5)))
            a = max(0.0, 1 - k / 1.2)
            ring = cairo.RadialGradient(CX, CY, r * 0.6, CX, CY, r)
            ring.add_color_stop_rgba(0, 1, 0.9, 0.6, 0.0)
            ring.add_color_stop_rgba(0.85, 1, 0.92, 0.7, 0.45 * a)
            ring.add_color_stop_rgba(1, 1, 0.92, 0.7, 0.0)
            cr.set_source(ring)
            cr.arc(CX, CY, r, 0, TAU)
            cr.fill()
            return
        for m, a in ((2.4, 0.06), (1.7, 0.14), (1.25, 0.3)):
            cr.set_source_rgba(*col, a * (0.7 + 0.6 * pulse))
            cr.arc(CX, CY, CORE * m, 0, TAU)
            cr.fill()
        g = cairo.RadialGradient(CX, CY, 4, CX, CY, CORE)
        g.add_color_stop_rgb(0, 1, 1, 0.92)
        g.add_color_stop_rgb(1, *col)
        cr.set_source(g)
        cr.arc(CX, CY, CORE * (0.92 + 0.08 * pulse), 0, TAU)
        cr.fill()

    def left(self):
        """Rings each ball still has to pass, as the counter shows them. They freeze at the finish:
        in the finale the balls keep moving and can slip back out of a ring, but "CENTER!" stays 0."""
        if self.left_at_end is not None:
            return self.left_at_end
        return [self.sim.n - b["c"] for b in self.sim.balls]

    def hud(self, cr, t):
        sim = self.sim
        left = self.left()
        if len(sim.balls) == 1:
            text(cr, f"{left[0]}", CX, 405, 120)
            text(cr, "RINGS TO THE CENTER", CX, 475, 34, (0.8, 0.8, 0.85))
        else:
            order = sorted(range(len(sim.balls)), key=lambda i: left[i])
            text(cr, "RINGS LEFT", CX, 470, 32, (0.8, 0.8, 0.85))
            chips(cr, [(f"{self.names[i]} {left[i]}", self.cols[i]) for i in order], 420, 44)
        if t - self.setback_t < 0.9 and self.done_t is None:
            a = 1 - (t - self.setback_t) / 0.9
            text(cr, "BACK OUT!", CX, 1540, 46, (1.0, 0.35, 0.35), a)

    def debug(self):
        return {"setbacks": [b["setbacks"] for b in self.sim.balls], "gap": round(self.sim.gap)}

    def finale_text(self):
        if len(self.sim.balls) == 1:
            return "CENTER!"
        return f"{self.names[self.winner]} WINS!"

    def finale_draw(self, cr, t):
        if self.winner is not None and len(self.sim.balls) > 1:
            self.finale_rgb = self.cols[self.winner]
        super().finale_draw(cr, t)


CLASS = CoreDive
