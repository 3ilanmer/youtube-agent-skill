"""The simulations. Each one is deterministic for a given seed and params,
so a headless pre-run can tune it to a target length before the real render."""
from __future__ import annotations

import colorsys
import math

import numpy as np

from engine import (CX, CY, FPS, H, W, Particles, confetti, glow_circle, midi_freq, pal_color,
                    scale_freq, text, wrap_text)

TAU = 2 * math.pi


def hue_name(rgb):
    h, s, v = colorsys.rgb_to_hsv(*rgb)
    if s < 0.25:
        return "WHITE"
    deg = h * 360
    for lim, name in ((15, "RED"), (40, "ORANGE"), (68, "YELLOW"), (160, "GREEN"),
                      (195, "CYAN"), (255, "BLUE"), (290, "PURPLE"), (340, "PINK"), (361, "RED")):
        if deg < lim:
            return name
    return "RED"


class Mechanic:
    substeps = 4
    finale_len = 2.6

    def __init__(self, rng, pal, music, params):
        self.rng = rng
        self.pal = pal
        self.music = music
        self.p = params
        self.events = []
        self.parts = Particles()
        self.note_i = 0
        self.done_t = None
        self.render = True
        # separate stream for visual-only randomness so a headless pre-run and the
        # real render follow the exact same physics
        self.fx = np.random.default_rng(int(rng.integers(1 << 30)))

    # sound -------------------------------------------------------------
    def play(self, t, idx=None, gain=0.6, kind="hit", octave_span=2):
        if not self.render:
            return
        m = self.music
        if idx is None and m.get("melody"):
            mel = m["melody"]
            if kind == "hit":
                semis = mel[self.note_i % len(mel)]
                self.note_i += 1
            else:  # pops/booms reuse the last note so they don't skip ahead in the tune
                semis = mel[(self.note_i - 1) % len(mel)]
            self.events.append((t, midi_freq(m["root"] + 12 + semis), gain, kind))
            return
        if idx is None:
            n = len(m["scale"]) * octave_span
            # up-and-down arpeggio so the melody never jumps back to the bottom
            k = self.note_i % (2 * n - 2) if n > 1 else 0
            idx = k if k < n else 2 * n - 2 - k
            self.note_i += 1
        f = scale_freq(m["root"], m["scale"], idx)
        self.events.append((t, f, gain, kind))

    def fanfare(self, t):
        if not self.render:
            return
        n = len(self.music["scale"])
        for j, idx in enumerate([0, 2, 4, n, n + 2, n + 4, 2 * n]):
            self.play(t + 0.07 * j, idx, 0.7)
        self.events.append((t, 60.0, 1.0, "boom"))

    # hooks for subclasses ----------------------------------------------
    def step(self, dt, t):  # return True when the run is finished
        raise NotImplementedError

    def draw(self, cr, t):
        raise NotImplementedError

    def hud(self, cr, t):
        pass

    def finale_text(self):
        return "DONE!"

    def finale_draw(self, cr, t):
        k = (t - self.done_t)
        a = min(1.0, k / 0.25)
        scale = 1.0 + 0.25 * math.exp(-k * 6)
        text(cr, self.finale_text(), CX, CY, 132 * scale, (1, 1, 1), a)


