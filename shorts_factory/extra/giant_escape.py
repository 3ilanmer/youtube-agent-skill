"""Giant ball escape: a ball that grows on every bounce races to slip through the
gap of a rotating wall (or 2-3 nested walls) before it is wider than the gap.

Two honest outcomes from the deterministic simulation:
  ESCAPED!  the ball passes the last gap and flies out
  STUCK!    the ball outgrows the gap, keeps growing and jams against the wall

The physics core (_Sim) is plain-float python so the class can cheaply pre-run a
few launch variations in __init__ and pick one whose payoff lands in the target
window (preferring the sampled outcome). The pick only uses self.rng, so the
factory's headless tuning run and the real render are identical.
"""
from __future__ import annotations

import math
import random

import cairo
import numpy as np

from engine import CX, CY, FPS, confetti, pal_color, text
from mechanics import Mechanic, TAU
from physics import gap_half_angle, ring_contact, ring_overlap

NAME = "giant_escape"
TARGET = (25.0, 33.0)
AIM_DEFAULT = (26.0, 32.0)    # internal aim, a little inside TARGET
TUNE = ("grow", 0.12, 9.0)    # px of diameter per bounce: raising it ends the run sooner

HOOKS = [
    "Will it get stuck?",
    "Can the giant ball escape?",
    "Escape or stuck? Guess now",
    "Gap is {gap}px. Will it fit?",
    "Every bounce it grows. Can it break out?",
    "It grows every bounce. Escape before {gap}px?",
]
TAGS = ["#satisfying", "#physics", "#oddlysatisfying", "#simulation", "#shorts"]

LW = 14.0
RADII = {1: [452.0], 2: [345.0, 452.0], 3: [282.0, 368.0, 454.0]}
FILL = 0.9  # stuck payoff once the ball radius reaches this share of the wall
CAPR = LW * 0.75  # the glowing gap edges are solid posts of this radius; the gap is the clear space between them


def _wrap(a):
    return (a + math.pi) % TAU - math.pi


