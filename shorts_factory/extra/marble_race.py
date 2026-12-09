"""Marble race: 5-6 named marbles race down a tall procedural course (peg fields,
zigzag ramps, spinning bars, bottleneck funnels) to a checkered finish line. The
camera follows the pack and zooms out when it spreads, so every marble stays in
view; a live top-3 board re-sorts on each overtake.

Why it holds: "Pick a marble" makes the viewer bet before the start; overtakes
and funnel jams keep flipping the order; the finish is a photo-finish moment.
The pre-run keeps the launch with the most lead changes that lands in the window.
"""
from __future__ import annotations

import math
import random

import cairo
import numpy as np

from engine import CX, FPS, H, W, confetti, text
from mechanics import Mechanic, TAU

from extra._teams import TEAMS, ball as draw_ball, chips, pick_teams

NAME = "marble_race"
CATEGORY = "marble_race"
TUNE = ("g", 500.0, 5000.0)    # gravity: stronger gravity finishes sooner
TITLES = ["Pick a marble before the race 👇", "{N} marbles, 1 winner. Pick one 👇",
          "Which color wins the race? 🤔"]

MR = 23.0          # marble radius
XL, XR = 70.0, 1010.0
SEC = 900.0        # section height
E = 0.42           # restitution against the course
CLIP_TOP = 500.0
KINDS = ["pegs", "zigzag", "spinners", "funnel"]


def sample(rng, winter=False):
    n = int(rng.choice([5, 6]))
    sections = int(rng.choice([8, 9, 10]))
    order = [str(k) for k in rng.choice(KINDS, size=sections)]
    order[0] = "pegs"
    p = {"marbles": n, "target": n, "teams": pick_teams(rng, n, False),
         "sections": sections, "layout": order, "g": float(rng.uniform(1200, 1700))}
    key = (n, sections, "".join(k[0] for k in order))
    return p, key


def adjust(p, rng, window, short, winter):
    p["aim"] = [float(window[0]) + 0.8, float(window[1]) - 0.4]
    if short:
        p["sections"] = 5
        p["layout"] = p["layout"][:5]


# ---------------------------------------------------------------- course

def build_course(p, rr):
    """Static segments, pegs and spinners, plus a bucket index by section."""
    segs, pegs, spins = [], [], []
    y0 = 300.0
    for s, kind in enumerate(p["layout"]):
        top = y0 + s * SEC
        if kind == "pegs":
            sp = 118.0
            for row in range(7):
                y = top + 120 + row * sp * 0.87
                off = (sp / 2) * (row % 2) + rr.uniform(-8, 8)
                x = XL + 40 + off
                while x < XR - 30:
                    pegs.append((x, y, 11.0))
                    x += sp
        elif kind == "zigzag":
            for k in range(3):
                y = top + 150 + k * 250
                if k % 2 == 0:
                    segs.append((XL, y, XR - 140, y + 120))
                else:
                    segs.append((XR, y, XL + 140, y + 120))
        elif kind == "spinners":
            for k, (x, y) in enumerate(((330, top + 260), (750, top + 260), (540, top + 600))):
                spins.append({"x": x, "y": y, "L": 150.0, "w": rr.choice([-1, 1]) * rr.uniform(2.2, 3.4),
                              "ph": rr.uniform(0, TAU)})
            for x in (150, 930):
                pegs.append((x, top + 450, 14.0))
        else:  # funnel: a V into a gap about two marbles wide
            gap = 2 * MR * rr.uniform(2.1, 2.8)
            yb = top + 560
            segs.append((XL, top + 200, CX - gap / 2, yb))
            segs.append((XR, top + 200, CX + gap / 2, yb))
            pegs.append((CX, yb + 150, 16.0))
    finish = y0 + len(p["layout"]) * SEC + 80
    return segs, pegs, spins, finish


def _bucket(items, ykey):
    out = {}
    for it in items:
        for b in ykey(it):
            out.setdefault(b, []).append(it)
    return out


