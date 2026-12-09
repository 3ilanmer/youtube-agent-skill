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

from extra._teams import TEAMS, ball as draw_ball, chips, pick_teams

NAME = "core_dive"
CATEGORY = "spiral_reach_center"
TUNE = ("gap", 40.0, 260.0)   # px gap width: a wider gap gets the ball in sooner
TITLES = ["Can the ball reach the center? 🤔", "{N} rings to the center. Can it? 😳",
          "Guess when it reaches the center 👇"]

LW = 12.0
R_OUT = 470.0
CORE = 58.0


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
        self.h = [math.asin(min(1.0, gap / 2 / R)) for R in self.R]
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
                               "setbacks": 0, "jit": random.Random(rr.random())})
        self.events = []   # (kind, ball, ring) since the last step
        self.winner = None

    def gap_angle(self, i, t):
        return self.ph[i] + self.om[i] * t

    def walls(self, c):
        outer = R_OUT if c == 0 else self.R[c - 1]
        inner = self.R[c] if c < self.n else CORE
        return outer, inner

    def _bounce(self, b, nx, ny, inward):
        """Reflect off a wall with outward normal (nx, ny); inward=True means the wall is inside the ball."""
        vn = b["vx"] * nx + b["vy"] * ny
        if (inward and vn < 0) or (not inward and vn > 0):
            b["vx"] -= 2 * vn * nx
            b["vy"] -= 2 * vn * ny
            j = b["jit"].uniform(-0.22, 0.22)
            cj, sj = math.cos(j), math.sin(j)
            b["vx"], b["vy"] = cj * b["vx"] - sj * b["vy"], sj * b["vx"] + cj * b["vy"]
            s = math.hypot(b["vx"], b["vy"])
            k = min(max(s, self.vmin), self.vmax) / max(s, 1e-6)
            b["vx"] *= k
            b["vy"] *= k
            return True
        return False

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
            dx, dy = b["x"] - CX, b["y"] - CY
            d = math.hypot(dx, dy) or 1e-6
            nx, ny = dx / d, dy / d
            ang = math.atan2(ny, nx)
            c = b["c"]
            outer, inner = self.walls(c)
            if c == self.n:
                if d - r <= CORE:
                    if self.winner is None:
                        self.winner = i
                        self.events.append(("core", i, c))
                    continue
            elif d - r <= inner + LW / 2:
                delta = _wrap(ang - self.gap_angle(c, t))
                half = math.asin(min(1.0, r / inner))
                if d < inner:   # the centre crossed the ring (through the gap, or it closed behind it)
                    b["c"] += 1
                    b["best"] = max(b["best"], b["c"])
                    self.events.append(("through", i, c))
                    continue
                if abs(delta) + half <= self.h[c]:
                    continue
                if True:
                    if self._bounce(b, nx, ny, True):
                        near = abs(delta) < self.h[c] + half + 0.12
                        self.events.append(("near" if near else "bounce", i, c))
                    b["x"] = CX + nx * (inner + LW / 2 + r + 0.3)
                    b["y"] = CY + ny * (inner + LW / 2 + r + 0.3)
                    continue
            if d + r >= outer - LW / 2:
                if c > 0 and self.back_out:
                    delta = _wrap(ang - self.gap_angle(c - 1, t))
                    half = math.asin(min(1.0, r / outer))
                    if d > outer:   # the centre crossed back out (through the gap, or it closed behind it)
                        b["c"] -= 1
                        b["setbacks"] += 1
                        self.events.append(("setback", i, c - 1))
                        continue
                    if abs(delta) + half <= self.h[c - 1]:
                        continue
                if self._bounce(b, nx, ny, False):
                    self.events.append(("bounce", i, c))
                b["x"] = CX + nx * (outer - LW / 2 - r - 0.3)
                b["y"] = CY + ny * (outer - LW / 2 - r - 0.3)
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
        self.core_pulse = 0.0
        self.setback_t = -9.0
        self.winner = None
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
            for i in range(sim.n):
                self.alive[i] = i >= sim.balls[0]["c"] - (1 if sim.back_out else 0)
        return False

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
            al = 1.0 if i >= front else 0.35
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

    def hud(self, cr, t):
        sim = self.sim
        if len(sim.balls) == 1:
            left = sim.n - sim.balls[0]["c"]
            text(cr, f"{left}", CX, 405, 120)
            text(cr, "RINGS TO THE CENTER", CX, 475, 34, (0.8, 0.8, 0.85))
        else:
            order = sorted(range(len(sim.balls)), key=lambda i: -sim.balls[i]["c"])
            text(cr, "RINGS LEFT", CX, 470, 32, (0.8, 0.8, 0.85))
            chips(cr, [(f"{self.names[i]} {sim.n - sim.balls[i]['c']}", self.cols[i]) for i in order], 420, 44)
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
