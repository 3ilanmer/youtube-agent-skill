"""Orbit duel: two named balls fight inside a circle. Each ball carries orbiting
satellites; a satellite that hits the other ball takes HP off it, and every third hit
adds a satellite to the attacker (snowball). The ball that is behind spins its
satellites faster (comeback), and when two satellites clash both orbits reverse.

Why it holds: "RED or BLUE? Pick one" makes the viewer take a side in the first
second; HP bars give a live score; the comeback rule produces lead changes. The
pre-run keeps the launch with the most lead changes and the closest finish.
Original take on the "ball battle" trend (no weapons, no characters): orbits fit
the Orbit Bliss brand.
"""
from __future__ import annotations

import math
import random

import cairo
import numpy as np

from engine import CX, CY, FPS, confetti, text
from mechanics import Mechanic, TAU

from extra._teams import PAIRS, TEAMS, ball as draw_ball

NAME = "orbit_duel"
CATEGORY = "pick_a_side_battle"
TUNE = ("dmg", 0.6, 30.0)   # HP per hit: more damage ends the duel sooner
TITLES = ["{A} or {B}? Pick one 👇", "Who wins: {A} or {B}? 🤔",
          "Every hit adds an orbit. Who wins? 😳"]

ARENA = 440.0
BR = 56.0
SAT_R = 13.0
ORB = BR + 36.0
HP0 = 100.0
MAX_SATS = 7


def sample(rng, winter=False):
    pair = PAIRS[int(rng.integers(len(PAIRS)))]
    if winter and rng.random() < 0.5:
        pair = ("RED", "GREEN")
    if rng.random() < 0.5:
        pair = (pair[1], pair[0])
    p = {
        "teams": list(pair),
        "title_fill": {"A": pair[0].title(), "B": pair[1].title()},
        "dmg": float(rng.uniform(3.5, 6.0)),
        "speed": float(rng.uniform(560, 760)),
        "gravity": float(rng.choice([0.0, 500.0, 900.0])),
        "spin": float(rng.uniform(2.6, 3.8)),
        "sats0": int(rng.choice([1, 2])),
    }
    key = (pair, p["gravity"], p["sats0"])
    return p, key


def adjust(p, rng, window, short, winter):
    p["aim"] = [float(window[0]) + 0.8, float(window[1]) - 0.4]
    if short:
        p["dmg"] *= 1.8


