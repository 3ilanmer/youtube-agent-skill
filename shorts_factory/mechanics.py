"""The simulations. Each one is deterministic for a given seed and params,
so a headless pre-run can tune it to a target length before the real render."""
from __future__ import annotations

import colorsys
import math

import numpy as np

import cairo

from engine import (CX, CY, FPS, FONT, H, W, Particles, confetti, glow_circle, midi_freq, pal_color,
                    scale_freq, text, wrap_text)
from physics import Sanity, collide_discs, gap_half_angle, overlap_stats, ring_contact, ring_overlap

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
        self.mel_i = 0
        self.last_mel = -1.0
        self.outcome = None
        self.finale_y = CY
        self.finale_rgb = (1, 1, 1)
        self.hide_hook_in_finale = False
        self.sanity = Sanity()  # worst physics glitches seen; qc rejects a render that crosses its limits

    def check(self, t):
        """Called once per rendered frame: record glitch metrics into self.sanity."""

    # sound -------------------------------------------------------------
    def play(self, t, idx=None, gain=0.6, kind="hit", octave_span=2):
        if not self.render:
            return
        m = self.music
        if kind == "hit" and idx is None and m.get("melody"):
            # one note of the song per bounce; bounces closer than 85 ms stay silent
            if t - self.last_mel < 0.085:
                return
            self.last_mel = t
            mel = m["melody"]
            self.events.append((t, midi_freq(mel[self.mel_i % len(mel)] + m.get("transpose", 0)), gain, kind))
            self.mel_i += 1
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
        msg = self.finale_text()
        cr.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(132)
        w = cr.text_extents(msg).x_advance
        size = 132 * min(1.0, 960 / max(w, 1))
        text(cr, msg, CX, self.finale_y, size * scale, self.finale_rgb, a)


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
TEAM_RGB = {"RED": (1.0, 0.24, 0.30), "BLUE": (0.25, 0.55, 1.0), "GREEN": (0.30, 0.95, 0.45),
            "YELLOW": (1.0, 0.86, 0.20), "PURPLE": (0.72, 0.42, 1.0), "ORANGE": (1.0, 0.56, 0.12),
            "PINK": (1.0, 0.45, 0.78), "CYAN": (0.30, 0.95, 1.0)}
TEAM_QUADS = [("RED", "BLUE", "GREEN", "YELLOW"), ("PINK", "CYAN", "ORANGE", "PURPLE"),
              ("RED", "CYAN", "YELLOW", "PURPLE"), ("ORANGE", "BLUE", "GREEN", "PINK")]


