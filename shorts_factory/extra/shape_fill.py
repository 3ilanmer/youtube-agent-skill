"""shape_fill: one ball splits on wall hits inside a glowing outline (tree, star, gift,
snowman, ...) until the pile of balls fills the shape; then a colour wave sweeps through
the pile and the shape lights up in its own colours.

Collision with the outline uses a signed distance field built once per shape from a
cairo-rasterised mask, so any shape (unions, holes, strokes) is handled the same way and
balls cannot leak. Ball-ball contacts use a numpy uniform-grid broad phase.
"""
from __future__ import annotations

import math

import cairo
import numpy as np

from engine import CX, PALETTES, W, confetti, glow_circle, pal_color, text, wrap_text
from mechanics import TAU, Mechanic

NAME = "shape_fill"

SX, SY, S = CX, 1068.0, 470.0      # shape centre and unit (u, v in [-1, 1] -> pixels)
G = 2.0                            # SDF grid resolution (px)
GX0, GY0 = 40.0, SY - S - 60.0     # SDF grid origin
GNX, GNY = int((W - 80) / G), int((2 * S + 120) / G)
BAND = 28                          # cells of exact distance around the outline

FESTIVE = ["tree", "star", "gift", "snowman", "bell", "candy_cane", "bauble"]
PLAIN = ["heart", "house", "moon", "diamond", "star"]
DISPLAY = {"tree": "Christmas tree", "star": "star", "gift": "gift box", "snowman": "snowman",
           "bell": "bell", "candy_cane": "candy cane", "bauble": "ornament", "heart": "heart",
           "house": "house", "moon": "moon", "diamond": "diamond"}
FALLBACK_PAL = {"tree": "mint", "star": "gold", "gift": "sunset", "snowman": "ice", "bell": "gold",
                "candy_cane": "candy", "bauble": "fire"}
PACK = 0.86                        # fraction of the shape area covered by balls when "full"


# ------------------------------------------------------------------ shapes
def _X(u):
    return SX + u * S


def _Y(v):
    return SY + v * S


def _poly(cr, pts):
    cr.move_to(_X(pts[0][0]), _Y(pts[0][1]))
    for u, v in pts[1:]:
        cr.line_to(_X(u), _Y(v))
    cr.close_path()
    cr.fill()


def _circle(cr, u, v, r):
    cr.new_sub_path()
    cr.arc(_X(u), _Y(v), r * S, 0, TAU)
    cr.fill()


def _rect(cr, u0, v0, u1, v1):
    cr.rectangle(_X(u0), _Y(v0), (u1 - u0) * S, (v1 - v0) * S)
    cr.fill()


def _mirror(half):
    return half + [(-u, v) for u, v in reversed(half)]


