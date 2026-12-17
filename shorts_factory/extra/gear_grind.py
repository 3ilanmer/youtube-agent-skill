"""Gear grind: a spinning gear in the middle of a ring crushes every ball that touches it.
Each crushed ball feeds the gear (it grows by that ball's area) and splits into two new
balls that fly back out, so the crowd grows exponentially while the room shrinks. The run
ends when the gear has grown out to the ring: NO ROOM LEFT!

Reference format (Dec 2026 likes on @orbitbliss): crusher/grinder videos where every hit
multiplies the balls, with a live counter, a size readout and a "balls over time" graph
(1.2M, 945K, 352K, 271K likes). The pieces here are our own: a central growing gear, an
open ring, and the graph doubling as the progress bar.

The crowd is capped by room: a crushed ball comes back as two, one or no balls, whatever
keeps the balls under half of the free ring, and the gear swells at most GROW_MAX px/s,
so balls never have to sit inside each other.
"""
from __future__ import annotations

import math

import numpy as np

from engine import CX, CY, glow_circle, pal_color, text
from mechanics import Mechanic, TAU
from physics import collide_discs, overlap_stats

NAME = "gear_grind"
CATEGORY = "gear_crusher_multiply"
TUNE = ("feed", 0.15, 12.0)   # gear growth per crushed ball (in ball areas): raising it ends sooner
TITLES = [
    "Every crushed ball makes the gear bigger 😳",
    "Can the gear fill the whole ring? 🤯",
    "Guess how many balls the gear eats 👇",
    "The gear grows with every ball 😳",
]

R_ARENA = 450.0
R_GEAR0 = 70.0
AGE_SAFE = 0.14         # a fresh ball can't be crushed yet: it bounces off and flies out first
FULL = 0.50             # balls may cover at most this share of the free ring (a crush respawns 2, 1 or 0)
GROW_MAX = 240.0        # px/s: the gear eats at once but swells smoothly, so the crowd is never crushed flat
GRAPH_Y0, GRAPH_Y1 = 1528.0, 1598.0   # between the ring and the @orbitbliss mark (1625)
GRAPH_X0, GRAPH_X1 = CX - 300.0, CX + 300.0


