"""Block Breaker: a dense rainbow mosaic of tiny blocks fills an arena (circle,
hexagon, octagon or heart) except a small pocket in the middle. 1-3 balls start
in the pocket; every block a ball touches breaks and the ball bounces off.
Every `split_every` broken blocks one ball splits in two, so the end gets
frantic. Counter: BLOCKS LEFT. Payoff: the last block breaks.
"""
from __future__ import annotations

import math

import cairo
import numpy as np

from engine import CX, CY, FPS, confetti, glow_circle, pal_color, text
from mechanics import Mechanic, TAU

NAME = "block_breaker"

HOOKS = [
    "Can {start} break all {blocks} blocks?",
    "{blocks} blocks vs {start}. Guess the time!",
    "Will the last of {blocks} blocks ever break?",
    "Every {split_every} blocks = +1 ball",
    "Wait for the LAST block...",
    "Guess how long {blocks} blocks last",
]

TAGS = ["#satisfying", "#oddlysatisfying", "#physics", "#simulation", "#shorts"]

TUNE = ("speed", 300.0, 2600.0)
TARGET = (25.0, 33.0)

SHAPES = ["circle", "hexagon", "octagon", "heart"]
LAYOUTS = ["spiral", "rings", "rays"]


CATEGORY = "ring_escape_big_count"  # same draw as "1991 rings": a huge exact number to clear
TITLES = ["Can 1 ball break all {N} blocks? 😳", "{N} blocks vs bouncing balls 🤯", "Wait for the last of {N} blocks 👇"]


def adjust(p, rng, window, short, winter):
    if short:
        p["blocks"] = int(rng.choice([500, 640, 800, 1000]))
        p["split_every"] = int(rng.choice([25, 40]))


def sample(rng):
    blocks = int(rng.choice([1000, 1200, 1500, 1991, 2000, 2025, 2500, 3000]))
    balls = int(rng.choice([1, 1, 1, 2, 3]))
    p = {
        "blocks": blocks,
        "balls": balls,
        "start": "1 ball" if balls == 1 else f"{balls} balls",
        "shape": str(rng.choice(SHAPES)),
        "layout": str(rng.choice(LAYOUTS)),
        "split_every": int(rng.choice([50, 75]) if blocks >= 2500 else
                           rng.choice([50, 75, 100]) if blocks >= 1500 else rng.choice([40, 50, 75])),
        "gravity": float(rng.uniform(250, 600)),
        "speed": float(rng.uniform(800, 1200)),
        "max_balls": int(rng.choice([24, 32, 40])),
    }
    key = (p["blocks"], p["shape"], p["balls"], p["layout"], p["split_every"])
    return p, key


# ---------------------------------------------------------------- geometry

def shape_poly(shape, R=450.0):
    if shape == "circle":
        a = np.linspace(0, TAU, 160, endpoint=False)
        pts = np.stack([np.cos(a), np.sin(a)], 1) * R
    elif shape in ("hexagon", "octagon"):
        n = 6 if shape == "hexagon" else 8
        a = np.arange(n) * TAU / n + (math.pi / 2 if n == 6 else math.pi / 8)
        pts = np.stack([np.cos(a), np.sin(a)], 1) * R
    else:  # heart
        t = np.linspace(0, TAU, 220, endpoint=False)
        x = 16 * np.sin(t) ** 3
        y = -(13 * np.cos(t) - 5 * np.cos(2 * t) - 2 * np.cos(3 * t) - np.cos(4 * t))
        pts = np.stack([x, y], 1)
        lo, hi = pts.min(0), pts.max(0)
        pts = (pts - (lo + hi) / 2) * (2 * R * 1.02 / (hi - lo).max())
    return pts + np.array([CX, CY])


def in_poly(P, poly):
    """Vectorised crossing-number test; P (m,2)."""
    A, B = poly, np.roll(poly, -1, 0)
    x, y = P[:, 0:1], P[:, 1:2]
    ya, yb, xa, xb = A[None, :, 1], B[None, :, 1], A[None, :, 0], B[None, :, 0]
    cond = (ya > y) != (yb > y)
    with np.errstate(divide="ignore", invalid="ignore"):
        xint = xa + (y - ya) * (xb - xa) / (yb - ya)
    return (np.sum(cond & (x < xint), 1) % 2) == 1