def draw_shape(cr, name):
    """Fill the shape (opaque) on cr in frame pixel coordinates."""
    if name == "tree":
        half = [(0.0, -1.0), (0.40, -0.52), (0.22, -0.52), (0.64, -0.06), (0.42, -0.06),
                (0.88, 0.56), (0.15, 0.56), (0.15, 0.97)]
        _poly(cr, _mirror(half))
    elif name == "star":
        pts = []
        for k in range(10):
            a = -math.pi / 2 + k * math.pi / 5
            r = 0.95 if k % 2 == 0 else 0.42
            pts.append((r * math.cos(a), 0.1 + r * math.sin(a)))
        _poly(cr, pts)
    elif name == "heart":
        ts = np.linspace(0, TAU, 160, endpoint=False)
        x = 16 * np.sin(ts) ** 3
        y = -(13 * np.cos(ts) - 5 * np.cos(2 * ts) - 2 * np.cos(3 * ts) - np.cos(4 * ts))
        k = 0.9 / 16.5
        _poly(cr, list(zip(x * k, y * k + 0.08)))
    elif name == "gift":
        _rect(cr, -0.78, -0.3, 0.78, 0.98)
        _rect(cr, -0.88, -0.5, 0.88, -0.28)
        _circle(cr, -0.24, -0.66, 0.2)
        _circle(cr, 0.24, -0.66, 0.2)
    elif name == "snowman":
        _circle(cr, 0.0, 0.53, 0.45)
        _circle(cr, 0.0, -0.04, 0.33)
        _circle(cr, 0.0, -0.5, 0.24)
        _rect(cr, -0.3, -0.77, 0.3, -0.68)
        _rect(cr, -0.19, -0.99, 0.19, -0.74)
    elif name == "bell":
        cr.move_to(_X(-0.18), _Y(-0.78))
        cr.curve_to(_X(-0.5), _Y(-0.72), _X(-0.5), _Y(-0.2), _X(-0.55), _Y(0.25))
        cr.curve_to(_X(-0.6), _Y(0.55), _X(-0.85), _Y(0.62), _X(-0.85), _Y(0.72))
        cr.line_to(_X(0.85), _Y(0.72))
        cr.curve_to(_X(0.85), _Y(0.62), _X(0.6), _Y(0.55), _X(0.55), _Y(0.25))
        cr.curve_to(_X(0.5), _Y(-0.2), _X(0.5), _Y(-0.72), _X(0.18), _Y(-0.78))
        cr.close_path()
        cr.fill()
        _circle(cr, 0.0, -0.84, 0.12)
        _circle(cr, 0.0, 0.8, 0.17)
    elif name == "candy_cane":
        cr.set_line_width(0.36 * S)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.move_to(_X(0.42), _Y(0.8))
        cr.line_to(_X(0.42), _Y(-0.38))
        cr.arc_negative(_X(0.0), _Y(-0.38), 0.42 * S, 0.0, -math.pi)
        cr.line_to(_X(-0.42), _Y(-0.12))
        cr.stroke()
    elif name == "bauble":
        _circle(cr, 0.0, 0.16, 0.8)
        _rect(cr, -0.17, -0.8, 0.17, -0.6)
        _circle(cr, 0.0, -0.86, 0.1)
    elif name == "house":
        _poly(cr, [(-0.72, 0.98), (-0.72, 0.0), (-0.9, 0.0), (0.0, -0.86), (0.9, 0.0),
                   (0.72, 0.0), (0.72, 0.98)])
        _rect(cr, 0.38, -0.72, 0.6, -0.2)
    elif name == "moon":
        _circle(cr, -0.05, 0.02, 0.92)
        cr.set_operator(cairo.OPERATOR_CLEAR)
        _circle(cr, 0.38, -0.2, 0.74)
        cr.set_operator(cairo.OPERATOR_OVER)
    elif name == "diamond":
        _poly(cr, [(-0.52, -0.72), (0.52, -0.72), (0.9, -0.28), (0.0, 0.96), (-0.9, -0.28)])
    else:
        raise ValueError(name)


_CACHE = {}


def shape_field(name):
    """(sdf, grad_x, grad_y, inside_mask, area_px, spawn_xy) on the G-px grid, cached."""
    if name in _CACHE:
        return _CACHE[name]
    surf = cairo.ImageSurface(cairo.FORMAT_A8, GNX, GNY)
    cr = cairo.Context(surf)
    cr.scale(1 / G, 1 / G)
    cr.translate(-GX0, -GY0)
    cr.set_source_rgba(1, 1, 1, 1)
    draw_shape(cr, name)
    surf.flush()
    stride = surf.get_stride()
    a = np.frombuffer(surf.get_data(), np.uint8).reshape(GNY, stride)[:, :GNX]
    ins = a > 127
    xs = GX0 + (np.arange(GNX) + 0.5) * G
    ys = GY0 + (np.arange(GNY) + 0.5) * G
    # boundary samples: midpoints between neighbouring inside/outside cells
    bx, by = [], []
    h = ins[:, :-1] != ins[:, 1:]
    jj, ii = np.nonzero(h)
    bx.append(xs[ii] + G / 2)
    by.append(ys[jj])
    v = ins[:-1, :] != ins[1:, :]
    jj, ii = np.nonzero(v)
    bx.append(xs[ii])
    by.append(ys[jj] + G / 2)
    bx, by = np.concatenate(bx), np.concatenate(by)
    # band around the outline (dilate the edge cells)
    edge = np.zeros_like(ins)
    edge[:, :-1] |= h
    edge[:, 1:] |= h
    edge[:-1, :] |= v
    edge[1:, :] |= v
    band = edge.copy()
    for _ in range(BAND):
        b = band.copy()
        b[1:, :] |= band[:-1, :]
        b[:-1, :] |= band[1:, :]
        b[:, 1:] |= band[:, :-1]
        b[:, :-1] |= band[:, 1:]
        band = b
    dist = np.full(ins.shape, BAND * G + G, np.float64)
    jj, ii = np.nonzero(band)
    px, py = xs[ii], ys[jj]
    dd = np.empty(len(px))
    ch = 2048
    for s in range(0, len(px), ch):
        dx = px[s:s + ch, None] - bx[None, :]
        dy = py[s:s + ch, None] - by[None, :]
        dd[s:s + ch] = np.sqrt((dx * dx + dy * dy).min(1))
    dist[jj, ii] = dd
    sdf = np.where(ins, -dist, dist)
    gy, gx = np.gradient(sdf, G)
    nrm = np.hypot(gx, gy) + 1e-9
    gx, gy = gx / nrm, gy / nrm
    area = float(ins.sum()) * G * G
    # spawn at the deepest interior point (upper half preferred so the first fall is visible)
    depth = np.where(ins, dist, 0.0) - np.where(ins, 0.0, 1e9)
    depth = depth - 0.15 * np.maximum(0, (ys[:, None] - SY))
    j, i = np.unravel_index(np.argmax(depth), depth.shape)
    res = (sdf, gx, gy, ins, area, (float(xs[i]), float(ys[j])))
    _CACHE[name] = res
    return res