# ======================================================================
class RingEscape(Mechanic):
    """A ball bounces inside rotating rings; passing through a ring's gap breaks it."""

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        self.n = p["rings"]
        self.r_in, self.r_out = 105.0, 500.0
        self.radii = np.linspace(self.r_in, self.r_out, self.n)
        sp = (self.r_out - self.r_in) / max(1, self.n - 1)
        self.lw = max(4.0, min(14.0, sp * 0.5))
        self.alive = np.ones(self.n, bool)
        k = np.arange(self.n)
        sign = np.where(k % 2 == 1, -1.0, 1.0) if p["alternate"] else 1.0
        self.omega = p["w0"] * (1 + p["w_inc"] * k) * sign
        self.phase0 = k * p["twist"]
        self.gap = math.radians(p["gap_deg"])
        self.br = p["ball_r"]
        self.g = p["gravity"]
        self.pos = np.array([CX, CY - 20.0])
        ang = rng.uniform(0, TAU)
        self.vel = np.array([math.cos(ang), math.sin(ang)]) * 650
        self.trail = []
        self.cur = 0
        self.broken_at = {}

    def ring_angle(self, i, t):
        return self.phase0[i] + self.omega[i] * t

    def step(self, dt, t):
        if self.cur >= self.n:
            return True
        self.vel[1] += self.g * dt
        self.pos += self.vel * dt
        d_vec = self.pos - (CX, CY)
        d = math.hypot(*d_vec)
        R = self.radii[self.cur] - self.lw / 2
        if d + self.br >= R:
            nrm = d_vec / max(d, 1e-6)
            a = (math.atan2(nrm[1], nrm[0]) - self.ring_angle(self.cur, t)) % TAU
            if a < self.gap:
                self.alive[self.cur] = False
                self.broken_at[self.cur] = t
                self._shatter(self.cur, t)
                self.play(t, None, 0.55, "pop")
                self.cur += 1
                if self.cur >= self.n:
                    self.done_t = t
                    confetti(self.parts, self.fx, self.pal, 300, *self.pos)
                    self.fanfare(t)
                    return True
            else:
                vn = self.vel @ nrm
                if vn > 0:
                    self.vel -= 2 * vn * nrm
                    j = self.rng.uniform(-0.06, 0.06)
                    c, s = math.cos(j), math.sin(j)
                    self.vel = np.array([c * self.vel[0] - s * self.vel[1], s * self.vel[0] + c * self.vel[1]])
                    sp = math.hypot(*self.vel)
                    want = min(max(sp, self.p["vmin"]), 2400)
                    self.vel *= want / max(sp, 1e-6)
                    self.play(t, None, 0.6)
                self.pos = np.array([CX, CY]) + nrm * (R - self.br - 0.5)
        return False

    def after(self, dt):
        self.pos += self.vel * dt

    def _shatter(self, i, t):
        if not self.render:
            return
        r = self.radii[i]
        n = 70
        ang = self.fx.uniform(0, TAU, n)
        pts = np.stack([CX + np.cos(ang) * r, CY + np.sin(ang) * r], 1)
        sp = self.fx.uniform(150, 650, n)
        vel = np.stack([np.cos(ang) * sp, np.sin(ang) * sp], 1)
        col = np.tile(pal_color(self.pal, i / max(1, self.n - 1)), (n, 1))
        self.parts.burst(pts, vel, col, size=self.lw * 0.45 + 2, life=1.0)

    def draw(self, cr, t):
        for i in range(self.n):
            if not self.alive[i]:
                continue
            rgb = pal_color(self.pal, i / max(1, self.n - 1))
            a0 = self.ring_angle(i, t) + self.gap
            a1 = a0 + TAU - self.gap
            r = self.radii[i]
            cr.set_line_cap(1)
            for lw, al in ((self.lw * 2.4, 0.08), (self.lw, 1.0)):
                cr.set_line_width(lw)
                cr.set_source_rgba(*rgb, al)
                cr.arc(CX, CY, r, a0, a1)
                cr.stroke()
        self.trail.append(self.pos.copy())
        self.trail = self.trail[-18:]
        for k, (x, y) in enumerate(self.trail):
            a = (k + 1) / len(self.trail)
            cr.set_source_rgba(1, 1, 1, 0.25 * a)
            cr.arc(x, y, self.br * (0.4 + 0.6 * a), 0, TAU)
            cr.fill()
        glow_circle(cr, *self.pos, self.br, (1, 1, 1))

    def hud(self, cr, t):
        left = self.n - self.cur
        text(cr, f"{left}", CX, 405, 120, (1, 1, 1))
        text(cr, "RINGS LEFT", CX, 475, 34, (0.8, 0.8, 0.85))

    def finale_text(self):
        return "ESCAPED!"