def closest_on_poly(P, poly):
    A = poly
    AB = np.roll(poly, -1, 0) - A
    L2 = np.sum(AB * AB, 1)
    AP = P[:, None, :] - A[None]
    t = np.clip(np.sum(AP * AB[None], 2) / L2[None], 0, 1)
    C = A[None] + t[..., None] * AB[None]
    d = np.hypot(*(P[:, None, :] - C).transpose(2, 0, 1))
    k = np.argmin(d, 1)
    idx = np.arange(len(P))
    return C[idx, k], d[idx, k]


def poly_centroid(poly):
    x, y = poly[:, 0], poly[:, 1]
    x1, y1 = np.roll(x, -1), np.roll(y, -1)
    c = x * y1 - x1 * y
    a = c.sum() / 2
    return np.array([((x + x1) * c).sum() / (6 * a), ((y + y1) * c).sum() / (6 * a)])


# ---------------------------------------------------------------- mechanic

class BlockBreaker(Mechanic):
    substeps = 5
    PAD = 3

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        self.total = int(p["blocks"])
        self.g = float(p["gravity"])
        self.poly = shape_poly(p["shape"])
        self.pc = poly_centroid(self.poly)
        if p["shape"] == "heart":
            self.pc = self.pc + (0, -20)
        _, din = closest_on_poly(self.pc[None], self.poly)
        self.inrad = float(din[0])
        self._build_grid()
        self.br = float(max(7.0, min(12.0, self.s * 0.62)))
        self.wall_r = self.inrad - self.br - 4
        n0 = int(p["balls"])
        a0 = rng.uniform(0, TAU)
        ang = a0 + np.arange(n0) * TAU / n0 + rng.uniform(-0.3, 0.3, n0)
        self.P = self.pc + np.stack([np.cos(ang), np.sin(ang)], 1) * (12.0 if n0 > 1 else 0.0)
        self.V = np.stack([np.cos(ang), np.sin(ang)], 1) * float(p["speed"])
        self.broken = 0
        self.next_split = int(p["split_every"])
        self.snd_frame, self.snd_n = -1, 0
        # render-only state
        self.pops = []
        self.trails = []
        self.flash = []
        self.layer = None

    # ---------------------------------------------------------- grid
    def _build_grid(self):
        poly, total = self.poly, self.total
        lo, hi = poly.min(0), poly.max(0)
        area = abs(0.5 * np.sum(poly[:, 0] * np.roll(poly[:, 1], -1) - np.roll(poly[:, 0], -1) * poly[:, 1]))
        s = math.sqrt(area / (total * 1.13)) * 1.05
        margin = 3.0
        for _ in range(200):
            nx = int(math.ceil((hi[0] - lo[0]) / s)) + 1
            ny = int(math.ceil((hi[1] - lo[1]) / s)) + 1
            gx0 = (lo[0] + hi[0]) / 2 - nx * s / 2
            gy0 = (lo[1] + hi[1]) / 2 - ny * s / 2
            ii, jj = np.meshgrid(np.arange(nx), np.arange(ny))
            ok = np.ones((ny, nx), bool)
            for dx, dy in ((margin, margin), (s - margin, margin), (margin, s - margin), (s - margin, s - margin)):
                pts = np.stack([gx0 + ii.ravel() * s + dx, gy0 + jj.ravel() * s + dy], 1)
                ok &= in_poly(pts, poly).reshape(ny, nx)
            if ok.sum() >= total * 1.12:
                break
            s *= 0.985
        self.s = s
        cx = gx0 + (ii + 0.5) * s
        cy = gy0 + (jj + 0.5) * s
        d = np.hypot(cx - self.pc[0], cy - self.pc[1])
        d_in = np.where(ok, d, -1.0).ravel()
        keep = np.argsort(-d_in, kind="stable")[:total]
        alive = np.zeros(ny * nx, bool)
        alive[keep] = True
        alive = alive.reshape(ny, nx)
        k = self.PAD
        self.alive = np.zeros((ny + 2 * k, nx + 2 * k), bool)
        self.alive[k:k + ny, k:k + nx] = alive
        self.gx0, self.gy0 = gx0 - k * s, gy0 - k * s
        self.nx, self.ny = nx + 2 * k, ny + 2 * k
        self.left = int(self.alive.sum())
        # colour per cell
        CXg = self.gx0 + (np.arange(self.nx)[None, :] + 0.5) * s
        CYg = self.gy0 + (np.arange(self.ny)[:, None] + 0.5) * s
        dx, dy = CXg - self.pc[0], CYg - self.pc[1]
        ang = (np.arctan2(dy, dx) / TAU) % 1.0
        rn = np.hypot(dx, dy) / max(1.0, float(d[ok].max()))
        lay = self.p["layout"]
        if lay == "rings":
            u = np.clip(rn, 0, 1)
        else:
            f = (ang + 0.9 * rn) % 1.0 if lay == "spiral" else (ang * 2) % 1.0
            u = 1 - np.abs(2 * f - 1)
        self.ucell = u
        # offsets of candidate cells around a ball
        r = 2
        oy, ox = np.meshgrid(np.arange(-r, r + 1), np.arange(-r, r + 1), indexing="ij")
        self.off = np.stack([oy.ravel(), ox.ravel()], 1)

    def cell_rgb(self, j, i):
        return pal_color(self.pal, float(self.ucell[j, i]))

    # ---------------------------------------------------------- sound
    def _sound(self, t, gain, kind="hit"):
        if not self.render:
            return
        f = int(t * FPS)
        if f != self.snd_frame:
            self.snd_frame, self.snd_n = f, 0
        if self.snd_n >= 2:
            return
        self.snd_n += 1
        self.play(t, None, gain, kind)

    # ---------------------------------------------------------- physics
    def _aim(self, b):
        js, is_ = np.nonzero(self.alive)
        if not len(js):
            return
        k = int(self.rng.integers(len(js)))
        tx = self.gx0 + (is_[k] + 0.5) * self.s
        ty = self.gy0 + (js[k] + 0.5) * self.s
        sp = float(self.p["speed"])
        dist = math.hypot(tx - self.P[b, 0], ty - self.P[b, 1])
        T = dist / sp
        ty -= 0.5 * self.g * T * T
        d = np.array([tx - self.P[b, 0], ty - self.P[b, 1]])
        self.V[b] = d / max(1e-6, np.hypot(*d)) * sp

    def _bounce(self, b, nrm):
        v = self.V[b]
        vn = v @ nrm
        if vn < 0:
            v = v - 2 * vn * nrm
        j = self.rng.uniform(-0.07, 0.07)
        c, s_ = math.cos(j), math.sin(j)
        v = np.array([c * v[0] - s_ * v[1], s_ * v[0] + c * v[1]])
        sp = float(self.p["speed"])
        self.V[b] = v / max(1e-6, math.hypot(*v)) * sp
        few = max(12, self.total // 40)
        if 0 < self.left <= few and self.rng.random() < 0.3:
            self._aim(b)

    def _move(self, dt):
        self.V[:, 1] += self.g * dt
        sp = np.hypot(self.V[:, 0], self.V[:, 1])
        cap = float(self.p["speed"]) * 1.3
        fast = sp > cap
        if fast.any():
            self.V[fast] *= (cap / sp[fast])[:, None]
        self.P += self.V * dt

    def _walls(self, t, sound=True):
        q = self.P - self.pc
        far = np.nonzero(np.hypot(q[:, 0], q[:, 1]) > self.wall_r)[0]
        if not len(far):
            return
        Pf = self.P[far]
        C, d = closest_on_poly(Pf, self.poly)
        ins = in_poly(Pf, self.poly)
        hit = (~ins) | (d < self.br)
        for k in np.nonzero(hit)[0]:
            b = far[k]
            if d[k] < 1e-6:
                nrm = self.pc - self.P[b]
            elif ins[k]:
                nrm = (self.P[b] - C[k])
            else:
                nrm = (C[k] - self.P[b])
            nrm = nrm / max(1e-6, math.hypot(*nrm))
            if (self.V[b] @ nrm) < 0:
                self._bounce(b, nrm)
                if sound:
                    self._sound(t, 0.25, "pop")
            self.P[b] = C[k] + nrm * (self.br + 0.3)

    def _blocks(self, t):
        s = self.s
        ci = np.floor((self.P[:, 0] - self.gx0) / s).astype(int)
        cj = np.floor((self.P[:, 1] - self.gy0) / s).astype(int)
        J = np.clip(cj[:, None] + self.off[None, :, 0], 0, self.ny - 1)
        I = np.clip(ci[:, None] + self.off[None, :, 1], 0, self.nx - 1)
        al = self.alive[J, I]
        if not al.any():
            return
        x0 = self.gx0 + I * s
        y0 = self.gy0 + J * s
        qx = np.clip(self.P[:, 0:1], x0, x0 + s)
        qy = np.clip(self.P[:, 1:2], y0, y0 + s)
        dx = self.P[:, 0:1] - qx
        dy = self.P[:, 1:2] - qy
        d = np.hypot(dx, dy)
        hit = al & (d < self.br)
        balls = np.nonzero(hit.any(1))[0]
        if not len(balls):
            return
        broken = []
        for b in balls:
            m = np.nonzero(hit[b])[0]
            nx_, ny_ = 0.0, 0.0
            for c in m:
                if d[b, c] > 1e-6:
                    nx_ += dx[b, c] / d[b, c]
                    ny_ += dy[b, c] / d[b, c]
                jj, ii = int(J[b, c]), int(I[b, c])
                if self.alive[jj, ii]:
                    self.alive[jj, ii] = False
                    broken.append((jj, ii))
            nn = math.hypot(nx_, ny_)
            nrm = np.array([nx_, ny_]) / nn if nn > 1e-6 else -self.V[b] / max(1e-6, np.hypot(*self.V[b]))
            self._bounce(b, nrm)
        if not broken:
            return
        self.left -= len(broken)
        jj, ii = broken[-1]
        self.last_pos = (self.gx0 + (ii + 0.5) * self.s, self.gy0 + (jj + 0.5) * self.s)
        self.broken += len(broken)
        self._sound(t, 0.6)
        if len(broken) > 1:
            self._sound(t, 0.35, "pop")
        if self.render:
            self._on_break(broken, t)
        while self.broken >= self.next_split and self.left > 0:
            self.next_split += int(self.p["split_every"])
            if len(self.P) < int(self.p["max_balls"]):
                src = int(balls[int(self.rng.integers(len(balls)))])
                a = self.rng.uniform(0.35, 0.7) * (1 if self.rng.random() < 0.5 else -1)
                c, s_ = math.cos(a), math.sin(a)
                v = self.V[src]
                nv = np.array([c * v[0] - s_ * v[1], s_ * v[0] + c * v[1]])
                self.P = np.vstack([self.P, self.P[src]])
                self.V = np.vstack([self.V, nv])
                if self.render:
                    self.flash.append((self.P[src].copy(), t))
                    self.trails.append([])

    def step(self, dt, t):
        self._move(dt)
        if self.done_t is not None:
            self._walls(t, sound=False)
            return True
        self._blocks(t)
        self._walls(t)
        if self.left <= 0:
            self.done_t = t
            self.fanfare(t)
            if self.render:
                confetti(self.parts, self.fx, self.pal, 300, *self.last_pos)
            return True
        return False

    # ---------------------------------------------------------- visuals
    def _on_break(self, broken, t):
        s = self.s
        for jj, ii in broken:
            x0 = self.gx0 + ii * s
            y0 = self.gy0 + jj * s
            rgb = self.cell_rgb(jj, ii)
            self.pops.append((x0 + s / 2, y0 + s / 2, rgb, t))
            if self.layer is not None:
                cr = self.layer_cr
                cr.set_operator(cairo.OPERATOR_CLEAR)
                cr.rectangle(x0 - self.lx, y0 - self.ly, s, s)
                cr.fill()
                cr.set_operator(cairo.OPERATOR_OVER)
        if len(self.parts.life) < 900:
            k = min(len(broken), 3)
            for jj, ii in broken[:k]:
                n = 4
                cx = self.gx0 + (ii + 0.5) * s
                cy = self.gy0 + (jj + 0.5) * s
                ang = self.fx.uniform(0, TAU, n)
                sp = self.fx.uniform(120, 420, n)
                vel = np.stack([np.cos(ang) * sp, np.sin(ang) * sp - 120], 1)
                col = np.tile(self.cell_rgb(jj, ii), (n, 1))
                self.parts.burst(np.tile([cx, cy], (n, 1)), vel, col, size=max(2.0, s * 0.18), life=0.6)

    def _build_layer(self):
        lo, hi = self.poly.min(0) - 20, self.poly.max(0) + 20
        self.lx, self.ly = float(lo[0]), float(lo[1])
        w, h = int(hi[0] - lo[0]) + 1, int(hi[1] - lo[1]) + 1
        self.layer = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        cr = cairo.Context(self.layer)
        self.layer_cr = cr
        s = self.s
        gap = max(1.0, s * 0.12)
        js, is_ = np.nonzero(self.alive)
        for jj, ii in zip(js, is_):
            x0 = self.gx0 + ii * s - self.lx + gap / 2
            y0 = self.gy0 + jj * s - self.ly + gap / 2
            r, g, b = self.cell_rgb(jj, ii)
            cr.set_source_rgb(r * 0.78, g * 0.78, b * 0.78)
            cr.rectangle(x0, y0, s - gap, s - gap)
            cr.fill()
            cr.set_source_rgb(min(1, r * 0.6 + 0.4), min(1, g * 0.6 + 0.4), min(1, b * 0.6 + 0.4))
            cr.rectangle(x0, y0, s - gap, max(1.0, (s - gap) * 0.28))
            cr.fill()
            cr.set_source_rgb(r, g, b)
            cr.rectangle(x0 + 1, y0 + max(1.0, (s - gap) * 0.28), s - gap - 2, (s - gap) * 0.55)
            cr.fill()

    def _outline(self, cr, lw, rgba):
        cr.set_line_width(lw)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_source_rgba(*rgba)
        cr.move_to(*self.poly[0])
        for x, y in self.poly[1:]:
            cr.line_to(x, y)
        cr.close_path()
        cr.stroke()

    def draw(self, cr, t):
        if self.layer is None:
            self._build_layer()
        # arena floor
        cr.move_to(*self.poly[0])
        for x, y in self.poly[1:]:
            cr.line_to(x, y)
        cr.close_path()
        cr.set_source_rgba(1, 1, 1, 0.04)
        cr.fill()
        self.layer.flush()
        cr.set_source_surface(self.layer, self.lx, self.ly)
        cr.paint()
        self._outline(cr, 22, (1, 1, 1, 0.07))
        self._outline(cr, 7, (1, 1, 1, 0.92))
        # pops: breaking blocks flash white and swell out
        s = self.s
        keep = []
        for x, y, rgb, t0 in self.pops:
            k = (t - t0) / 0.28
            if k >= 1:
                continue
            keep.append((x, y, rgb, t0))
            h = s * (0.5 + 0.6 * k)
            w_ = 1 - k
            cr.set_source_rgba(rgb[0] * k + w_, rgb[1] * k + w_, rgb[2] * k + w_, (1 - k) * 0.9)
            cr.rectangle(x - h, y - h, 2 * h, 2 * h)
            cr.fill()
        self.pops = keep[-600:]
        # split flashes
        self.flash = [(p, t0) for p, t0 in self.flash if t - t0 < 0.4]
        for p, t0 in self.flash:
            k = (t - t0) / 0.4
            cr.set_line_width(4)
            cr.set_source_rgba(1, 1, 1, 1 - k)
            cr.arc(p[0], p[1], self.br * (1.5 + 5 * k), 0, TAU)
            cr.stroke()
        # balls with short trails
        while len(self.trails) < len(self.P):
            self.trails.append([])
        many = len(self.P) > 12
        for b, (x, y) in enumerate(self.P):
            tr = self.trails[b]
            tr.append((x, y))
            del tr[:-8]
            for k, (tx, ty) in enumerate(tr[:-1]):
                a = (k + 1) / len(tr)
                cr.set_source_rgba(1, 1, 1, 0.22 * a)
                cr.arc(tx, ty, self.br * (0.4 + 0.5 * a), 0, TAU)
                cr.fill()
            glow_circle(cr, x, y, self.br, (1, 1, 1), glow=not many)

    def hud(self, cr, t):
        left = max(0, self.left)
        text(cr, f"{left:,}", CX, 405, 120, (1, 1, 1))
        n = len(self.P)
        text(cr, f"BLOCKS LEFT  ·  {n} BALL{'S' if n != 1 else ''}", CX, 475, 34, (0.8, 0.8, 0.85))

    def finale_text(self):
        return "CLEARED!"

    def finale_draw(self, cr, t):
        k = t - self.done_t
        a = min(1.0, k / 0.25)
        sc = 1.0 + 0.25 * math.exp(-k * 6)
        y = self.pc[1]
        text(cr, f"ALL {self.total:,}", CX, y - 70, 110 * sc, (1, 1, 1), a)
        text(cr, "GONE!", CX, y + 60, 140 * sc, (1, 1, 1), a)


CLASS = BlockBreaker