def sample_sdf(sdf, px, py):
    fx = np.clip((px - GX0) / G - 0.5, 0, GNX - 1.001)
    fy = np.clip((py - GY0) / G - 0.5, 0, GNY - 1.001)
    i0 = fx.astype(np.int64)
    j0 = fy.astype(np.int64)
    tx, ty = fx - i0, fy - j0
    s = (sdf[j0, i0] * (1 - tx) * (1 - ty) + sdf[j0, i0 + 1] * tx * (1 - ty)
         + sdf[j0 + 1, i0] * (1 - tx) * ty + sdf[j0 + 1, i0 + 1] * tx * ty)
    return s, j0 + (ty > 0.5), i0 + (tx > 0.5)


# ------------------------------------------------------------------ colours of the lit shape
RED, GOLD, WHITE = (0.95, 0.12, 0.18), (1.0, 0.78, 0.18), (0.95, 0.97, 1.0)
GREEN, DKGREEN = (0.12, 0.78, 0.3), (0.03, 0.55, 0.22)
BLUE, BROWN, ORANGE = (0.25, 0.55, 1.0), (0.6, 0.34, 0.14), (1.0, 0.5, 0.08)
DARK, SILVER, PINK = (0.2, 0.2, 0.26), (0.78, 0.84, 0.9), (1.0, 0.42, 0.66)


def lit_color(name, u, v, h):
    """Target colour of a ball at shape coords (u, v) with per-ball hash h in [0, 1)."""
    if name == "tree":
        if v > 0.56:
            return BROWN
        if v < -0.86:
            return GOLD
        if h < 0.2:
            return (RED, GOLD, BLUE, WHITE)[int(h * 20) % 4]
        return GREEN if h < 0.65 else DKGREEN
    if name == "star":
        return (1.0, 0.93, 0.5) if u * u + (v - 0.1) ** 2 < 0.06 else (GOLD if h < 0.8 else (1.0, 0.65, 0.1))
    if name == "heart":
        if h < 0.07:
            return WHITE
        return RED if v > 0.1 + 0.15 * h else PINK
    if name == "gift":
        if v < -0.5 or abs(u) < 0.11 or -0.5 <= v < -0.28 and abs(u) < 0.2:
            return GOLD
        return RED if v > -0.28 else (0.8, 0.08, 0.14)
    if name == "snowman":
        if v < -0.77:
            return DARK
        if v < -0.68:
            return RED
        for eu, ev, er, col in ((-0.09, -0.56, 0.045, DARK), (0.09, -0.56, 0.045, DARK),
                                (0.06, -0.46, 0.06, ORANGE), (0.0, -0.08, 0.05, DARK),
                                (0.0, 0.08, 0.05, DARK), (0.0, 0.36, 0.055, DARK)):
            if (u - eu) ** 2 + (v - ev) ** 2 < er * er:
                return col
        if -0.32 < v < -0.23:
            return RED
        return WHITE
    if name == "bell":
        if v > 0.7:
            return (0.85, 0.45, 0.12)
        if 0.48 < v < 0.58:
            return RED
        return GOLD if h < 0.75 else (1.0, 0.9, 0.45)
    if name == "candy_cane":
        return RED if ((u + v) * 3.2) % 1.0 < 0.5 else WHITE
    if name == "bauble":
        if v < -0.6:
            return SILVER
        if abs(v - 0.16) < 0.08 or h < 0.06:
            return GOLD
        return RED if h < 0.8 else (0.8, 0.06, 0.14)
    if name == "house":
        if 0.36 < u < 0.62 and v < -0.2:
            return BROWN
        if v < 0.0:
            return RED
        if abs(u) < 0.14 and v > 0.55:
            return BROWN
        if abs(abs(u) - 0.42) < 0.14 and 0.18 < v < 0.42:
            return (1.0, 0.9, 0.35)
        return (0.96, 0.8, 0.55)
    if name == "moon":
        return (1.0, 0.95, 0.62) if h < 0.8 else (0.85, 0.8, 0.5)
    # diamond
    if v < -0.28:
        return (0.8, 0.97, 1.0)
    return (0.3, 0.8, 1.0) if u < 0 else (0.55, 0.9, 1.0)