# ======================================================================
class SplitOverflow(Mechanic):
    """Every wall hit can split a ball in two; at the target count the container shatters."""

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        self.R = 450.0
        self.target = p["target"]
        self.br = 11.0 if self.target <= 400 else 8.5
        self.g = p["gravity"]
        self.P = np.array([[CX, CY - 200.0]])
        a = rng.uniform(0, TAU)
        self.V = np.array([[math.cos(a) * 600, math.sin(a) * 600]])
        self.C = np.array([0.0])
        self.bar = p["bar"]
        self.bar_w = p["bar_speed"]
        self.bar_L = self.R * 0.62
        self.shattered = False

    def bar_angle(self, t):
        return self.bar_w * t

    def step(self, dt, t):
        c = np.array([CX, CY])
        self.V[:, 1] += self.g * dt
        self.P += self.V * dt
        if self.shattered:
            return True
        q = self.P - c
        d = np.hypot(q[:, 0], q[:, 1])
        hit = d + self.br > self.R
        spawned = 0
        if hit.any():
            nrm = q[hit] / d[hit, None]
            vn = np.sum(self.V[hit] * nrm, 1)
            out = vn > 0
            V = self.V[hit]
            V[out] -= 2 * vn[out, None] * nrm[out]
            self.V[hit] = V
            self.P[hit] = c + nrm * (self.R - self.br - 0.3)
            idx = np.nonzero(hit)[0][out]
            if len(idx):
                # chance falls with sqrt(count): growth is roughly quadratic instead of
                # exponential, so the middle of the video is busy, not empty
                roll = self.rng.random(len(idx)) < min(1.0, self.p["split_p"] / math.sqrt(len(self.P)))
                kids = idx[roll]
                room = self.target - len(self.P)
                kids = kids[:max(0, room)]
                if len(kids):
                    ang = self.rng.uniform(-0.5, 0.5, len(kids))
                    vx, vy = self.V[kids, 0], self.V[kids, 1]
                    nv = np.stack([vx * np.cos(ang) - vy * np.sin(ang), vx * np.sin(ang) + vy * np.cos(ang)], 1)
                    self.P = np.vstack([self.P, self.P[kids]])
                    self.V = np.vstack([self.V, nv])
                    n0 = len(self.C)
                    self.C = np.concatenate([self.C, ((n0 + np.arange(len(kids))) * 0.618034) % 1.0])
                    spawned = len(kids)
                for _ in range(min(spawned, 2)):
                    self.play(t, None, 0.55)
                if not spawned and self.fx.random() < 0.3:
                    self.play(t, None, 0.25, "pop")
        if self.bar:
            th = self.bar_angle(t)
            u = np.array([math.cos(th), math.sin(th)])
            nv = np.array([-u[1], u[0]])
            q = self.P - c
            along = q @ u
            perp = q @ nv
            bw = 9.0
            m = (np.abs(along) < self.bar_L) & (np.abs(perp) < self.br + bw)
            if m.any():
                sgn = np.sign(perp[m])
                sgn[sgn == 0] = 1
                vbar = self.bar_w * along[m]  # velocity of bar point along nv
                vrel = self.V[m] @ nv - vbar
                approaching = vrel * sgn < 0
                Vm = self.V[m]
                Vm[approaching] -= (2 * vrel[approaching])[:, None] * nv
                self.V[m] = Vm
                self.P[m] = c + along[m, None] * u + (sgn * (self.br + bw + 0.3))[:, None] * nv
        sp = np.hypot(self.V[:, 0], self.V[:, 1])
        fast = sp > 2200
        if fast.any():
            self.V[fast] *= (2200 / sp[fast])[:, None]
        if len(self.P) >= self.target:
            self.shattered = True
            self.done_t = t
            self._shatter(t)
            return True
        return False

    def _shatter(self, t):
        q = self.P - (CX, CY)
        d = np.hypot(q[:, 0], q[:, 1]) + 1e-6
        self.V += q / d[:, None] * self.fx.uniform(500, 1100, (len(self.P), 1))
        if self.render:
            n = 160
            ang = self.fx.uniform(0, TAU, n)
            pts = np.stack([CX + np.cos(ang) * self.R, CY + np.sin(ang) * self.R], 1)
            sp = self.fx.uniform(300, 900, n)
            vel = np.stack([np.cos(ang) * sp, np.sin(ang) * sp], 1)
            self.parts.burst(pts, vel, np.tile((0.9, 0.95, 1.0), (n, 1)), size=5, life=1.6)
        self.fanfare(t)

    def draw(self, cr, t):
        if not self.shattered:
            cr.set_line_width(7)
            cr.set_source_rgba(1, 1, 1, 0.9)
            cr.arc(CX, CY, self.R + 3.5, 0, TAU)
            cr.stroke()
            if self.bar:
                th = self.bar_angle(t)
                u = (math.cos(th), math.sin(th))
                cr.set_line_width(18)
                cr.set_line_cap(1)
                cr.set_source_rgba(1, 1, 1, 0.95)
                cr.move_to(CX - u[0] * self.bar_L, CY - u[1] * self.bar_L)
                cr.line_to(CX + u[0] * self.bar_L, CY + u[1] * self.bar_L)
                cr.stroke()
        glow = len(self.P) < 120
        for (x, y), u in zip(self.P, self.C):
            if -50 < x < W + 50 and -50 < y < H + 50:
                glow_circle(cr, x, y, self.br, pal_color(self.pal, u % 1.0), glow=glow)

    def hud(self, cr, t):
        text(cr, f"{len(self.P)}", CX, 405, 120)
        text(cr, f"/ {self.target}", CX, 475, 36, (0.8, 0.8, 0.85))

    def finale_text(self):
        return "OVERFLOW!"