class _Sim:
    def __init__(self, p, seed):
        rr = random.Random(seed)
        self.rr = rr
        self.g = p["gravity"]
        self.dmg = p["dmg"]
        self.vmin = p["speed"]
        self.vmax = p["speed"] * 1.7
        self.b = []
        a0 = rr.uniform(0, TAU)
        for k in range(2):
            a = a0 + math.pi * k
            va = rr.uniform(0, TAU)
            self.b.append({"x": CX + math.cos(a) * 200, "y": CY + math.sin(a) * 200,
                           "vx": math.cos(va) * p["speed"], "vy": math.sin(va) * p["speed"],
                           "hp": HP0, "sats": p["sats0"], "phi": rr.uniform(0, TAU),
                           "dir": 1.0 if k == 0 else -1.0, "w": p["spin"], "hits": 0, "boost": 1.0})
        self.cool = {}
        self.events = []
        self.winner = None
        self.lead = None
        self.lead_changes = 0

    def sat_pos(self, k, j):
        b = self.b[k]
        a = b["phi"] + TAU * j / b["sats"]
        return b["x"] + math.cos(a) * ORB, b["y"] + math.sin(a) * ORB

    def step(self, dt, t):
        self.events = []
        if self.winner is not None:
            return self.winner
        B = self.b
        for k, b in enumerate(B):
            behind = max(0.0, B[1 - k]["hp"] - b["hp"]) / HP0
            b["phi"] += b["dir"] * b["w"] * (1 + 1.6 * behind) * dt
            b["vy"] += self.g * dt
            b["x"] += b["vx"] * dt
            b["y"] += b["vy"] * dt
            dx, dy = b["x"] - CX, b["y"] - CY
            d = math.hypot(dx, dy) or 1e-6
            if d + BR > ARENA:
                nx, ny = dx / d, dy / d
                vn = b["vx"] * nx + b["vy"] * ny
                if vn > 0:
                    b["vx"] -= 2 * vn * nx
                    b["vy"] -= 2 * vn * ny
                    j = self.rr.uniform(-0.25, 0.25)
                    cj, sj = math.cos(j), math.sin(j)
                    b["vx"], b["vy"] = cj * b["vx"] - sj * b["vy"], sj * b["vx"] + cj * b["vy"]
                    s = math.hypot(b["vx"], b["vy"])
                    lo = self.vmin * (1 + 0.5 * behind)
                    kk = min(max(s, lo), self.vmax) / max(s, 1e-6)
                    b["vx"] *= kk
                    b["vy"] *= kk
                    self.events.append(("wall", k))
                b["x"] = CX + nx * (ARENA - BR)
                b["y"] = CY + ny * (ARENA - BR)
        # ball vs ball
        a, c = B
        dx, dy = c["x"] - a["x"], c["y"] - a["y"]
        d = math.hypot(dx, dy) or 1e-6
        if d < 2 * BR:
            nx, ny = dx / d, dy / d
            rel = (c["vx"] - a["vx"]) * nx + (c["vy"] - a["vy"]) * ny
            if rel < 0:
                for o, s in ((a, 1), (c, -1)):
                    o["vx"] += s * rel * nx
                    o["vy"] += s * rel * ny
                self.events.append(("bump", 0))
            push = (2 * BR - d) / 2
            a["x"] -= nx * push
            a["y"] -= ny * push
            c["x"] += nx * push
            c["y"] += ny * push
        # satellites
        for k in range(2):
            o = B[1 - k]
            for j in range(B[k]["sats"]):
                sx, sy = self.sat_pos(k, j)
                if (sx - o["x"]) ** 2 + (sy - o["y"]) ** 2 < (BR + SAT_R) ** 2:
                    key = (k, j)
                    if t - self.cool.get(key, -9) > 0.35:
                        self.cool[key] = t
                        o["hp"] = max(0.0, o["hp"] - self.dmg)
                        B[k]["hits"] += 1
                        if B[k]["hits"] % 3 == 0 and B[k]["sats"] < MAX_SATS:
                            B[k]["sats"] += 1
                            self.events.append(("grow", k, sx, sy))
                        self.events.append(("hit", k, sx, sy))
                        if o["hp"] <= 0:
                            self.winner = k
                            self.events.append(("ko", k, o["x"], o["y"]))
                            return k
        # clashes
        for j in range(B[0]["sats"]):
            p0 = self.sat_pos(0, j)
            for i in range(B[1]["sats"]):
                p1 = self.sat_pos(1, i)
                if (p0[0] - p1[0]) ** 2 + (p0[1] - p1[1]) ** 2 < (2 * SAT_R) ** 2:
                    if t - self.cool.get("clash", -9) > 0.3:
                        self.cool["clash"] = t
                        B[0]["dir"] *= -1
                        B[1]["dir"] *= -1
                        self.events.append(("clash", 0, (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2))
        diff = B[0]["hp"] - B[1]["hp"]
        lead = 0 if diff > 0.5 else 1 if diff < -0.5 else self.lead
        if lead is not None and self.lead is not None and lead != self.lead:
            self.lead_changes += 1
        self.lead = lead
        return None


def _presim(p, seed, tmax, sub):
    sim = _Sim(p, seed)
    dt = 1.0 / (FPS * sub)
    frame = 0
    while True:
        t0 = frame / FPS
        if t0 > tmax:
            return None, sim
        for s in range(sub):
            if sim.step(dt, t0 + s * dt) is not None:
                return t0 + s * dt, sim
        frame += 1


class OrbitDuel(Mechanic):
    substeps = 3

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        aim = tuple(p.get("aim", (24.0, 31.0)))
        mid = sum(aim) / 2
        seeds = [int(s) for s in rng.integers(1 << 30, size=24)]
        best, fallback, fb = None, seeds[0], None
        for s in seeds:
            tt, sim = _presim(p, s, aim[1] + 3, self.substeps)
            if tt is not None and aim[0] <= tt <= aim[1]:
                w = sim.b[sim.winner]
                drama = sim.lead_changes * 2 + (HP0 - w["hp"]) / 25.0
                if best is None or drama > best[0]:
                    best = (drama, s)
                if drama >= 9:
                    break
            else:
                score = abs((tt if tt is not None else aim[1] + 6) - mid)
                if fb is None or score < fb:
                    fb, fallback = score, s
        seed = best[1] if best else fallback
        p["picked"] = seed
        self.sim = _Sim(p, seed)
        self.names = list(p["teams"])
        self.cols = [TEAMS[n] for n in self.names]
        self.shown_hp = [HP0, HP0]
        self.hurt = [0.0, 0.0]
        self.trails = [[], []]
        self.winner = None
        self.shake = 0.0

    def step(self, dt, t):
        sim = self.sim
        sim.step(dt, t)
        for k in range(2):
            self.hurt[k] = max(0.0, self.hurt[k] - dt * 4)
        self.shake = max(0.0, self.shake - dt * 3)
        if self.done_t is not None:
            return True
        for ev in sim.events:
            kind, k = ev[0], ev[1]
            if kind == "wall":
                self.play(t, None, 0.35)
            elif kind == "bump":
                self.play(t, None, 0.5, "pop")
            elif kind == "hit":
                self.hurt[1 - k] = 1.0
                self.play(t, None, 0.7)
                self.play(t + 0.04, None, 0.45, "pop")
                if self.render:
                    self._spark(ev[2], ev[3], self.cols[k], 18)
            elif kind == "grow":
                if self.render:
                    self.events.append((t, 180.0, 0.35, "boom"))
            elif kind == "clash":
                if self.render:
                    self._spark(ev[2], ev[3], (1, 1, 1), 26)
                    self.events.append((t, 1200.0, 0.3, "pop"))
            elif kind == "ko":
                self.winner = k
                self.outcome = self.names[k].lower()
                self.done_t = t
                self.shake = 1.0
                if self.render:
                    self._spark(ev[2], ev[3], self.cols[1 - k], 220, 1100)
                    confetti(self.parts, self.fx, {"colors": [self.cols[k], (1, 1, 1)]}, 220,
                             sim.b[k]["x"], sim.b[k]["y"])
                self.fanfare(t)
                return True
        return False

    def _spark(self, x, y, col, n, speed=500):
        ang = self.fx.uniform(0, TAU, n)
        sp = self.fx.uniform(0.3, 1.0, n) * speed
        vel = np.stack([np.cos(ang) * sp, np.sin(ang) * sp], 1)
        pts = np.tile([x, y], (n, 1))
        self.parts.burst(pts, vel, np.tile(col, (n, 1)), size=5, life=0.7)

    def draw(self, cr, t):
        sim = self.sim
        cr.set_line_width(10)
        cr.set_source_rgba(1, 1, 1, 0.22)
        cr.arc(CX, CY, ARENA, 0, TAU)
        cr.stroke()
        for k, b in enumerate(sim.b):
            if self.winner is not None and k != self.winner and t >= self.done_t:
                continue   # the loser has shattered
            col = self.cols[k]
            tr = self.trails[k]
            tr.append((b["x"], b["y"]))
            del tr[:-9]
            for j, (x, y) in enumerate(tr[:-1]):
                a = (j + 1) / len(tr)
                cr.set_source_rgba(*col, 0.07 * a)
                cr.arc(x, y, BR * (0.6 + 0.4 * a), 0, TAU)
                cr.fill()
            cr.set_line_width(2)
            cr.set_source_rgba(*col, 0.25)
            cr.arc(b["x"], b["y"], ORB, 0, TAU)
            cr.stroke()
            h = self.hurt[k]
            body = tuple(c * (1 - h) + h for c in col)
            draw_ball(cr, b["x"], b["y"], BR, body)
            text(cr, f"{int(math.ceil(b['hp']))}", b["x"], b["y"], 40, (0.05, 0.05, 0.08), 0.85, shadow=False)
            for j in range(b["sats"]):
                sx, sy = sim.sat_pos(k, j)
                draw_ball(cr, sx, sy, SAT_R, tuple(min(1, c * 0.6 + 0.45) for c in col), 1.2)

    def hud(self, cr, t):
        sim = self.sim
        for k in range(2):
            target = sim.b[k]["hp"]
            self.shown_hp[k] += (target - self.shown_hp[k]) * 0.25
            x0 = 70 if k == 0 else 610
            w = 400
            col = self.cols[k]
            anchor_x = x0 if k == 0 else x0 + w
            cr.select_font_face("Inter", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(46)
            tw = cr.text_extents(self.names[k]).x_advance
            text(cr, self.names[k], anchor_x if k == 0 else anchor_x - tw, 390, 46, col, anchor="left")
            cr.set_source_rgba(1, 1, 1, 0.12)
            cr.rectangle(x0, 430, w, 30)
            cr.fill()
            frac = max(0.0, self.shown_hp[k] / HP0)
            ghost = max(0.0, target / HP0)
            cr.set_source_rgba(1, 1, 1, 0.55)
            cr.rectangle(x0 if k == 0 else x0 + w * (1 - frac), 430, w * frac, 30)
            cr.fill()
            cr.set_source_rgb(*col)
            cr.rectangle(x0 if k == 0 else x0 + w * (1 - ghost), 430, w * ghost, 30)
            cr.fill()
        text(cr, "VS", CX, 445, 40, (1, 1, 1), 0.8)

    def finale_text(self):
        return f"{self.names[self.winner]} WINS!"

    def finale_draw(self, cr, t):
        self.finale_rgb = self.cols[self.winner]
        self.finale_y = 1540
        super().finale_draw(cr, t)


CLASS = OrbitDuel