# ------------------------------------------------------------------ mechanic
class ShapeFill(Mechanic):
    """One ball splits on wall hits until the pile fills the outline; then it lights up."""

    def __init__(self, rng, pal, music, params):
        super().__init__(rng, pal, music, params)
        p = params
        self.name = p["shape"]
        self.sdf, self.gx, self.gy, self.ins, self.area, spawn = shape_field(self.name)
        self.target = int(p["target"])
        self.r = float(p["ball_r"])
        self.g = float(p["gravity"])
        self.kick = float(p["kick"])
        self.spawn = np.array(spawn)
        self.P = np.array([spawn])
        a = rng.uniform(-0.8, 0.8) - math.pi / 2
        self.V = np.array([[math.cos(a) * self.kick, math.sin(a) * self.kick]])
        self.H = np.array([0.0])
        self.last_split = 0.0
        self.last_kick = 0.0
        self.cell = 2 * self.r
        self.ncx = int(W / self.cell) + 3
        self.full = False
        self.wave_t = None
        self.lit = None
        self.layer = None
        self.flakes = None

    # ---------------------------------------------------------- physics
    def _pairs(self):
        P = self.P
        n = len(P)
        cx = np.clip((P[:, 0] / self.cell).astype(np.int64) + 1, 1, self.ncx - 2)
        cy = np.clip((P[:, 1] / self.cell).astype(np.int64) + 1, 1, 10 ** 6)
        key = cy * self.ncx + cx
        order = np.argsort(key, kind="stable")
        ks = key[order]
        ar = np.arange(n)
        I, J = [], []
        for dx, dy in ((0, 0), (1, 0), (-1, 1), (0, 1), (1, 1)):
            nk = ks + dy * self.ncx + dx
            if dx == 0 and dy == 0:
                st = ar + 1
            else:
                st = np.searchsorted(ks, nk, "left")
            en = np.searchsorted(ks, nk, "right")
            cnt = en - st
            if not len(cnt):
                continue
            for k in range(int(cnt.max(initial=0))):
                m = cnt > k
                I.append(ar[m])
                J.append(st[m] + k)
        if not I:
            return np.zeros(0, np.int64), np.zeros(0, np.int64)
        return order[np.concatenate(I)], order[np.concatenate(J)]

    def _collide(self, I, J):
        P, n = self.P, len(self.P)
        d = P[J] - P[I]
        dist = np.hypot(d[:, 0], d[:, 1])
        D = 2 * self.r
        m = dist < D
        if not m.any():
            return
        I, J, d, dist = I[m], J[m], d[m], np.maximum(dist[m], 1e-6)
        nx, ny = d[:, 0] / dist, d[:, 1] / dist
        pen = (D - dist) * 0.45
        P[:, 0] += np.bincount(J, nx * pen, n) - np.bincount(I, nx * pen, n)
        P[:, 1] += np.bincount(J, ny * pen, n) - np.bincount(I, ny * pen, n)

    def _walls(self, first=False):
        P = self.P
        s, j, i = sample_sdf(self.sdf, P[:, 0], P[:, 1])
        hit = s > -self.r
        if not hit.any():
            return None
        idx = np.nonzero(hit)[0]
        far = s[idx] > BAND * G * 0.8   # should never happen: put it back in the middle
        if far.any():
            P[idx[far]] = self.spawn
        nx, ny = self.gx[j[idx], i[idx]], self.gy[j[idx], i[idx]]
        pen = s[idx] + self.r + 0.1
        P[idx, 0] -= nx * pen
        P[idx, 1] -= ny * pen
        if first:
            vn = self.V[idx, 0] * nx + self.V[idx, 1] * ny
            out = vn > 0
            return idx[out], nx[out], ny[out], vn[out]
        return None

    def step(self, dt, t):
        # position-based dynamics: integrate, satisfy contacts, derive velocity
        P0 = self.P.copy()
        V = self.V
        V[:, 1] += self.g * dt
        self.P += V * dt
        I, J = self._pairs()
        hits = self._walls(True)
        for _ in range(4):
            self._collide(I, J)
            self._walls()
        P = self.P
        V = (P - P0) / dt * 0.9995
        if hits is not None:
            hit_idx, nx, ny, vn = hits
            # elastic-ish bounce off the outline (PBD alone would kill the normal speed)
            vn_now = V[hit_idx, 0] * nx + V[hit_idx, 1] * ny
            add = np.maximum(0.0, vn_now + 0.88 * vn)
            V[hit_idx, 0] -= add * nx
            V[hit_idx, 1] -= add * ny
        else:
            hit_idx, vn = np.zeros(0, np.int64), np.zeros(0)
        self.V = V
        sp = np.hypot(V[:, 0], V[:, 1])
        fast = sp > 2200
        if fast.any():
            V[fast] *= (2200 / sp[fast])[:, None]
        if self.full:
            return True
        n = len(P)
        # quadratic schedule: the ball count may not run ahead of quota(t); wall hits
        # (with a random chance) are what actually create the balls
        T = 28.5 / max(self.p["split_p"], 1e-3)
        quota = 1 + (self.target - 1) * min(1.0, t / T) ** 2
        room = min(int(math.ceil(quota)), self.target) - n
        strong = hit_idx[vn > 220]
        if len(strong):
            roll = self.rng.random(len(strong)) < 0.7
            kids = strong[roll][:max(0, room)]
            if len(kids):
                self._split(kids)
                self.last_split = t
                self.play(t, None, 0.55)
            elif self.fx.random() < 0.12:
                self.play(t, None, 0.22, "pop")
        n = len(self.P)
        if n < self.target and (t - self.last_split > 0.4 or (room > 2 and t - self.last_kick > 0.06)):
            # keep the pile alive: a ball near the top of the pile is launched again
            top = np.argsort(self.P[:, 1])[:12]
            k = int(top[int(self.rng.integers(len(top)))])
            a = self.rng.uniform(-1.1, 1.1) - math.pi / 2
            self.V[k] = (math.cos(a) * self.kick * 1.2, math.sin(a) * self.kick * 1.2)
            self.last_kick = t
            if t - self.last_split > 0.4:
                self.last_split = t
        if len(self.P) >= self.target:
            self.full = True
            self.done_t = t
            self.wave_t = t
            self.fanfare(t)
            if self.render:
                confetti(self.parts, self.fx, self.pal, 200, SX, SY - 0.3 * S, 1000)
            return True
        return False

    def _split(self, kids):
        P, V = self.P, self.V
        k = len(kids)
        ang = self.rng.uniform(0.35, 0.9, k) * np.where(self.rng.random(k) < 0.5, -1, 1)
        vx, vy = V[kids, 0], V[kids, 1]
        sp = np.maximum(np.hypot(vx, vy), self.kick)
        base = np.arctan2(vy, vx)
        a1, a2 = base + ang, base - ang
        nv = np.stack([np.cos(a1) * sp, np.sin(a1) * sp], 1)
        V[kids] = np.stack([np.cos(a2) * sp, np.sin(a2) * sp], 1)
        off = np.stack([-np.sin(base), np.cos(base)], 1) * self.r * 0.6
        newp = P[kids] + off
        P[kids] -= off
        n0 = len(self.H)
        self.P = np.vstack([P, newp])
        self.V = np.vstack([V, nv])
        self.H = np.concatenate([self.H, ((n0 + np.arange(k)) * 0.618034) % 1.0])

    # ---------------------------------------------------------- drawing
    def _build_layer(self):
        """Static glowing outline, rendered once from the distance field."""
        x0, y0 = int(GX0), int(GY0)
        w, h = GNX * int(G), GNY * int(G)
        ys, xs = np.mgrid[0:h, 0:w]
        s, _, _ = sample_sdf(self.sdf, (xs + x0 + 0.5).ravel(), (ys + y0 + 0.5).ravel())
        s = s.reshape(h, w)
        col = np.array(self.outline_rgb())
        core = np.clip(4.5 - np.abs(s - 4.5), 0, 1)
        glow = np.where(s > 0, 0.38 * np.clip(np.exp(-s / 18.0) - math.exp(-48 / 18.0), 0, 1), 0.22 * np.exp(s / 10.0))
        fill = np.where(s < 0, 0.05, 0.0)
        alpha = np.clip(core + glow * (1 - core) + fill, 0, 1)
        rgb = col[None, None, :] * (1 - core[..., None] * 0.35) + core[..., None] * 0.35
        pre = np.empty((h, w, 4), np.uint8)
        pre[..., 0] = (rgb[..., 2] * alpha * 255).astype(np.uint8)
        pre[..., 1] = (rgb[..., 1] * alpha * 255).astype(np.uint8)
        pre[..., 2] = (rgb[..., 0] * alpha * 255).astype(np.uint8)
        pre[..., 3] = (alpha * 255).astype(np.uint8)
        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
        st = surf.get_stride()
        buf = np.ndarray((h, st // 4, 4), np.uint8, surf.get_data())
        buf[:, :w] = pre
        surf.mark_dirty()
        self.layer = (surf, x0, y0)

    def outline_rgb(self):
        if self.p.get("theme") == "xmas":
            return {"tree": (0.45, 1.0, 0.55), "snowman": (0.75, 0.9, 1.0),
                    "candy_cane": (1.0, 0.45, 0.5), "gift": (1.0, 0.45, 0.45)}.get(self.name, (1.0, 0.85, 0.35))
        c = pal_color(self.pal, 0.25)
        return tuple(0.65 * x + 0.35 for x in c)

    def _colors(self, t):
        n = len(self.P)
        base = np.array([pal_color(self.pal, (u * 0.9 + 0.05) % 1.0) for u in np.round(self.H * 24) / 24])
        if self.wave_t is None:
            return base
        if self.lit is None or len(self.lit) != n:
            uv = (self.P - (SX, SY)) / S
            self.lit = np.array([lit_color(self.name, u, v, (hh * 7.31) % 1.0)
                                 for (u, v), hh in zip(uv, self.H)])
        v = (self.P[:, 1] - SY) / S
        front = 1.15 - (t - self.wave_t) / 1.0 * 2.4
        k = np.clip((v - front) / 0.25, 0, 1)[:, None]
        flash = np.clip(1 - np.abs(v - front) / 0.12, 0, 1)[:, None]
        c = base * (1 - k) + self.lit * k
        return c * (1 - flash) + flash

    def draw(self, cr, t):
        if self.layer is None:
            self._build_layer()
        surf, x0, y0 = self.layer
        cr.set_source_surface(surf, x0, y0)
        if self.done_t is not None:
            cr.paint_with_alpha(1.0)
            k = max(0.0, 1 - (t - self.done_t) / 0.6)
            if k > 0:
                cr.paint_with_alpha(k)
        else:
            cr.paint()
        cols = self._colors(t)
        q = np.round(cols * 20).astype(np.int64)
        code = q[:, 0] * 441 + q[:, 1] * 21 + q[:, 2]
        order = np.argsort(code, kind="stable")
        cs = code[order]
        cuts = np.nonzero(np.diff(cs))[0] + 1
        rr = self.r * 0.93
        P = self.P
        few = len(P) < 60
        for grp in np.split(order, cuts):
            rgb = cols[grp[0]]
            if few:
                for i in grp:
                    glow_circle(cr, P[i, 0], P[i, 1], rr, tuple(rgb))
                continue
            cr.set_source_rgb(*rgb)
            for i in grp:
                cr.move_to(P[i, 0] + rr, P[i, 1])
                cr.arc(P[i, 0], P[i, 1], rr, 0, TAU)
            cr.fill()
        # small highlight dot makes the pile read as glossy balls
        cr.set_source_rgba(1, 1, 1, 0.33)
        hr = rr * 0.3
        for x, y in P:
            cr.move_to(x - rr * 0.35 + hr, y - rr * 0.35)
            cr.arc(x - rr * 0.35, y - rr * 0.35, hr, 0, TAU)
        cr.fill()
        if self.lit is not None and t - self.wave_t > 0.8:
            # twinkle: lights in the lit shape pulse
            tw = (np.sin(t * 5 + self.H * 40) > 0.6) & ((self.H * 7.31) % 1.0 < 0.2)
            for i in np.nonzero(tw)[0][:120]:
                cr.set_source_rgba(*self.lit[i], 0.25)
                cr.arc(P[i, 0], P[i, 1], rr * 1.9, 0, TAU)
                cr.fill()

    def _snow(self, cr, t):
        if self.flakes is None:
            n = 46
            self.flakes = (self.fx.uniform(0, W, n), self.fx.uniform(0, 1920, n),
                           self.fx.uniform(40, 110, n), self.fx.uniform(2, 5.5, n), self.fx.uniform(0, TAU, n))
        x0, y0, sp, sz, ph = self.flakes
        y = (y0 + sp * t) % 1960 - 20
        x = x0 + 18 * np.sin(t * 0.9 + ph)
        cr.set_source_rgba(1, 1, 1, 0.35)
        for xi, yi, si in zip(x, y, sz):
            cr.move_to(xi + si, yi)
            cr.arc(xi, yi, si, 0, TAU)
        cr.fill()

    def hud(self, cr, t):
        n = len(self.P)
        pct = 100 if self.full else min(99, int(100 * n / self.target))
        text(cr, f"{pct}%", CX, 405, 120)
        text(cr, f"FILLED  ·  {n} BALL" + ("S" if n != 1 else ""), CX, 475, 34, (0.8, 0.8, 0.85))

    def finale_text(self):
        return "MERRY CHRISTMAS!" if self.p.get("theme") == "xmas" else "FULL!"

    def finale_draw(self, cr, t):
        k = t - self.done_t
        a = min(1.0, k / 0.25)
        scale = 1.0 + 0.25 * math.exp(-k * 6)
        s = self.finale_text()
        if len(s) > 9:
            wrap_text(cr, s, CX, SY - 40, 118 * scale, max_w=900, alpha=a)
        else:
            text(cr, s, CX, SY - 40, 140 * scale, (1, 1, 1), a)


CLASS = ShapeFill

HOOKS = [
    "Can 1 ball fill the whole {shape_name}?",
    "1 ball becomes {target}. Will the {shape_name} fill up?",
    "Guess when the {shape_name} is FULL",
    "Every bounce = +1 ball. Fill the {shape_name}!",
    "Wait for the {shape_name} to light up",
    "Will {target} balls fit in this {shape_name}?",
]
TAGS = ["#satisfying", "#oddlysatisfying", "#physics", "#simulation", "#shorts"]
TUNE = ("split_p", 0.05, 40.0)
TARGET = (25.0, 33.0)


def sample(rng):
    if rng.random() < 0.65:
        shape = str(rng.choice(FESTIVE))
        theme = "xmas"
    else:
        shape = str(rng.choice(PLAIN))
        theme = "plain"
    area = shape_field(shape)[4]
    r = float(rng.uniform(9.5, 13.5))
    n = int(area * PACK / (math.pi * r * r))
    if n > 900:
        r = math.sqrt(area * PACK / (math.pi * 900))
        n = 900
    if n < 300:
        r = max(9.0, math.sqrt(area * PACK / (math.pi * 300)))
        n = int(area * PACK / (math.pi * r * r))
    p = {"shape": shape, "shape_name": DISPLAY[shape], "theme": theme, "ball_r": round(r, 2),
         "target": int(n), "gravity": float(rng.uniform(900, 1500)), "kick": float(rng.uniform(750, 1050)),
         "split_p": float(rng.uniform(0.92, 1.08))}
    if theme == "xmas":
        opts = [k for k in ("xmas", "winter") if k in PALETTES]
        p["palette"] = str(rng.choice(opts)) if opts else FALLBACK_PAL[shape]
    key = (shape, theme, int(round(r)), int(round(p["gravity"], -2)))
    return p, key