class ColorWar(Mechanic):
    """Team balls repaint the grid; the team owning most cells at the buzzer wins.

    A ball whose square gets painted over by another team switches to that team. Without it the
    war balances itself: a team that loses ground has its balls hemmed in, they hit the border
    more often and win the squares back, so every war ended near 25% each (27% vs 26% on
    2026-12-18 and on 2026-12-20). Losing squares now also costs balls, so a lead can grow. On
    top of that the war is played out headless first, and only one with a clear winner is shown.
    """

    DECISIVE = 0.08   # the winner ends at least 8 points of the board ahead of the runner-up
    PICK_TRIES = 40   # wars to play out headless before settling for the clearest one
    FLASH_S = 0.5     # a captured ball flashes a white ring for this long

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        self.n = p["cells"]
        self.k = p["teams"]
        self.size = 960.0
        self.x0, self.y0 = CX - self.size / 2, CY - self.size / 2 + 30
        self.cs = self.size / self.n
        self.br = self.cs * 0.42
        self.length = p["length"]
        # fixed, well-separated named colours: winter skins (all blues, all golds) made the teams
        # look alike and the winner's name ("BLUE WINS!") meaningless
        quad = TEAM_QUADS[int(rng.integers(len(TEAM_QUADS)))]
        self.cols = [TEAM_RGB[name] for name in quad[:self.k]]
        if p.get("picked") is None:
            p["picked"] = self.pick(rng)
        self.setup(p["picked"])
        self.flips = 0
        self.captures = 0

    def setup(self, seed):
        """The starting board. The war's own random stream comes from seed, so a headless
        play-out and the real render with the same seed are the same war."""
        self.wr = np.random.default_rng(seed)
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
        spread = 0.25 * self.size / 2  # a team's balls start apart, not as one blob
        self.balls = []
        for i, (hx, hy) in enumerate(homes):
            for _ in range(self.p["balls_per_team"]):
                a = self.wr.uniform(0, TAU)
                self.balls.append({
                    "team": i, "flash": 0.0,
                    "pos": np.array([self.x0 + hx * self.size + self.wr.uniform(-spread, spread),
                                     self.y0 + hy * self.size + self.wr.uniform(-spread, spread)]),
                    "vel": np.array([math.cos(a), math.sin(a)]) * self.p["speed"],
                })

    def shares(self):
        counts = np.bincount(self.grid.ravel(), minlength=self.k)
        return counts / counts.sum()

    def lead(self):
        """How far the leading team is ahead of the runner-up, as a share of the board."""
        s = np.sort(self.shares())
        return float(s[-1] - s[-2])

    def pick(self, rng):
        """Play wars out headless (same substeps as the render) and keep the first one that
        ends with a clear winner, or the clearest of them all."""
        dt = 1.0 / (FPS * self.substeps)
        steps = int(round(self.length / dt))
        best_lead, best = -1.0, None
        for seed in rng.integers(1 << 30, size=self.PICK_TRIES):
            self.setup(int(seed))
            for _ in range(steps):
                self.advance(dt)
            if self.lead() > best_lead:
                best_lead, best = self.lead(), int(seed)
            if best_lead >= self.DECISIVE:
                break
        return best

    def cell_of(self, x, y):
        i = int((x - self.x0) // self.cs)
        j = int((y - self.y0) // self.cs)
        if 0 <= i < self.n and 0 <= j < self.n:
            return j, i
        return None

    def advance(self, dt):
        """Move every ball one substep (physics only: no sound, no particles). Returns the
        squares painted, as (cell, team, balls captured with it)."""
        painted = []
        for b in self.balls:
            pos, vel = b["pos"], b["vel"]
            pos += vel * dt
            for axis, sx, sy in ((0, 1, 0), (0, -1, 0), (1, 0, 1), (1, 0, -1)):
                c = self.cell_of(pos[0] + sx * self.br, pos[1] + sy * self.br)
                if c is None or self.grid[c] == b["team"]:
                    continue
                self.grid[c] = b["team"]
                # a ball standing on the square that was just painted over joins the painter
                caught = [o for o in self.balls if o["team"] != b["team"] and self.cell_of(*o["pos"]) == c]
                for o in caught:
                    o["team"] = b["team"]
                direction = sx if axis == 0 else sy
                if vel[axis] * direction > 0:
                    vel[axis] *= -1
                painted.append((c, b["team"], caught))
            if pos[0] - self.br < self.x0 and vel[0] < 0 or pos[0] + self.br > self.x0 + self.size and vel[0] > 0:
                vel[0] *= -1
            if pos[1] - self.br < self.y0 and vel[1] < 0 or pos[1] + self.br > self.y0 + self.size and vel[1] > 0:
                vel[1] *= -1
            if self.wr.random() < 0.002:
                j = self.wr.uniform(-0.2, 0.2)
                c_, s_ = math.cos(j), math.sin(j)
                b["vel"] = vel = np.array([c_ * vel[0] - s_ * vel[1], s_ * vel[0] + c_ * vel[1]])
            # avoid near-axis-aligned paths that ping-pong forever
            ang = math.atan2(vel[1], vel[0]) % (math.pi / 2)
            if ang < 0.2 or ang > math.pi / 2 - 0.2:
                sp = math.hypot(*vel)
                a = math.atan2(vel[1], vel[0]) + (0.25 if ang < 0.2 else -0.25)
                b["vel"] = np.array([math.cos(a), math.sin(a)]) * sp
        return painted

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
            b["flash"] = max(0.0, b["flash"] - dt)
        for c, team, caught in self.advance(dt):
            self.flips += 1
            self.play(t, None, 0.45 if self.k == 4 else 0.55)
            if caught:
                self.captures += len(caught)
                self.play(t, None, 0.8, "pop")
                for o in caught:
                    o["flash"] = self.FLASH_S
            if self.render and (caught or self.fx.random() < 0.5):
                cx = self.x0 + (c[1] + 0.5) * self.cs
                cy = self.y0 + (c[0] + 0.5) * self.cs
                n = 18 if caught else 6
                ang = self.fx.uniform(0, TAU, n)
                self.parts.burst(np.tile([cx, cy], (n, 1)),
                                 np.stack([np.cos(ang), np.sin(ang)], 1) * (320 if caught else 220),
                                 np.tile((1.0, 1.0, 1.0) if caught else self.cols[team], (n, 1)),
                                 size=3, life=0.45)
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
            if b["flash"] > 0:  # just captured: a white ring spreads out (team colours vanish on their own squares)
                f = b["flash"] / self.FLASH_S
                cr.set_line_width(5)
                cr.set_source_rgba(1, 1, 1, f)
                cr.arc(*b["pos"], self.br * (1.2 + 1.6 * (1 - f)), 0, TAU)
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



# ======================================================================
class SplitShape(Mechanic):
    """Balls multiply inside an emoji outline; at the target the picture is revealed as a mosaic."""
    substeps = 4  # small fast balls in a crowd: finer steps so contacts never get skipped

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        from shapes import SHAPES, polygon_area
        p = params
        self.shape = SHAPES[p["shape"]]
        self.S = 430.0
        local = self.shape["pts"]
        self.local = local
        self.A = local * self.S + np.array([CX, CY])
        self.B = np.roll(self.A, -1, 0)
        self.AB = self.B - self.A
        self.AB2 = np.maximum(np.sum(self.AB ** 2, 1), 1e-9)
        area = polygon_area(self.A)
        self.area = area
        self.relax_r = None
        self.target = p["target"]
        # balls really collide now, so at the target they may cover only ~55% of the outline
        # (they used to cover 170% by overlapping); the reveal then grows them into a full mosaic
        self.br = float(np.clip(math.sqrt(0.55 * area / (math.pi * self.target)), 4.0, 16.0))
        self.g = p["gravity"]
        self.P = np.array([[CX, CY - 40.0]])
        a = rng.uniform(0, TAU)
        self.V = np.array([[math.cos(a) * 750, math.sin(a) * 750]])
        self.C = np.array([0.0])
        self.age = np.array([1.0])  # a newborn ball waits a beat before it can split (no chain reactions)
        self.frozen = False
        self.finale_y = 250
        self.hide_hook_in_finale = True
        self.mosaic = None

    def _collide(self, r=None):
        """Keep the balls inside the outline; returns the balls that bounced off it."""
        from shapes import inside
        r = self.br if r is None else r
        P = self.P
        AP = P[:, None, :] - self.A[None, :, :]
        tt = np.clip(np.sum(AP * self.AB[None], 2) / self.AB2[None], 0, 1)
        Cp = self.A[None] + tt[..., None] * self.AB[None]
        D = P[:, None, :] - Cp
        dist = np.hypot(D[..., 0], D[..., 1])
        j = np.argmin(dist, 1)
        ar = np.arange(len(P))
        dmin = dist[ar, j]
        Cj = Cp[ar, j]
        ins = inside(P, self.A, self.B)
        hit = (~ins) | (dmin < r)
        if not hit.any():
            return np.zeros(0, int)
        idx = np.nonzero(hit)[0]
        dv = P[idx] - Cj[idx]
        dd = np.maximum(dmin[idx], 1e-6)[:, None]
        n_in = np.where(ins[idx, None], dv / dd, -dv / dd)
        self.P[idx] = Cj[idx] + n_in * (r + 0.3)
        vn = np.sum(self.V[idx] * n_in, 1)
        out = vn < 0
        self.V[idx[out]] -= 2 * vn[out, None] * n_in[out]
        return idx[out]

    def _settle(self, t):
        """After the payoff the balls spread into an even mosaic (no holes, no stacked balls)."""
        if t - self.done_t > 0.8:
            return
        Vz = np.zeros_like(self.P)
        for _ in range(4):
            collide_discs(self.P, Vz, self.relax_r * 1.04, e=0.0, iters=1, relax=0.7)
            self._collide(self.relax_r * 0.85)

    def step(self, dt, t):
        if self.frozen:
            self._settle(t)
            return True
        self.V[:, 1] += self.g * dt
        self.P += self.V * dt
        self.age += dt
        collide_discs(self.P, self.V, self.br, e=1.0, iters=2)   # balls bounce off each other
        bounced = self._collide()
        if len(bounced):  # wall hits keep the swarm lively (crowds would otherwise pile up and jitter)
            sp_b = np.maximum(np.hypot(self.V[bounced, 0], self.V[bounced, 1]), 1e-6)
            self.V[bounced] *= (np.maximum(sp_b, 650.0) / sp_b)[:, None]
        bounced = bounced[self.age[bounced] > 0.35]
        if len(bounced):
            roll = self.rng.random(len(bounced)) < min(1.0, self.p["split_p"] / math.sqrt(len(self.P)))
            kids = bounced[roll][:max(0, self.target - len(self.P))]
            if len(kids):
                ang = self.rng.uniform(-0.5, 0.5, len(kids))
                vx, vy = self.V[kids, 0], self.V[kids, 1]
                nv = np.stack([vx * np.cos(ang) - vy * np.sin(ang), vx * np.sin(ang) + vy * np.cos(ang)], 1)
                # the child appears beside its parent (not on top of it); contacts push them apart
                sp_ = np.maximum(np.hypot(nv[:, 0], nv[:, 1]), 1e-6)[:, None]
                side = np.stack([-nv[:, 1], nv[:, 0]], 1) / sp_ * self.br
                n0 = len(self.P)
                self.P = np.vstack([self.P, self.P[kids] + side])
                self.V = np.vstack([self.V, nv])
                self.C = np.concatenate([self.C, ((n0 + np.arange(len(kids))) * 0.618034) % 1.0])
                self.age[kids] = 0.0
                self.age = np.concatenate([self.age, np.zeros(len(kids))])
                self._collide()
                for _ in range(min(len(kids), 2)):
                    self.play(t, None, 0.5)
        sp = np.hypot(self.V[:, 0], self.V[:, 1])
        fast = sp > 1500
        if fast.any():
            self.V[fast] *= (1500 / sp[fast])[:, None]
        if len(self.P) >= self.target:
            self.frozen = True
            self.done_t = t
            self.V[:] = 0
            # even hex spacing that fills the outline with exactly this many balls
            self.relax_r = 0.5 * math.sqrt(2 * self.area / (math.sqrt(3) * len(self.P)))
            self.fanfare(t)
            if self.render:
                n = 120
                pick = self.fx.integers(0, len(self.P), n)
                ang = self.fx.uniform(0, TAU, n)
                self.parts.burst(self.P[pick], np.stack([np.cos(ang), np.sin(ang)], 1) * 260,
                                 np.tile((1, 1, 0.9), (n, 1)), size=4, life=1.2)
            return True
        return False

    def check(self, t):
        from shapes import inside
        self.sanity.worst("outside_wall", float((~inside(self.P, self.A, self.B)).sum()))
        grown = self.age > 0.2  # a newborn ball starts half on its parent; contacts part them
        if not self.frozen and grown.sum() >= 20:
            self.sanity.sustained("overlap_share", overlap_stats(self.P[grown], self.br)[0])

    def draw(self, cr, t):
        cr.set_line_join(1)
        cr.set_line_width(7)
        cr.set_source_rgba(1, 1, 1, 0.92)
        cr.move_to(*self.A[0])
        for x, y in self.A[1:]:
            cr.line_to(x, y)
        cr.close_path()
        cr.stroke()
        mix = 0.0
        if self.done_t is not None:
            mix = min(1.0, (t - self.done_t) / 0.6)
            if t - self.done_t <= 0.85 or self.mosaic is None:  # colours follow the settling balls
                loc = (self.P - np.array([CX, CY])) / self.S
                self.mosaic = np.array([self.shape["color"](x, y) for x, y in loc])
        glow = len(self.P) < 100
        # the mosaic tiles grow just past the even spacing so the picture has no black holes
        r = self.br if self.relax_r is None else self.br * (1 - mix) + self.relax_r * 1.12 * mix
        for i, ((x, y), u) in enumerate(zip(self.P, self.C)):
            c = pal_color(self.pal, u % 1.0)
            if mix > 0:
                m = self.mosaic[i]
                c = tuple(c[k] * (1 - mix) + m[k] * mix for k in range(3))
            glow_circle(cr, x, y, r, c, glow=glow)

    def hud(self, cr, t):
        text(cr, f"{len(self.P)}", CX, 405, 120)
        text(cr, f"/ {self.target}", CX, 475, 36, (0.8, 0.8, 0.85))

    def finale_text(self):
        return self.shape["payoff"]


# ======================================================================
class RingTunnel(Mechanic):
    """Hundreds to thousands of rings. The camera zooms out as each ring breaks,
    so the ball always fights the innermost ring; aligned gaps chain into streaks."""

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        self.N = p["rings"]
        self.q = p["q"]
        self.Rs = 200.0
        self.lw = max(3.0, self.Rs * (self.q - 1) * 0.6)
        self.gap = math.radians(p["gap_deg"])
        self.br = p["ball_r"]
        self.g = p["gravity"]
        self.cur = 0
        self.z = 1.0
        self.pos = np.array([0.0, -30.0])
        a = rng.uniform(0, TAU)
        self.vel = np.array([math.cos(a), math.sin(a)]) * 800
        self.streak = 0
        self.best = 0
        self.last_pass = -9.0
        self.combo_t = -9.0
        self.trail = []

    def ring_angle(self, j, t):
        p = self.p
        sign = -1.0 if (p["alternate"] and j % 2) else 1.0
        return j * p["twist"] + sign * p["w0"] * t

    def after(self, dt):
        self.pos += self.vel * dt

    def step(self, dt, t):
        if self.cur >= self.N:
            return True
        self.z = 1 + (self.z - 1) * math.exp(-dt * 7)
        self.vel[1] += self.g * dt
        self.pos += self.vel * dt
        d = math.hypot(*self.pos)
        R = self.Rs - self.lw / 2
        if d + self.br >= R:
            nrm = self.pos / max(d, 1e-6)
            a = (math.atan2(nrm[1], nrm[0]) - self.ring_angle(self.cur, t)) % TAU
            if a < self.gap:
                self.streak = self.streak + 1 if t - self.last_pass < 0.3 else 1
                self.best = max(self.best, self.streak)
                self.last_pass = t
                if self.streak >= 3:
                    self.combo_t = t
                self._shatter(self.cur)
                self.play(t, min(self.streak, 3 * len(self.music["scale"]) - 1), 0.5, "pop")
                self.cur += 1
                self.pos = self.pos / self.q
                self.z *= self.q
                if self.cur >= self.N:
                    self.done_t = t
                    confetti(self.parts, self.fx, self.pal, 320, CX + self.pos[0], CY + self.pos[1])
                    self.fanfare(t)
                    return True
            else:
                vn = self.vel @ nrm
                if vn > 0:
                    self.vel -= 2 * vn * nrm
                    j = self.rng.uniform(-0.07, 0.07)
                    c, s_ = math.cos(j), math.sin(j)
                    self.vel = np.array([c * self.vel[0] - s_ * self.vel[1], s_ * self.vel[0] + c * self.vel[1]])
                    sp = math.hypot(*self.vel)
                    self.vel *= min(max(sp, self.p["vmin"]), 1900) / max(sp, 1e-6)
                    self.streak = 0
                    self.play(t, None, 0.6)
                self.pos = nrm * (R - self.br - 0.3)
        return False

    def _shatter(self, j):
        if not self.render:
            return
        r = self.Rs * self.z
        n = 36
        ang = self.fx.uniform(0, TAU, n)
        pts = np.stack([CX + np.cos(ang) * r, CY + np.sin(ang) * r], 1)
        sp = self.fx.uniform(150, 600, n)
        vel = np.stack([np.cos(ang) * sp, np.sin(ang) * sp], 1)
        col = np.tile(pal_color(self.pal, (j / 40.0) % 1.0), (n, 1))
        self.parts.burst(pts, vel, col, size=3.5, life=0.7)

    def draw(self, cr, t):
        cr.set_line_cap(1)
        for k in range(0, 60):
            j = self.cur + k
            if j >= self.N:
                break
            r = self.Rs * (self.q ** k) * self.z
            if r > 515:
                break
            fade = min(1.0, (515 - r) / 60)
            rgb = pal_color(self.pal, (j / 40.0) % 1.0)
            lw = self.lw * (self.q ** k) * self.z
            a0 = self.ring_angle(j, t) + self.gap
            cr.set_line_width(lw)
            cr.set_source_rgba(*rgb, fade)
            cr.arc(CX, CY, r, a0, a0 + TAU - self.gap)
            cr.stroke()
        bx, by = CX + self.pos[0] * self.z, CY + self.pos[1] * self.z
        self.trail.append((bx, by))
        self.trail = self.trail[-14:]
        for k, (x, y) in enumerate(self.trail):
            a = (k + 1) / len(self.trail)
            cr.set_source_rgba(1, 1, 1, 0.22 * a)
            cr.arc(x, y, self.br * self.z * (0.4 + 0.6 * a), 0, TAU)
            cr.fill()
        glow_circle(cr, bx, by, self.br * self.z, (1, 1, 1))
        if self.streak >= 3 and t - self.combo_t < 0.6:
            text(cr, f"x{self.streak}", bx, by - 60, 54, (1, 0.9, 0.3))

    def hud(self, cr, t):
        text(cr, f"{self.N - self.cur}", CX, 405, 120)
        text(cr, "RINGS LEFT", CX, 475, 34, (0.8, 0.8, 0.85))

    def finale_text(self):
        return "ESCAPED!"


# ======================================================================
class GiantBall(Mechanic):
    """A giant ball grows on every bounce. Will it slip through the gap before it gets too big?"""
    CAP = 11.0   # radius of the glowing gap edges, which are solid posts

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        self.R = 430.0
        self.Rm = self.R + 6          # centre line of the drawn wall (12 px wide)
        self.alpha = math.radians(p["gap_deg"] / 2)
        # radius at which it can never fit between the two gap posts
        self.limit = self.Rm * math.sin(self.alpha) - self.CAP
        self.r = p["fit0"] * self.limit
        self.dr = p["dr"]
        self.g = p["gravity"]
        self.phi0 = rng.uniform(0, TAU)
        self.w = p["spin"]
        self.pos = np.array([CX + rng.uniform(-40, 40), CY - 60.0])
        a = rng.uniform(0, TAU)
        self.vel = np.array([math.cos(a), math.sin(a)]) * 800
        self.passing = False
        self.color_u = rng.uniform(0, 1)

    def gap_angle(self, t):
        return self.phi0 + self.w * t

    def _contact(self, t):
        x, y, vx, vy, kind = ring_contact(self.pos[0], self.pos[1], self.vel[0], self.vel[1], self.r,
                                          CX, CY, self.Rm, 12.0, self.gap_angle(t), self.alpha,
                                          omega=self.w, cap_r=self.CAP)
        bounced = kind is not None and (vx != self.vel[0] or vy != self.vel[1])
        self.pos = np.array([x, y])
        self.vel = np.array([vx, vy])
        return kind, bounced

    def step(self, dt, t):
        self.vel[1] += self.g * dt
        self.pos += self.vel * dt
        if self.done_t is not None:
            if self.outcome == "stuck":  # keep it rattling inside, against the real wall
                self._contact(t)
            return True
        kind, bounced = self._contact(t)
        d = math.hypot(self.pos[0] - CX, self.pos[1] - CY)
        if d > self.Rm and not self.passing:  # centre is through the gap: it is squeezing out
            self.passing = True
            self.play(t, 2 * len(self.music["scale"]), 0.7, "pop")
        if d - self.r > self.Rm + 10:
            self.done_t, self.outcome = t, "escaped"
            confetti(self.parts, self.fx, self.pal, 300, *self.pos)
            self.fanfare(t)
            return True
        if bounced and not self.passing:
            j = self.rng.uniform(-0.08, 0.08)
            c, s_ = math.cos(j), math.sin(j)
            self.vel = np.array([c * self.vel[0] - s_ * self.vel[1], s_ * self.vel[0] + c * self.vel[1]])
            sp = math.hypot(*self.vel)
            self.vel *= min(max(sp, self.p["vmin"]), 2000) / max(sp, 1e-6)
            self.r += self.dr
            self._contact(t)  # the bigger ball is pushed back off the wall right away
            self.play(t, None, 0.65)
            if self.r > self.limit:
                self.done_t, self.outcome = t, "stuck"
                self.finale_rgb = (1.0, 0.35, 0.35)
                if self.render:
                    self.events.append((t, 70.0, 0.9, "boom"))
                return True
        return False

    def check(self, t):
        if self.outcome == "escaped" or self.passing:
            return
        self.sanity.worst("wall_clip_px", ring_overlap(self.pos[0], self.pos[1], self.r, CX, CY, self.Rm, 12.0,
                                                       self.gap_angle(t), self.alpha, cap_r=self.CAP))

    def draw(self, cr, t):
        ga = self.gap_angle(t)
        cr.set_line_width(12)
        cr.set_line_cap(1)
        cr.set_source_rgba(1, 1, 1, 0.92)
        cr.arc(CX, CY, self.R + 6, ga + self.alpha, ga - self.alpha + TAU)
        cr.stroke()
        for s_ in (-1, 1):
            ex = CX + math.cos(ga + s_ * self.alpha) * (self.R + 6)
            ey = CY + math.sin(ga + s_ * self.alpha) * (self.R + 6)
            glow_circle(cr, ex, ey, 11, (1.0, 0.85, 0.3))
        rgb = pal_color(self.pal, self.color_u)
        x, y = self.pos
        grad = cairo.RadialGradient(x - self.r * 0.35, y - self.r * 0.35, self.r * 0.1, x, y, self.r)
        grad.add_color_stop_rgb(0, *(min(1, c * 0.5 + 0.55) for c in rgb))
        grad.add_color_stop_rgb(1, *(c * 0.75 for c in rgb))
        cr.set_source_rgba(*rgb, 0.12)
        cr.arc(x, y, self.r * 1.12, 0, TAU)
        cr.fill()
        cr.set_source(grad)
        cr.arc(x, y, self.r, 0, TAU)
        cr.fill()
        cr.set_line_width(4)
        cr.set_source_rgba(1, 1, 1, 0.9)
        cr.arc(x, y, self.r, 0, TAU)
        cr.stroke()

    def hud(self, cr, t):
        pct = 100 * self.r / self.limit
        if pct > 100:
            text(cr, "TOO BIG", CX, 405, 100, (1.0, 0.4, 0.4))
        else:
            col = (1, 1, 1) if pct < 85 else (1.0, 0.75, 0.3)
            text(cr, f"{int(pct)}%", CX, 405, 120, col)
        text(cr, "BALL SIZE vs GAP", CX, 475, 34, (0.8, 0.8, 0.85))

    def finale_text(self):
        return "ESCAPED!" if self.outcome == "escaped" else "STUCK!"


# ======================================================================
class SawCut(Mechanic):
    """A spinning saw slices a giant ball; a cut halves a piece, or quarters it while it is still big."""
    substeps = 3

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        self.R = 450.0
        self.Rsaw = p["saw_r"]
        self.w = p["saw_spin"]
        self.target = p["target"]
        self.g = p["gravity"]
        r0 = 140.0
        self.P = np.array([[CX + rng.uniform(-30, 30), CY - self.Rsaw - r0 - 12]])
        self.V = np.array([[rng.uniform(-60, 60), 420.0]])
        self.Rr = np.array([r0])
        self.C = np.array([rng.uniform(0, 1)])
        self.age = np.array([1.0])
        self.rmin = 3.0
        # pieces still more than ~2x the final size shatter into four instead of two: with real
        # piece-to-piece contacts the blade is touched less often than when pieces overlapped
        self.r_big = 1.0 * r0 / math.sqrt(max(1, self.target))
        self.finale_y = 250          # payoff text where the hook was, not on top of the saw
        self.hide_hook_in_finale = True

    def _saw_and_wall(self, c, spin=True):
        """Pieces bounce off the saw hub (which flings them along its spin) and the arena wall."""
        q = self.P - c
        d = np.maximum(np.hypot(q[:, 0], q[:, 1]), 1e-6)
        nrm = q / d[:, None]
        saw = d < self.Rsaw + self.Rr
        self._inward = np.zeros(len(self.P), bool)
        if saw.any():
            idx = np.nonzero(saw)[0]
            n_ = nrm[idx]
            tang = np.stack([-n_[:, 1], n_[:, 0]], 1)
            vn = np.sum(self.V[idx] * n_, 1)
            inward = vn < 0
            self.V[idx[inward]] -= 2 * vn[inward, None] * n_[inward]
            if spin:
                self.V[idx] += tang * (self.w * self.Rsaw * 0.15)
            self.P[idx] = c + n_ * (self.Rsaw + self.Rr[idx, None] + 0.3)
            self._inward[idx] = inward
        q = self.P - c
        d = np.maximum(np.hypot(q[:, 0], q[:, 1]), 1e-6)
        nrm = q / d[:, None]
        wall = d + self.Rr > self.R
        if wall.any():
            vn = np.sum(self.V[wall] * nrm[wall], 1)
            out = vn > 0
            V = self.V[wall]
            V[out] -= 2 * vn[out, None] * nrm[wall][out]
            # wall hits keep pieces lively: crowded pieces would otherwise pile up at the bottom and jitter
            # (fast enough off the floor to reach the blade: piece contacts share energy out evenly)
            vmin = min(1700.0, 1.15 * math.sqrt(2 * self.g * (self.R - self.Rsaw)))
            sp_w = np.maximum(np.hypot(V[out, 0], V[out, 1]), 1e-6)
            V[out] *= (np.maximum(sp_w, vmin) / sp_w)[:, None]
            self.V[wall] = V
            self.P[wall] = c + nrm[wall] * (self.R - self.Rr[wall, None] - 0.3)
        return q, d, nrm, saw

    def check(self, t):
        if self.done_t is not None:
            return  # after the payoff the wall is gone and the burst flies out on purpose
        q = self.P - np.array([CX, CY])
        d = np.hypot(q[:, 0], q[:, 1])
        self.sanity.worst("outside_wall", float((d - self.Rr > self.R + 2).sum()))
        grown = self.age > 0.2  # the two halves of a fresh cut start overlapping and fly apart
        if grown.sum() >= 20:
            self.sanity.sustained("overlap_share", overlap_stats(self.P[grown], self.Rr[grown])[0])

    def step(self, dt, t):
        c = np.array([CX, CY])
        self.V[:, 1] += self.g * dt
        self.P += self.V * dt
        self.age += dt
        collide_discs(self.P, self.V, self.Rr, e=1.0, iters=2)   # pieces bounce off each other
        if self.done_t is not None:
            return True  # the arena wall shattered at the payoff: the pieces burst out freely
        q, d, nrm, saw = self._saw_and_wall(c)
        if saw.any():
            idx = np.nonzero(saw)[0]
            inward = self._inward[idx]
            ok = (self.age[idx] > 0.15) & (self.Rr[idx] / math.sqrt(2) > self.rmin)
            cand = idx[ok]  # any touch of the blade can cut (crowds rarely fly straight in)
            if len(cand):
                roll = self.rng.random(len(cand)) < min(1.0, self.p["cut_p"] / math.sqrt(len(self.P)))
                cut = cand[roll][:max(0, self.target - len(self.P))]
                if len(cut):
                    big = self.Rr[cut] > self.r_big
                    spare = (self.target - len(self.P) - len(cut)) // 2   # 4-way cuts never overshoot
                    big[np.nonzero(big)[0][max(0, spare):]] = False
                    nr = self.Rr[cut] / np.where(big, 2.0, math.sqrt(2))
                    nn = nrm[cut]
                    tg = np.stack([-nn[:, 1], nn[:, 0]], 1)
                    base_p, base_v = self.P[cut].copy(), self.V[cut].copy()
                    kick = 240.0
                    off = tg * nr[:, None] * np.where(big, 1.0, 0.7)[:, None]
                    self.P[cut] = base_p + off
                    self.V[cut] = base_v + tg * kick
                    self.Rr[cut] = nr
                    self.age[cut] = 0
                    newP, newV, newR, src = [base_p - off], [base_v - tg * kick], [nr], [cut]
                    if big.any():  # the other two quarters fly off along the normal
                        b = big
                        for sgn in (1.0, -1.0):
                            newP.append(base_p[b] + sgn * nn[b] * nr[b, None])
                            newV.append(base_v[b] + sgn * nn[b] * kick * 0.6)
                            newR.append(nr[b])
                            src.append(cut[b])
                    src = np.concatenate(src)
                    self.P = np.vstack([self.P] + newP)
                    self.V = np.vstack([self.V] + newV)
                    self.Rr = np.concatenate([self.Rr] + newR)
                    self.age = np.concatenate([self.age, np.zeros(len(src))])
                    n0 = len(self.C)
                    self.C = np.concatenate([self.C, (self.C[src] + 0.07 + 0.618034 * (n0 + np.arange(len(src)))) % 1.0])
                    for _ in range(min(len(cut), 2)):
                        self.play(t, None, 0.55)
                    if self.render:
                        m = min(len(cut), 4)
                        for k in range(m):
                            sp_ = c + nn[k] * self.Rsaw
                            ang = self.fx.uniform(0, TAU, 8)
                            self.parts.burst(np.tile(sp_, (8, 1)), np.stack([np.cos(ang), np.sin(ang)], 1) * 420,
                                             np.tile((1.0, 0.75, 0.3), (8, 1)), size=2.5, life=0.35)
        collide_discs(self.P, self.V, self.Rr, e=1.0, iters=1)
        self._saw_and_wall(c, spin=False)
        sp = np.hypot(self.V[:, 0], self.V[:, 1])
        fast = sp > 1800
        if fast.any():
            self.V[fast] *= (1800 / sp[fast])[:, None]
        if len(self.P) >= self.target:
            self.done_t = t
            q = self.P - c
            dd = np.hypot(q[:, 0], q[:, 1]) + 1e-6
            self.V += q / dd[:, None] * self.fx.uniform(500, 1000, (len(self.P), 1))
            self.fanfare(t)
            if self.render:  # the wall breaks so the burst visibly leaves through it
                n = 140
                ang = self.fx.uniform(0, TAU, n)
                pts = np.stack([CX + np.cos(ang) * self.R, CY + np.sin(ang) * self.R], 1)
                sp_ = self.fx.uniform(200, 700, n)
                self.parts.burst(pts, np.stack([np.cos(ang), np.sin(ang)], 1) * sp_[:, None],
                                 np.tile((1.0, 1.0, 1.0), (n, 1)), size=4, life=1.0)
            return True
        return False

    def draw(self, cr, t):
        if self.done_t is None or t < self.done_t:
            cr.set_line_width(7)
            cr.set_source_rgba(1, 1, 1, 0.85)
            cr.arc(CX, CY, self.R + 3.5, 0, TAU)
            cr.stroke()
        glow = len(self.P) < 60
        for (x, y), r, u in zip(self.P, self.Rr, self.C):
            glow_circle(cr, x, y, r, pal_color(self.pal, u % 1.0), glow=glow and 6 < r < 40)
        # saw blade
        rot = self.w * t
        teeth = 28
        cr.set_source_rgb(0.78, 0.80, 0.84)
        for k in range(teeth * 2 + 1):
            rr = self.Rsaw * (1.0 if k % 2 == 0 else 0.84)
            a = rot + k * math.pi / teeth
            (cr.move_to if k == 0 else cr.line_to)(CX + rr * math.cos(a), CY + rr * math.sin(a))
        cr.close_path()
        cr.fill()
        cr.set_source_rgb(0.55, 0.58, 0.63)
        cr.arc(CX, CY, self.Rsaw * 0.62, 0, TAU)
        cr.fill()
        cr.set_source_rgb(0.2, 0.2, 0.24)
        cr.arc(CX, CY, self.Rsaw * 0.16, 0, TAU)
        cr.fill()

    def hud(self, cr, t):
        text(cr, f"{len(self.P)}", CX, 405, 120)
        text(cr, f"PIECES / {self.target}", CX, 475, 34, (0.8, 0.8, 0.85))

    def finale_text(self):
        return f"{self.target} PIECES!"


MECHANICS = {
    "ring_escape": RingEscape,
    "split_overflow": SplitOverflow,
    "grow_ball": GrowBall,
    "color_war": ColorWar,
    "pendulum_wave": PendulumWave,
    "split_shape": SplitShape,
    "ring_tunnel": RingTunnel,
    "giant_ball": GiantBall,
    "saw_cut": SawCut,
}