class _Sim:
    """Pure physics. step() returns None, or "escaped" / "stuck" once."""

    def __init__(self, p, seed):
        self.r_ = random.Random(seed)
        n = p["walls"]
        self.n = n
        self.R = list(RADII[n])
        self.gap = float(p["gap"])
        self.h = [gap_half_angle(R, self.gap, CAPR) for R in self.R]
        sgn = 1.0
        self.om, self.ph = [], []
        for i in range(n):
            self.om.append(p["omega"] * (1 + 0.25 * i) * sgn)
            self.ph.append(self.r_.uniform(0, TAU))
            if p["alternate"]:
                sgn = -sgn
        self.g = p["gravity"]
        self.vmin = p["vmin"]
        self.dr = p["grow"] / 2
        Rin0 = self.R[0] - LW / 2
        # doomed phase: grow from gap size to FILL in ~22 bounces
        self.r = (self.gap - p["margin"]) / 2
        self.x = CX + self.r_.uniform(-0.3, 0.3) * (Rin0 - self.r)
        self.y = CY + self.r_.uniform(-0.3, 0.1) * (Rin0 - self.r)
        a = self.r_.uniform(0, TAU)
        sp = self.r_.uniform(650, 950)
        self.vx, self.vy = math.cos(a) * sp, math.sin(a) * sp
        self.c = 0
        self.bounces = 0
        self.doomed = False
        self.dr_doom = 0.0
        self.result = None
        self.last = None  # last collision event for the renderer

    def gap_angle(self, i, t):
        return self.ph[i] + self.om[i] * t

    def step(self, dt, t):
        self.last = None
        self.vy += self.g * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        if self.result is not None:
            return None
        c = self.c
        R = self.R[c]
        Rin = R - LW / 2
        x, y, vx, vy, kind = ring_contact(self.x, self.y, self.vx, self.vy, self.r, CX, CY, R, LW,
                                          self.gap_angle(c, t), self.h[c], omega=self.om[c], cap_r=CAPR)
        bounced = kind is not None and (vx != self.vx or vy != self.vy)
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        dx, dy = self.x - CX, self.y - CY
        d = math.hypot(dx, dy)
        if d > R:  # the centre made it through the gap (only possible if the ball fits)
            self.c += 1
            if self.c >= self.n:
                self.result = "escaped"
                self.last = ("escape", c)
                return "escaped"
            self.last = ("wall", c)
            return None
        if c + 1 < self.n:
            # a big ball can touch the next wall out while it is still inside this one
            x, y, vx, vy, k2 = ring_contact(self.x, self.y, self.vx, self.vy, self.r, CX, CY, self.R[c + 1], LW,
                                            self.gap_angle(c + 1, t), self.h[c + 1], omega=self.om[c + 1],
                                            cap_r=CAPR)
            if k2 is not None and abs(math.hypot(x - CX, y - CY) - d) < 2 * LW:
                self.x, self.y, self.vx, self.vy = x, y, vx, vy
                dx, dy = self.x - CX, self.y - CY
                d = math.hypot(dx, dy)
        if bounced:
            nx, ny = (dx / d, dy / d) if d > 1e-6 else (0.0, 1.0)
            delta = _wrap(math.atan2(ny, nx) - self.gap_angle(c, t))
            half = math.asin(min(1.0, self.r / R))
            j = self.r_.uniform(-0.09, 0.09)
            cj, sj = math.cos(j), math.sin(j)
            self.vx, self.vy = cj * self.vx - sj * self.vy, sj * self.vx + cj * self.vy
            sp = math.hypot(self.vx, self.vy)
            k = min(max(sp, self.vmin), 2300) / max(sp, 1e-6)
            self.vx *= k
            self.vy *= k
            self.bounces += 1
            near = kind == "cap" or abs(delta) < self.h[c] + half
            self.r += self.dr_doom if self.doomed else self.dr
            # the bigger ball is pushed back off the wall right away (no frame inside it)
            self.x, self.y, self.vx, self.vy, _ = ring_contact(self.x, self.y, self.vx, self.vy, self.r, CX, CY, R,
                                                               LW, self.gap_angle(c, t), self.h[c],
                                                               omega=self.om[c], cap_r=CAPR)
            ev = "near" if near and not self.doomed else "bounce"
            if not self.doomed and 2 * self.r >= self.gap:
                self.doomed = True
                self.dr_doom = max(self.dr * 2, (FILL * Rin - self.r) / 22.0)
                ev = "doom"
            self.last = (ev, c)
            if self.doomed and self.r >= FILL * Rin:
                self.r = FILL * Rin
                self.result = "stuck"
                self.last = ("stuck", c)
                self.x = CX + nx * (Rin - self.r - 0.5)
                self.y = CY + ny * (Rin - self.r - 0.5)
                return "stuck"
        return None


def _presim(p, seed, tmax):
    """Exactly mirrors factory.run()'s time stepping."""
    sim = _Sim(p, seed)
    sub = GiantEscape.substeps
    dt = 1.0 / (FPS * sub)
    frame = 0
    while True:
        t0 = frame / FPS
        if t0 > tmax:
            return None, None
        for s in range(sub):
            res = sim.step(dt, t0 + s * dt)
            if res:
                return res, t0 + s * dt
        frame += 1