class GearGrind(Mechanic):
    substeps = 3

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        self.R = R_ARENA
        self.r = float(p["ball_r"])
        self.g = float(p["gravity"])
        self.w = float(p["spin"])
        self.feed = float(p["feed"])
        self.Rg = R_GEAR0
        self.Rg_goal = R_GEAR0
        self.R_end = self.R - 2.0 * self.r - 6.0
        n0 = int(p.get("start", 1))
        xs = CX + rng.uniform(-60, 60, n0)
        self.P = np.stack([xs, np.full(n0, CY - self.R + 2 * self.r + 30)], 1)
        self.V = np.stack([rng.uniform(-80, 80, n0), np.full(n0, 520.0)], 1)
        self.age = np.ones(n0)
        self.C = rng.uniform(0, 1, n0)
        self.crushed = 0
        self.hist = [(0.0, n0)]
        self.finale_y = 250
        self.hide_hook_in_finale = True
        self.peak = n0

    # ------------------------------------------------------------ physics
    def _wall(self, c):
        q = self.P - c
        d = np.maximum(np.hypot(q[:, 0], q[:, 1]), 1e-6)
        nrm = q / d[:, None]
        out = d + self.r > self.R
        if out.any():
            vn = np.sum(self.V[out] * nrm[out], 1)
            V = self.V[out]
            hit = vn > 0
            V[hit] -= 2 * vn[hit, None] * nrm[out][hit]
            # keep the crowd lively: off the wall fast enough to climb back to the gear
            vmin = min(1600.0, 1.1 * math.sqrt(2 * self.g * max(60.0, self.R - self.Rg)))
            sp = np.maximum(np.hypot(V[hit, 0], V[hit, 1]), 1e-6)
            V[hit] *= (np.maximum(sp, vmin) / sp)[:, None]
            self.V[out] = V
            self.P[out] = c + nrm[out] * (self.R - self.r - 0.3)

    def _free_share(self, n=None, Rg=None):
        Rg = self.Rg if Rg is None else Rg
        ring = math.pi * (self.R ** 2 - Rg ** 2)
        n = len(self.P) if n is None else n
        return 1.0 - n * math.pi * self.r ** 2 / max(ring, 1.0)

    def step(self, dt, t):
        c = np.array([CX, CY])
        self.V[:, 1] += self.g * dt
        self.P += self.V * dt
        self.age += dt
        self.Rg = min(self.Rg_goal, self.Rg + GROW_MAX * dt)
        if self.done_t is not None:
            return True   # the ring broke at the payoff: everything flies out
        collide_discs(self.P, self.V, self.r, e=0.95, iters=2)
        q = self.P - c
        d = np.maximum(np.hypot(q[:, 0], q[:, 1]), 1e-6)
        nrm = q / d[:, None]
        touch = d < self.Rg + self.r
        if touch.any():
            idx = np.nonzero(touch)[0]
            crush = idx[self.age[idx] > AGE_SAFE]
            safe = idx[self.age[idx] <= AGE_SAFE]
            if len(safe):   # fresh balls bounce off the teeth and get flung along the spin
                n_ = nrm[safe]
                vn = np.sum(self.V[safe] * n_, 1)
                inn = vn < 0
                self.V[safe[inn]] -= 2 * vn[inn, None] * n_[inn]
                self.P[safe] = c + n_ * (self.Rg + self.r + 0.5)
            if len(crush):
                self._crush(crush, nrm, c, t)
        self._wall(c)
        sp = np.hypot(self.V[:, 0], self.V[:, 1])
        fast = sp > 1700
        if fast.any():
            self.V[fast] *= (1700 / sp[fast])[:, None]
        if not self.hist or t - self.hist[-1][0] >= 1 / 30:
            self.hist.append((t, len(self.P)))
        self.peak = max(self.peak, len(self.P))
        if self.Rg >= self.R_end - 0.5:
            self._payoff(t, c)
            return True
        return False

    def _crush(self, crush, nrm, c, t):
        k = len(crush)
        self.crushed += k
        self.Rg_goal = min(self.R_end, math.sqrt(self.Rg_goal ** 2 + self.feed * k * self.r ** 2))
        base_n = nrm[crush]
        base_c = self.C[crush]
        keep = np.ones(len(self.P), bool)
        keep[crush] = False
        self.P, self.V, self.age, self.C = self.P[keep], self.V[keep], self.age[keep], self.C[keep]
        n_left = len(self.P)
        each = 0
        for e in (2, 1):   # as many as still fit under FULL once the gear has grown
            if 1.0 - self._free_share(n_left + e * k, self.Rg_goal) <= FULL:
                each = e
                break
        tg = np.stack([-base_n[:, 1], base_n[:, 0]], 1) * math.copysign(1.0, self.w)
        rim = c + base_n * (self.Rg + self.r + 1.0)
        out_v = base_n * 900.0 + tg * (abs(self.w) * self.Rg * 0.5)
        newP, newV, newC = [], [], []
        sides = {2: (1.0, -1.0), 1: (0.0,), 0: ()}[each]
        if not sides:
            self._crush_fx(k, base_n, base_c, c, t)
            return
        for s in sides:
            off = tg * self.r * 1.05 * s
            newP.append(rim + off + base_n * self.r * abs(s) * 0.4)
            newV.append(out_v + tg * 260.0 * s)
            newC.append((base_c + 0.09 * (s + 2)) % 1.0)
        self.P = np.vstack([self.P] + newP)
        self.V = np.vstack([self.V] + newV)
        self.age = np.concatenate([self.age, np.zeros(k * len(sides))])
        self.C = np.concatenate([self.C] + newC)
        self._crush_fx(k, base_n, base_c, c, t)

    def _crush_fx(self, k, base_n, base_c, c, t):
        for _ in range(min(k, 2)):
            self.play(t, None, 0.5)
        if self.render:
            for j in range(min(k, 3)):
                sp_ = c + base_n[j] * self.Rg
                ang = self.fx.uniform(0, TAU, 7)
                self.parts.burst(np.tile(sp_, (7, 1)), np.stack([np.cos(ang), np.sin(ang)], 1) * 380,
                                 np.tile(pal_color(self.pal, base_c[j] % 1.0), (7, 1)), size=2.5, life=0.3)

    def _payoff(self, t, c):
        self.done_t = t
        q = self.P - c
        dd = np.hypot(q[:, 0], q[:, 1]) + 1e-6
        self.V += q / dd[:, None] * self.fx.uniform(500, 1000, (len(self.P), 1))
        self.fanfare(t)
        if self.render:
            n = 140
            ang = self.fx.uniform(0, TAU, n)
            pts = np.stack([CX + np.cos(ang) * self.R, CY + np.sin(ang) * self.R], 1)
            sp_ = self.fx.uniform(200, 700, n)
            self.parts.burst(pts, np.stack([np.cos(ang), np.sin(ang)], 1) * sp_[:, None],
                             np.tile((1.0, 1.0, 1.0), (n, 1)), size=4, life=1.0)

    def check(self, t):
        if self.done_t is not None:
            return
        q = self.P - np.array([CX, CY])
        d = np.hypot(q[:, 0], q[:, 1])
        self.sanity.worst("outside_wall", float((d - self.r > self.R + 2).sum()))
        grown = self.age > 0.2
        if grown.sum() >= 20:
            self.sanity.sustained("overlap_share", overlap_stats(self.P[grown], self.r)[0])

    # ------------------------------------------------------------ drawing
    def _gear(self, cr, t):
        Rg = self.Rg
        rot = self.w * t
        teeth = max(10, int(Rg / 11))
        depth = min(26.0, 8.0 + Rg * 0.06)
        cr.set_source_rgb(0.74, 0.76, 0.81)
        step = TAU / teeth
        for k in range(teeth):
            a = rot + k * step
            pts = ((a - step * 0.30, Rg - depth), (a - step * 0.18, Rg), (a + step * 0.18, Rg),
                   (a + step * 0.30, Rg - depth), (a + step * 0.70, Rg - depth))
            for j, (aa, rr) in enumerate(pts):
                x, y = CX + rr * math.cos(aa), CY + rr * math.sin(aa)
                (cr.move_to if (k == 0 and j == 0) else cr.line_to)(x, y)
        cr.close_path()
        cr.fill()
        cr.set_source_rgb(0.56, 0.59, 0.65)
        cr.arc(CX, CY, (Rg - depth) * 0.78, 0, TAU)
        cr.fill()
        cr.set_source_rgb(0.66, 0.69, 0.74)
        spokes = 6
        for k in range(spokes):   # spokes so the spin reads even on a huge gear
            a = rot + k * TAU / spokes
            cr.arc(CX + math.cos(a) * (Rg - depth) * 0.48, CY + math.sin(a) * (Rg - depth) * 0.48,
                   (Rg - depth) * 0.13, 0, TAU)
            cr.fill()
        cr.set_source_rgb(0.22, 0.22, 0.26)
        cr.arc(CX, CY, max(10.0, Rg * 0.12), 0, TAU)
        cr.fill()

    def draw(self, cr, t):
        if self.done_t is None or t < self.done_t:
            cr.set_line_width(7)
            cr.set_source_rgba(1, 1, 1, 0.85)
            cr.arc(CX, CY, self.R + 3.5, 0, TAU)
            cr.stroke()
        glow = len(self.P) < 80
        for (x, y), u in zip(self.P, self.C):
            glow_circle(cr, x, y, self.r, pal_color(self.pal, u % 1.0), glow=glow)
        self._gear(cr, t)

    def hud(self, cr, t):
        text(cr, f"{self.crushed:,}", CX, 405, 112)
        text(cr, "BALLS CRUSHED", CX, 472, 32, (0.8, 0.8, 0.85))
        # gear size, the progress readout
        text(cr, f"GEAR {int(2 * self.Rg)} / {int(2 * self.R_end)} px  ·  {len(self.P):,} BALLS", CX, 1494, 32,
             (0.95, 0.82, 0.45))
        self._graph(cr)

    def _graph(self, cr):
        if len(self.hist) < 2:
            return
        cr.set_source_rgba(1, 1, 1, 0.18)
        cr.set_line_width(2)
        cr.move_to(GRAPH_X0, GRAPH_Y0)
        cr.line_to(GRAPH_X0, GRAPH_Y1)
        cr.line_to(GRAPH_X1, GRAPH_Y1)
        cr.stroke()
        tmax = max(self.hist[-1][0], 4.0)
        nmax = max(10, self.peak)
        cr.set_line_width(4)
        cr.set_source_rgb(0.45, 0.95, 0.55)
        for j, (ht, n) in enumerate(self.hist[::2] + [self.hist[-1]]):
            x = GRAPH_X0 + (GRAPH_X1 - GRAPH_X0) * ht / tmax
            y = GRAPH_Y1 - (GRAPH_Y1 - GRAPH_Y0) * n / nmax
            (cr.move_to if j == 0 else cr.line_to)(x, y)
        cr.stroke()

    def finale_text(self):
        return "NO ROOM LEFT!"



CLASS = GearGrind


def adjust(p, rng, window, short, winter):
    if short:
        p["ball_r"] = max(p["ball_r"], 15.0)


def sample(rng):
    p = {
        "ball_r": float(rng.choice([12.0, 13.0, 14.0, 16.0])),
        "gravity": float(rng.uniform(900, 1250)),
        "spin": float(rng.uniform(1.6, 3.2) * rng.choice([-1, 1])),
        "feed": 1.0,
        "start": int(rng.choice([3, 4, 6])),
    }
    key = (p["ball_r"], round(p["gravity"], -2), p["start"])
    return p, key