# ======================================================================
class GrowBall(Mechanic):
    """A ball grows a little on every bounce until it fills its circle."""

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        self.R = 460.0
        self.r = 16.0
        self.dr = p["dr"]
        self.g = p["gravity"]
        self.pos = np.array([CX + rng.uniform(-80, 80), CY - 150.0])
        a = rng.uniform(0, TAU)
        self.vel = np.array([math.cos(a), math.sin(a)]) * 700
        self.stamps = []
        self.bounces = 0

    def step(self, dt, t):
        if self.r >= self.R * 0.965:
            return True
        self.vel[1] += self.g * dt
        self.pos += self.vel * dt
        q = self.pos - (CX, CY)
        d = math.hypot(*q)
        if d + self.r >= self.R:
            nrm = q / max(d, 1e-6)
            vn = self.vel @ nrm
            if vn > 0:
                self.vel -= 2 * vn * nrm
                j = self.rng.uniform(-0.08, 0.08)
                c, s = math.cos(j), math.sin(j)
                self.vel = np.array([c * self.vel[0] - s * self.vel[1], s * self.vel[0] + c * self.vel[1]])
                sp = math.hypot(*self.vel)
                self.vel *= min(max(sp, self.p["vmin"]), 2300) / max(sp, 1e-6)
                self.bounces += 1
                self.r = min(self.R * 0.97, self.r + self.dr)
                self.play(t, None, 0.65, octave_span=3)
                if self.render:
                    self.stamps.append((self.pos.copy(), self.r, (self.bounces * 0.013) % 1.0))
                    self.stamps = self.stamps[-160:]
                if self.r >= self.R * 0.965:
                    self.done_t = t
                    confetti(self.parts, self.fx, self.pal, 320)
                    self.fanfare(t)
                    return True
            self.pos = np.array([CX, CY]) + nrm * (self.R - self.r - 0.3)
        return False

    def draw(self, cr, t):
        cr.set_line_width(6)
        cr.set_source_rgba(1, 1, 1, 0.85)
        cr.arc(CX, CY, self.R + 3, 0, TAU)
        cr.stroke()
        cr.save()
        cr.arc(CX, CY, self.R, 0, TAU)
        cr.clip()
        cr.set_line_width(2.5)
        for k, ((x, y), r, u) in enumerate(self.stamps):
            a = 0.12 + 0.5 * (k + 1) / len(self.stamps)
            cr.set_source_rgba(*pal_color(self.pal, u), a)
            cr.arc(x, y, r, 0, TAU)
            cr.stroke()
        cr.restore()
        u = (self.bounces * 0.013) % 1.0
        glow_circle(cr, *self.pos, self.r, pal_color(self.pal, u), glow=self.r < 200)
        cr.set_line_width(4)
        cr.set_source_rgba(1, 1, 1, 0.9)
        cr.arc(*self.pos, self.r, 0, TAU)
        cr.stroke()

    def hud(self, cr, t):
        pct = 100 if self.done_t is not None else int(100 * (self.r / self.R) ** 2)
        text(cr, f"{pct}%", CX, 405, 120)
        text(cr, f"BOUNCES: {self.bounces}", CX, 475, 34, (0.8, 0.8, 0.85))

    def finale_text(self):
        return "FULL!"