class GiantEscape(Mechanic):
    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        seeds = [int(s) for s in rng.integers(1 << 30, size=40)]
        AIM = tuple(p.get("aim", AIM_DEFAULT))  # noqa: N806 (set from the factory's length window)
        mid = sum(AIM) / 2
        # slower growth keeps the gap reachable longer, which is what a late escape needs
        muls = [1.0] if p["prefer"] == "stuck" else [1.0, 0.75, 0.6, 0.5, 0.4, 0.32]
        pick, pick_any, fallback, best_score = None, None, (seeds[0], 1.0), None
        for mul in muls:
            q = dict(p, grow=p["grow"] * mul)
            for s in seeds:
                res, tt = _presim(q, s, AIM[1] + 4)
                if tt is not None and AIM[0] <= tt <= AIM[1]:
                    if res == p["prefer"]:
                        pick = (s, mul)
                        break
                    if pick_any is None:
                        pick_any = (s, mul)
                elif mul == 1.0:
                    # out of window: keep the closest (unfinished counts as late) so the
                    # factory's tuner sees a monotone response to "grow"
                    score = abs((tt if tt is not None else AIM[1] + 8) - mid)
                    if best_score is None or score < best_score:
                        best_score, fallback = score, (s, mul)
            if pick:
                break
        seed, mul = pick or pick_any or fallback
        p["picked"] = {"launch": seed, "grow_mul": mul}
        p = dict(p, grow=p["grow"] * mul)
        self.sim = _Sim(p, seed)
        self.p = p
        self.n = p["walls"]
        self.gap = p["gap"]
        self.alive = [True] * self.n
        self.wall_cols = [pal_color(pal, (0.15 + 0.7 * i / max(1, self.n - 1)) if self.n > 1 else 0.3)
                          for i in range(self.n)]
        self.stamps = []
        self.trail = []
        self.flash = [0.0] * self.n     # gap edge flash (near miss)
        self.flash_col = [(1, 1, 1)] * self.n
        self.pulse = 0.0
        self.cracks = []
        self.result = None
        self.exit_t = None

    # ---------------------------------------------------------------- physics
    def step(self, dt, t):
        sim = self.sim
        res = sim.step(dt, t)
        for i in range(self.n):
            self.flash[i] = max(0.0, self.flash[i] - dt * 2.5)
        self.pulse = max(0.0, self.pulse - dt * 5)
        ev = sim.last
        if ev is not None:
            kind, c = ev
            if kind in ("bounce", "near", "doom"):
                self.play(t, None, 0.6, octave_span=2)
                self.pulse = 1.0
                if self.render:
                    self.stamps.append((sim.x, sim.y, sim.r))
                    self.stamps = self.stamps[-14:]
                if kind == "near":
                    self.flash[c] = 1.0
                    self.flash_col[c] = (1.0, 0.85, 0.25)
                elif kind == "doom":
                    self.flash[c] = 1.0
                    self.flash_col[c] = (1.0, 0.25, 0.25)
                    if self.render:
                        self.events.append((t, 70.0, 0.45, "boom"))
            elif kind == "wall":
                self.alive[c] = False
                self.play(t, None, 0.6, "pop")
                self.play(t + 0.06, None, 0.5)
                self._shatter(c)
            elif kind == "escape":
                self.result = "escaped"
                self.done_t = t
                self.exit_t = t
                self.flash[c] = 1.0
                self.flash_col[c] = (0.4, 1.0, 0.5)
                if self.render:
                    confetti(self.parts, self.fx, self.pal, 300, sim.x, sim.y)
                self.fanfare(t)
                return True
            elif kind == "stuck":
                self.result = "stuck"
                self.done_t = t
                self.flash[c] = 1.0
                self.flash_col[c] = (1.0, 0.25, 0.25)
                self._crack(c, t)
                self.fanfare(t)
                return True
        if self.result == "stuck":
            # jam: press out to the wall and wobble
            c = sim.c
            Rin = sim.R[c] - LW / 2
            sim.r = min(Rin - 2, sim.r + dt * 120)
            sim.x += (CX - sim.x) * min(1, dt * 6)
            sim.y += (CY - sim.y) * min(1, dt * 6)
            sim.vx = sim.vy = 0.0
            sim.g = 0.0
        return bool(res)

    def check(self, t):
        sim = self.sim
        if self.result is not None or sim.c >= sim.n:
            return
        for c in range(sim.c, sim.n):
            self.sanity.worst("wall_clip_px", ring_overlap(sim.x, sim.y, sim.r, CX, CY, sim.R[c], LW,
                                                           sim.gap_angle(c, t), sim.h[c], cap_r=CAPR))

    def _shatter(self, i):
        if not self.render:
            return
        R = self.sim.R[i]
        n = 90
        ang = self.fx.uniform(0, TAU, n)
        pts = np.stack([CX + np.cos(ang) * R, CY + np.sin(ang) * R], 1)
        sp = self.fx.uniform(150, 700, n)
        vel = np.stack([np.cos(ang) * sp, np.sin(ang) * sp], 1)
        self.parts.burst(pts, vel, np.tile(self.wall_cols[i], (n, 1)), size=6, life=1.1)

    def _crack(self, c, t):
        if not self.render:
            return
        R = self.sim.R[c]
        for _ in range(9):
            a = self.fx.uniform(0, TAU)
            pts, rr, aa = [], R, a
            for k in range(6):
                pts.append((CX + math.cos(aa) * rr, CY + math.sin(aa) * rr))
                rr += self.fx.uniform(12, 30)
                aa += self.fx.uniform(-0.05, 0.05)
            self.cracks.append(pts)
        n = 160
        ang = self.fx.uniform(0, TAU, n)
        pts = np.stack([CX + np.cos(ang) * R, CY + np.sin(ang) * R], 1)
        sp = self.fx.uniform(250, 900, n)
        vel = np.stack([np.cos(ang) * sp, np.sin(ang) * sp], 1)
        cols = np.where(self.fx.random((n, 1)) < 0.5, np.array([[1.0, 0.3, 0.3]]),
                        np.tile(self.wall_cols[c], (n, 1)))
        self.parts.burst(pts, vel, cols, size=6, life=1.6)
        confetti(self.parts, self.fx, self.pal, 160)

    # ---------------------------------------------------------------- drawing
    def _ball_col(self):
        u = min(1.0, max(0.0, 2 * self.sim.r / max(1.0, self.gap)))
        return pal_color(self.pal, 0.15 + 0.85 * u)

    def draw(self, cr, t):
        sim = self.sim
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for i in range(self.n):
            if not self.alive[i]:
                continue
            R = sim.R[i]
            gc = sim.gap_angle(i, t)
            h = sim.h[i]
            cur = i == min(sim.c, self.n - 1)
            rgb = self.wall_cols[i]
            al = 1.0 if cur else 0.45
            a0, a1 = gc + h, gc + TAU - h
            for lw, a in ((LW * 2.6, 0.10), (LW, 1.0)):
                cr.set_line_width(lw)
                cr.set_source_rgba(*rgb, a * al)
                cr.arc(CX, CY, R, a0, a1)
                cr.stroke()
            # glowing gap edges
            f = self.flash[i]
            ec = tuple((1 - f) * 1.0 + f * c for c in self.flash_col[i])
            if sim.doomed and cur:
                ec = (1.0, 0.3, 0.3)
            for a in (a0, a1):
                ex, ey = CX + math.cos(a) * R, CY + math.sin(a) * R
                rr = LW * (0.75 + 0.5 * f)
                for k, aa in ((3.0, 0.10), (1.9, 0.22)):
                    cr.set_source_rgba(*ec, aa * al)
                    cr.arc(ex, ey, rr * k, 0, TAU)
                    cr.fill()
                cr.set_source_rgba(*ec, al)
                cr.arc(ex, ey, rr, 0, TAU)
                cr.fill()
        for pts in self.cracks:
            k = min(1.0, (t - self.done_t) / 0.35) if self.done_t is not None else 1
            m = max(2, int(len(pts) * k))
            cr.set_line_width(4)
            cr.set_source_rgba(1, 0.92, 0.9, 0.9)
            cr.move_to(*pts[0])
            for q in pts[1:m]:
                cr.line_to(*q)
            cr.stroke()
        col = self._ball_col()
        # past sizes as faint rings
        n = len(self.stamps)
        cr.set_line_width(2.5)
        for k, (x, y, r) in enumerate(self.stamps):
            a = 0.05 + 0.22 * (k + 1) / n
            cr.set_source_rgba(*col, a)
            cr.arc(x, y, r, 0, TAU)
            cr.stroke()
        self.trail.append((sim.x, sim.y))
        self.trail = self.trail[-8:]
        for k, (x, y) in enumerate(self.trail[:-1]):
            a = (k + 1) / len(self.trail)
            cr.set_source_rgba(*col, 0.06 * a)
            cr.arc(x, y, sim.r * (0.7 + 0.3 * a), 0, TAU)
            cr.fill()
        self._ball(cr, sim.x, sim.y, sim.r, col, t)

    def _ball(self, cr, x, y, r, col, t):
        sq = 0.0
        if self.result == "stuck":
            sq = 0.035 * math.sin((t - self.done_t) * 30) * math.exp(-(t - self.done_t) * 1.5)
        cr.save()
        cr.translate(x, y)
        cr.scale(1 + sq, 1 - sq)
        glow = 1 + 0.6 * self.pulse
        for k, a in ((1.28, 0.06), (1.12, 0.12)):
            cr.set_source_rgba(*col, a * glow)
            cr.arc(0, 0, r * k, 0, TAU)
            cr.fill()
        g = cairo.RadialGradient(-0.35 * r, -0.42 * r, 0.05 * r, 0, 0, r)
        g.add_color_stop_rgb(0, *(0.55 + 0.45 * c for c in col))
        g.add_color_stop_rgb(0.5, *col)
        g.add_color_stop_rgb(1, *(0.35 * c for c in col))
        cr.set_source(g)
        cr.arc(0, 0, r, 0, TAU)
        cr.fill()
        cr.set_line_width(max(2.0, r * 0.03))
        cr.set_source_rgba(1, 1, 1, 0.35 + 0.4 * self.pulse)
        cr.arc(0, 0, r, 0, TAU)
        cr.stroke()
        cr.restore()

    def hud(self, cr, t):
        sim = self.sim
        text(cr, f"{sim.bounces}", CX, 405, 120)
        text(cr, "BOUNCES", CX, 475, 34, (0.8, 0.8, 0.85))
        d = int(round(2 * sim.r))
        too_big = 2 * sim.r >= self.gap and self.result != "escaped"
        bc = (1.0, 0.35, 0.35) if too_big else (0.55, 1.0, 0.6)
        s1, s2 = f"BALL {d}", f"  /  GAP {self.gap}"
        cr.select_font_face("Inter", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(36)
        w1, w2 = cr.text_extents(s1).x_advance, cr.text_extents(s2).x_advance
        x0 = CX - (w1 + w2) / 2
        text(cr, s1, x0, 526, 36, bc, anchor="left")
        text(cr, s2, x0 + w1, 526, 36, (1, 1, 1), anchor="left")
        if too_big and self.result is None:
            text(cr, "TOO BIG FOR THE GAP!", CX, 1540, 34, (1.0, 0.4, 0.4))
        elif self.n > 1 and self.result is None:
            text(cr, f"WALLS LEFT: {self.n - sim.c}", CX, 1540, 32, (0.85, 0.85, 0.9))

    def finale_text(self):
        return "ESCAPED!" if self.result == "escaped" else "STUCK!"


CLASS = GiantEscape


CATEGORY = "giant_ball_escape / stuck"
TITLES = ["Will it get stuck? 🤔", "Can the giant ball escape? 🤯", "Escape or stuck? Guess now 👇"]


def adjust(p, rng, window, short, winter):
    p["aim"] = [float(window[0]) + 1.0, float(window[1]) - 0.5]
    if short:
        p["walls"] = 1


def sample(rng):
    walls = int(rng.choice([1, 1, 2, 2, 3]))
    gap = int(rng.choice({1: [220, 240, 260, 280, 300], 2: [200, 220, 240, 260],
                          3: [180, 200, 220, 240]}[walls]))
    margin = float(rng.uniform(45, 85))
    p = {
        "walls": walls,
        "gap": gap,
        "margin": margin,
        "grow": float(margin / 55.0),
        "gravity": float(rng.uniform(1000, 1700)),
        "vmin": float(rng.uniform(900, 1250)),
        "omega": float(rng.uniform(0.5, 1.4) * rng.choice([-1, 1])),
        "alternate": bool(rng.random() < 0.6),
        "prefer": str(rng.choice(["escape", "stuck"])),
    }
    p["prefer"] = "escaped" if p["prefer"] == "escape" else "stuck"
    key = (walls, gap, p["alternate"], p["prefer"])
    return p, key