class _Sim:
    def __init__(self, p, seed):
        rr = random.Random(seed)
        self.rr = rr
        self.g = p["g"]
        self.segs, self.pegs, self.spins, self.finish = build_course(p, random.Random(seed ^ 0x5EED))
        self.seg_b = _bucket(self.segs, lambda s: range(int(min(s[1], s[3]) // 300) - 1,
                                                        int(max(s[1], s[3]) // 300) + 2))
        self.peg_b = _bucket(self.pegs, lambda q: range(int(q[1] // 300) - 1, int(q[1] // 300) + 2))
        self.spin_b = _bucket(self.spins, lambda q: range(int(q["y"] // 300) - 1, int(q["y"] // 300) + 2))
        n = p["marbles"]
        self.m = []
        xs = np.linspace(XL + 120, XR - 120, n)
        for k in range(n):
            self.m.append({"x": float(xs[k]) + rr.uniform(-15, 15), "y": 180.0 + rr.uniform(-20, 20),
                           "vx": rr.uniform(-80, 80), "vy": rr.uniform(250, 350), "done": False})
        self.winner = None
        self.lead = None
        self.lead_changes = 0
        self.events = []
        self.t = 0.0

    def spin_seg(self, s, t):
        a = s["ph"] + s["w"] * t
        dx, dy = math.cos(a) * s["L"], math.sin(a) * s["L"]
        return (s["x"] - dx, s["y"] - dy, s["x"] + dx, s["y"] + dy)

    def _hit_point(self, m, px, py, rad, svx=0.0, svy=0.0):
        dx, dy = m["x"] - px, m["y"] - py
        d2 = dx * dx + dy * dy
        lim = MR + rad
        if d2 >= lim * lim:
            return False
        d = math.sqrt(d2) or 1e-6
        nx, ny = dx / d, dy / d
        m["x"] = px + nx * lim
        m["y"] = py + ny * lim
        rvx, rvy = m["vx"] - svx, m["vy"] - svy
        vn = rvx * nx + rvy * ny
        if vn < 0:
            m["vx"] -= (1 + E) * vn * nx
            m["vy"] -= (1 + E) * vn * ny
            m["vx"] *= 0.995
            return -vn > 160
        return False

    def _hit_seg(self, m, s, svx=0.0, svy=0.0):
        x1, y1, x2, y2 = s
        ex, ey = x2 - x1, y2 - y1
        L2 = ex * ex + ey * ey
        u = max(0.0, min(1.0, ((m["x"] - x1) * ex + (m["y"] - y1) * ey) / L2))
        return self._hit_point(m, x1 + ex * u, y1 + ey * u, 4.0, svx, svy)

    def step(self, dt, t):
        self.events = []
        if self.winner is not None:
            return self.winner
        for k, m in enumerate(self.m):
            m["vy"] += self.g * dt
            m["x"] += m["vx"] * dt
            m["y"] += m["vy"] * dt
            sp = math.hypot(m["vx"], m["vy"])
            if sp > 1400:
                m["vx"] *= 1400 / sp
                m["vy"] *= 1400 / sp
            if m["x"] < XL + MR:
                m["x"] = XL + MR
                m["vx"] = abs(m["vx"]) * E
            elif m["x"] > XR - MR:
                m["x"] = XR - MR
                m["vx"] = -abs(m["vx"]) * E
            b = int(m["y"] // 300)
            loud = False
            for s in self.seg_b.get(b, ()):
                loud |= self._hit_seg(m, s)
            for q in self.peg_b.get(b, ()):
                loud |= self._hit_point(m, q[0], q[1], q[2])
            for s in self.spin_b.get(b, ()):
                seg = self.spin_seg(s, t)
                # surface velocity at the marble's projection (rigid rotation about the hub)
                rx, ry = m["x"] - s["x"], m["y"] - s["y"]
                loud |= self._hit_seg(m, seg, -s["w"] * ry, s["w"] * rx)
            if loud:
                self.events.append(("tick", k))
            if m["y"] - MR > self.finish and self.winner is None:
                self.winner = k
                self.events.append(("finish", k))
        ms = self.m
        for i in range(len(ms)):
            a = ms[i]
            for j in range(i + 1, len(ms)):
                c = ms[j]
                dx, dy = c["x"] - a["x"], c["y"] - a["y"]
                d2 = dx * dx + dy * dy
                if d2 < (2 * MR) ** 2:
                    d = math.sqrt(d2) or 1e-6
                    nx, ny = dx / d, dy / d
                    rel = (c["vx"] - a["vx"]) * nx + (c["vy"] - a["vy"]) * ny
                    if rel < 0:
                        imp = -0.9 * rel
                        a["vx"] -= imp * nx
                        a["vy"] -= imp * ny
                        c["vx"] += imp * nx
                        c["vy"] += imp * ny
                    push = (2 * MR - d) / 2
                    a["x"] -= nx * push
                    a["y"] -= ny * push
                    c["x"] += nx * push
                    c["y"] += ny * push
        lead = max(range(len(ms)), key=lambda i: ms[i]["y"])
        if self.lead is not None and lead != self.lead and ms[lead]["y"] - ms[self.lead]["y"] > 2 * MR:
            self.lead_changes += 1
            self.events.append(("overtake", lead))
            self.lead = lead
        elif self.lead is None:
            self.lead = lead
        return self.winner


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


class MarbleRace(Mechanic):
    substeps = 4

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        aim = tuple(p.get("aim", (24.0, 31.0)))
        mid = sum(aim) / 2
        seeds = [int(s) for s in rng.integers(1 << 30, size=10)]
        best, fallback, fb = None, seeds[0], None
        for s in seeds:
            tt, sim = _presim(p, s, aim[1] + 3, self.substeps)
            if tt is not None and aim[0] <= tt <= aim[1]:
                ys = sorted((m["y"] for m in sim.m), reverse=True)
                drama = sim.lead_changes + 3.0 * math.exp(-(ys[0] - ys[1]) / 120.0)  # photo finish
                if best is None or drama > best[0]:
                    best = (drama, s)
                if drama >= 8:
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
        self.cam_y = 180.0 - 230.0
        self.zoom = 1.0
        self.winner = None
        self.flash = 0.0
        self.trails = [[] for _ in self.sim.m]

    def debug(self):
        return {"lead_changes": self.sim.lead_changes}

    def step(self, dt, t):
        sim = self.sim
        sim.step(dt, t)
        self.flash = max(0.0, self.flash - dt * 2)
        if self.done_t is not None:
            for m in sim.m:   # keep the rest rolling in after the winner
                if m["y"] < sim.finish + 260:
                    m["vy"] += sim.g * dt * 0.5
                    m["y"] += m["vy"] * dt * 0.5
            return True
        for ev in sim.events:
            if ev[0] == "tick":
                self.play(t, None, 0.3)
            elif ev[0] == "overtake":
                self.flash = 1.0
                self.play(t, None, 0.55, "pop")
            elif ev[0] == "finish":
                k = ev[1]
                self.winner = k
                self.outcome = self.names[k].lower()
                self.done_t = t
                if self.render:
                    m = sim.m[k]
                    sx, sy = self.to_screen(m["x"], sim.finish)
                    confetti(self.parts, self.fx, {"colors": [self.cols[k], (1, 1, 1)]}, 260, sx, sy)
                self.fanfare(t)
                return True
        return False

    # ---------------------------------------------------------------- camera
    def _update_cam(self):
        """Follow the leader (kept in the lower part of the screen), zooming out just enough
        to keep the top 3 in view; after the finish the camera settles on the line."""
        sim = self.sim
        ys = sorted((m["y"] for m in sim.m), reverse=True)
        lead = min(ys[0], sim.finish + 60)
        third = ys[min(2, len(ys) - 1)]
        target_zoom = max(0.75, min(1.0, 950.0 / (lead - third + 520.0)))
        if self.done_t is not None:
            target_zoom = self.zoom
        self.zoom += (target_zoom - self.zoom) * 0.05
        target_y = lead - 230.0 / self.zoom
        self.cam_y += (target_y - self.cam_y) * 0.10

    def to_screen(self, x, y):
        return CX + (x - CX) * self.zoom, 1010 + (y - self.cam_y) * self.zoom

    def draw(self, cr, t):
        self._update_cam()
        sim = self.sim
        z = self.zoom
        cr.save()
        cr.rectangle(0, CLIP_TOP, W, H - CLIP_TOP)   # keep the course out of the title/leaderboard band
        cr.clip()
        cr.translate(CX, 1010)
        cr.scale(z, z)
        cr.translate(-CX, -self.cam_y)
        top = self.cam_y - 1010 / z - 40
        bot = self.cam_y + (H - 1010) / z + 40
        # side walls
        cr.set_source_rgba(1, 1, 1, 0.18)
        cr.rectangle(XL - 8, top, 8, bot - top)
        cr.rectangle(XR, top, 8, bot - top)
        cr.fill()
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        for s in sim.segs:
            if max(s[1], s[3]) < top or min(s[1], s[3]) > bot:
                continue
            cr.set_line_width(10)
            cr.set_source_rgba(0.85, 0.88, 1.0, 0.85)
            cr.move_to(s[0], s[1])
            cr.line_to(s[2], s[3])
            cr.stroke()
        for (x, y, r) in sim.pegs:
            if top < y < bot:
                cr.set_source_rgba(0.85, 0.88, 1.0, 0.9)
                cr.arc(x, y, r, 0, TAU)
                cr.fill()
        for s in sim.spins:
            if top - 200 < s["y"] < bot + 200:
                x1, y1, x2, y2 = sim.spin_seg(s, t)
                cr.set_line_width(14)
                cr.set_source_rgba(1.0, 0.75, 0.3, 0.95)
                cr.move_to(x1, y1)
                cr.line_to(x2, y2)
                cr.stroke()
                cr.set_source_rgb(1, 1, 1)
                cr.arc(s["x"], s["y"], 9, 0, TAU)
                cr.fill()
        # finish line
        fy = sim.finish
        if top < fy + 40 and fy - 40 < bot:
            sq = 36.0
            for i in range(int((XR - XL) / sq) + 1):
                for j in range(2):
                    cr.set_source_rgb(*((1, 1, 1) if (i + j) % 2 == 0 else (0.08, 0.08, 0.1)))
                    cr.rectangle(XL + i * sq, fy + j * sq, sq, sq)
                    cr.fill()
            text(cr, "FINISH", CX, fy - 50, 64, (1, 1, 1))
        for k, m in enumerate(sim.m):
            col = self.cols[k]
            tr = self.trails[k]
            tr.append((m["x"], m["y"]))
            del tr[:-8]
            for j, (x, y) in enumerate(tr[:-1]):
                a = (j + 1) / len(tr)
                cr.set_source_rgba(*col, 0.13 * a)
                cr.arc(x, y, MR * (0.5 + 0.5 * a), 0, TAU)
                cr.fill()
            draw_ball(cr, m["x"], m["y"], MR, col)
        cr.restore()
        bg = self.pal["bg"]
        fade = cairo.LinearGradient(0, CLIP_TOP, 0, CLIP_TOP + 70)
        fade.add_color_stop_rgba(0, *bg, 1.0)
        fade.add_color_stop_rgba(1, *bg, 0.0)
        cr.set_source(fade)
        cr.rectangle(0, CLIP_TOP, W, 70)
        cr.fill()

    def hud(self, cr, t):
        sim = self.sim
        order = sorted(range(len(sim.m)), key=lambda i: -sim.m[i]["y"])
        if self.winner is not None:
            order.remove(self.winner)
            order.insert(0, self.winner)
        chips(cr, [(f"{r + 1}. {self.names[i]}", self.cols[i]) for r, i in enumerate(order[:3])], 420, 42, 30)
        lead = sim.m[order[0]]
        pct = max(0.0, min(1.0, (lead["y"] - 180) / (sim.finish - 180)))
        cr.set_source_rgba(1, 1, 1, 0.14)
        cr.rectangle(140, 462, 800, 12)
        cr.fill()
        cr.set_source_rgb(*self.cols[order[0]])
        cr.rectangle(140, 462, 800 * pct, 12)
        cr.fill()
        if self.flash > 0 and self.done_t is None:
            text(cr, "NEW LEADER!", CX, 1540, 44, self.cols[order[0]], self.flash)

    def finale_text(self):
        return f"{self.names[self.winner]} WINS!"

    def finale_draw(self, cr, t):
        self.finale_rgb = self.cols[self.winner]
        self.finale_y = 760
        super().finale_draw(cr, t)


CLASS = MarbleRace