# ======================================================================
class ColorWar(Mechanic):
    """Team balls repaint the grid; the team owning most cells at the buzzer wins."""

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        self.n = p["cells"]
        self.k = p["teams"]
        self.size = 960.0
        self.x0, self.y0 = CX - self.size / 2, CY - self.size / 2 + 30
        self.cs = self.size / self.n
        self.grid = np.zeros((self.n, self.n), np.int8)
        h = self.n // 2
        if self.k == 2:
            self.grid[:, h:] = 1
            homes = [(0.25, 0.5), (0.75, 0.5)]
        else:
            self.grid[:h, h:] = 1
            self.grid[h:, :h] = 2
            self.grid[h:, h:] = 3
            homes = [(0.25, 0.25), (0.75, 0.25), (0.25, 0.75), (0.75, 0.75)]
        offs = rng.uniform(0, 1)
        self.cols = [pal_color(pal, (offs + i / self.k) % 1.0) for i in range(self.k)]
        # keep teams visually distinct even on narrow palettes
        if pal["h1"] - pal["h0"] < 0.5:
            base = rng.uniform(0, 1)
            self.cols = [colorsys.hsv_to_rgb((base + i / self.k) % 1, 0.75, 1.0) for i in range(self.k)]
        self.balls = []
        for i, (hx, hy) in enumerate(homes):
            for _ in range(p["balls_per_team"]):
                a = rng.uniform(0, TAU)
                self.balls.append({
                    "team": i,
                    "pos": np.array([self.x0 + hx * self.size + rng.uniform(-40, 40),
                                     self.y0 + hy * self.size + rng.uniform(-40, 40)]),
                    "vel": np.array([math.cos(a), math.sin(a)]) * p["speed"],
                })
        self.br = self.cs * 0.42
        self.length = p["length"]
        self.flips = 0

    def cell_of(self, x, y):
        i = int((x - self.x0) // self.cs)
        j = int((y - self.y0) // self.cs)
        if 0 <= i < self.n and 0 <= j < self.n:
            return j, i
        return None

    def step(self, dt, t):
        if t >= self.length:
            if self.done_t is None:
                self.done_t = t
                counts = np.bincount(self.grid.ravel(), minlength=self.k)
                self.winner = int(np.argmax(counts))
                self.tie = (counts == counts.max()).sum() > 1
                confetti(self.parts, self.fx, {"h0": 0, "h1": 1, "s": 0.8, "v": 1}, 280)
                self.fanfare(t)
            return True
        for b in self.balls:
            pos, vel = b["pos"], b["vel"]
            pos += vel * dt
            for axis, sx, sy in ((0, 1, 0), (0, -1, 0), (1, 0, 1), (1, 0, -1)):
                px, py = pos[0] + sx * self.br, pos[1] + sy * self.br
                c = self.cell_of(px, py)
                if c is None:
                    continue
                if self.grid[c] != b["team"]:
                    self.grid[c] = b["team"]
                    direction = sx if axis == 0 else sy
                    if vel[axis] * direction > 0:
                        vel[axis] *= -1
                    self.flips += 1
                    self.play(t, None, 0.45 if self.k == 4 else 0.55)
                    if self.render and self.fx.random() < 0.5:
                        cx = self.x0 + (c[1] + 0.5) * self.cs
                        cy = self.y0 + (c[0] + 0.5) * self.cs
                        n = 6
                        ang = self.fx.uniform(0, TAU, n)
                        self.parts.burst(np.tile([cx, cy], (n, 1)),
                                         np.stack([np.cos(ang), np.sin(ang)], 1) * 220,
                                         np.tile(self.cols[b["team"]], (n, 1)), size=3, life=0.45)
            if pos[0] - self.br < self.x0 and vel[0] < 0 or pos[0] + self.br > self.x0 + self.size and vel[0] > 0:
                vel[0] *= -1
            if pos[1] - self.br < self.y0 and vel[1] < 0 or pos[1] + self.br > self.y0 + self.size and vel[1] > 0:
                vel[1] *= -1
            if self.rng.random() < 0.002:
                j = self.rng.uniform(-0.2, 0.2)
                c_, s_ = math.cos(j), math.sin(j)
                b["vel"] = vel = np.array([c_ * vel[0] - s_ * vel[1], s_ * vel[0] + c_ * vel[1]])
            # avoid near-axis-aligned paths that ping-pong forever
            ang = math.atan2(vel[1], vel[0]) % (math.pi / 2)
            if ang < 0.2 or ang > math.pi / 2 - 0.2:
                sp = math.hypot(*vel)
                a = math.atan2(vel[1], vel[0]) + (0.25 if ang < 0.2 else -0.25)
                b["vel"] = np.array([math.cos(a), math.sin(a)]) * sp
        return False

    def draw(self, cr, t):
        cs = self.cs
        for team in range(self.k):
            dark = tuple(0.18 + 0.62 * c for c in self.cols[team])
            cr.set_source_rgb(*dark)
            js, is_ = np.nonzero(self.grid == team)
            for j, i in zip(js, is_):
                cr.rectangle(self.x0 + i * cs, self.y0 + j * cs, cs + 0.6, cs + 0.6)
            cr.fill()
        for b in self.balls:
            glow_circle(cr, *b["pos"], self.br, tuple(min(1, 0.35 + c * 0.75) for c in self.cols[b["team"]]))
            cr.set_line_width(3)
            cr.set_source_rgba(1, 1, 1, 0.9)
            cr.arc(*b["pos"], self.br, 0, TAU)
            cr.stroke()

    def hud(self, cr, t):
        counts = np.bincount(self.grid.ravel(), minlength=self.k)
        tot = counts.sum()
        bar_y, bar_h, x = 440, 46, CX - 470
        for i in range(self.k):
            w = 940 * counts[i] / tot
            cr.set_source_rgb(*self.cols[i])
            cr.rectangle(x, bar_y - bar_h / 2, w, bar_h)
            cr.fill()
            if w > 90:
                text(cr, f"{round(100 * counts[i] / tot)}%", x + w / 2, bar_y, 30, (1, 1, 1))
            x += w
        left = max(0, self.length - t)
        text(cr, f"0:{int(left):02d}", CX, CY + 540, 56)

    def finale_text(self):
        return "DRAW!" if self.tie else f"{hue_name(self.cols[self.winner])} WINS!"


# ======================================================================
class PendulumWave(Mechanic):
    """Balls with tuned frequencies drift through patterns and realign at the end."""
    finale_len = 2.2

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        self.N = p["count"]
        self.D = p["length"]
        self.layout = p["layout"]
        self.f = (p["base_cycles"] + np.arange(self.N)) / self.D
        if self.layout == "orbits":
            self.f = self.f[::-1]
        self.prev = np.zeros(self.N, int)
        self.flash = np.zeros(self.N)
        self.A = 420.0
        self.trails = [[] for _ in range(self.N)]

    def positions(self, t):
        ph = TAU * self.f * t
        if self.layout == "rows":
            ys = np.linspace(640, 1440, self.N)
            xs = CX + self.A * np.cos(ph)
        else:
            rs = np.linspace(70, 470, self.N)
            xs = CX + rs * np.sin(ph)
            ys = CY - rs * np.cos(ph)
        return xs, ys

    def step(self, dt, t):
        if t >= self.D:
            if self.done_t is None:
                self.done_t = t
                self.flash[:] = 1
                self.fanfare(t)
            return True
        # count half-turns (rows: wall touches; orbits: passes through the top line)
        div = 2.0 if self.layout == "rows" else 1.0
        cyc = np.floor(self.f * t * div + 1e-9).astype(int)
        hit = np.nonzero(cyc > self.prev)[0]
        self.prev = cyc
        for i in hit:
            self.flash[i] = 1.0
            self.play(t, int(i) % (len(self.music["scale"]) * 3), 0.42)
        self.flash = np.maximum(0, self.flash - dt * 4)
        return False

    def draw(self, cr, t):
        xs, ys = self.positions(t)
        if self.layout == "rows":
            for y in ys:
                cr.set_source_rgba(1, 1, 1, 0.08)
                cr.set_line_width(2)
                cr.move_to(CX - self.A, y)
                cr.line_to(CX + self.A, y)
                cr.stroke()
            for side in (-1, 1):
                cr.set_source_rgba(1, 1, 1, 0.5)
                cr.set_line_width(5)
                cr.move_to(CX + side * (self.A + 24), ys[0] - 30)
                cr.line_to(CX + side * (self.A + 24), ys[-1] + 30)
                cr.stroke()
        else:
            cr.set_source_rgba(1, 1, 1, 0.55)
            cr.set_line_width(4)
            cr.move_to(CX, CY - 40)
            cr.line_to(CX, CY - 500)
            cr.stroke()
            for r in np.linspace(70, 470, self.N):
                cr.set_source_rgba(1, 1, 1, 0.07)
                cr.set_line_width(2)
                cr.arc(CX, CY, r, 0, TAU)
                cr.stroke()
        # connecting spine shows the pattern (wave, DNA, chaos, line)
        cr.set_source_rgba(1, 1, 1, 0.22)
        cr.set_line_width(2.5)
        cr.move_to(xs[0], ys[0])
        for x, y in zip(xs[1:], ys[1:]):
            cr.line_to(x, y)
        cr.stroke()
        for i in range(self.N):
            tr = self.trails[i]
            tr.append((xs[i], ys[i]))
            del tr[:-10]
            rgb = pal_color(self.pal, i / max(1, self.N - 1))
            for k, (x, y) in enumerate(tr[:-1]):
                a = (k + 1) / len(tr)
                cr.set_source_rgba(*rgb, 0.2 * a)
                cr.arc(x, y, 14 * a, 0, TAU)
                cr.fill()
            r = 17 + 9 * self.flash[i]
            glow_circle(cr, xs[i], ys[i], r, rgb)

    def hud(self, cr, t):
        left = max(0.0, self.D - t)
        text(cr, f"0:{int(math.ceil(left)):02d}", CX, 405, 110)
        text(cr, "UNTIL THEY LINE UP", CX, 475, 32, (0.8, 0.8, 0.85))

    def finale_text(self):
        return "LINED UP!"


MECHANICS = {
    "ring_escape": RingEscape,
    "split_overflow": SplitOverflow,
    "grow_ball": GrowBall,
    "color_war": ColorWar,
    "pendulum_wave": PendulumWave,
}
