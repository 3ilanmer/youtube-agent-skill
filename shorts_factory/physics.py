"""Shared collision helpers, so every mechanic gets the same honest contacts.

* disc_pairs / collide_discs: ball-vs-ball contacts for hundreds of balls (uniform grid
  broadphase in numpy, impulse + positional correction weighted by mass ~ r^2).
* ring_contact: a ball against a ring with a gap. The solid part is a band of width lw; the
  two gap ends are round caps that collide like posts (and move with the spinning ring).
  This replaces "reflect off the full circle unless the ball fits", which made balls bounce
  off empty air in the gap and let a spinning ring slide through a ball.
* Sanity: counters a mechanic fills in while it runs; factory/qc reject a render whose
  physics went visibly wrong (balls inside each other, outside their wall, through a ring).
"""
from __future__ import annotations

import math

import numpy as np

TAU = 2 * math.pi


def wrap(a: float) -> float:
    return (a + math.pi) % TAU - math.pi


# ------------------------------------------------------------------ ball vs ball

def disc_pairs(P: np.ndarray, cell: float):
    """Candidate pairs (I, J) of points closer than about one cell, via a uniform grid."""
    n = len(P)
    if n < 2:
        z = np.zeros(0, np.int64)
        return z, z
    cell = max(float(cell), 1e-3)
    gx = np.floor(P[:, 0] / cell).astype(np.int64)
    gy = np.floor(P[:, 1] / cell).astype(np.int64)
    gx -= gx.min() - 1
    gy -= gy.min() - 1
    ncx = int(gx.max()) + 3
    key = gy * ncx + gx
    order = np.argsort(key, kind="stable")
    ks = key[order]
    ar = np.arange(n)
    I, J = [], []
    for dx, dy in ((0, 0), (1, 0), (-1, 1), (0, 1), (1, 1)):
        nk = ks + dy * ncx + dx
        st = ar + 1 if (dx == 0 and dy == 0) else np.searchsorted(ks, nk, "left")
        en = np.searchsorted(ks, nk, "right")
        cnt = en - st
        top = int(cnt.max(initial=0))
        for k in range(top):
            m = cnt > k
            I.append(ar[m])
            J.append(st[m] + k)
    if not I:
        z = np.zeros(0, np.int64)
        return z, z
    return order[np.concatenate(I)], order[np.concatenate(J)]


def collide_discs(P: np.ndarray, V: np.ndarray, R, e: float = 1.0, iters: int = 2,
                  relax: float = 0.8) -> int:
    """Resolve overlaps between discs in place. R is a scalar or per-disc radii.
    Returns how many contacts had approaching velocities (for sound / stats)."""
    n = len(P)
    if n < 2:
        return 0
    Rv = np.full(n, float(R)) if np.isscalar(R) else np.asarray(R, float)
    I, J = disc_pairs(P, 2.0 * float(Rv.max()))
    if not len(I):
        return 0
    w = 1.0 / np.maximum(Rv, 1e-3) ** 2          # inverse mass, mass ~ area
    hits = 0
    for it in range(iters):
        d = P[J] - P[I]
        dist = np.hypot(d[:, 0], d[:, 1])
        rr = Rv[I] + Rv[J]
        m = dist < rr
        if not m.any():
            break
        i, j, d, dist, rr = I[m], J[m], d[m], dist[m], rr[m]
        tiny = dist < 1e-6
        if tiny.any():  # exactly coincident: split them along a fixed direction
            d[tiny] = np.array([1.0, 0.0])
            dist[tiny] = 1.0
        nx, ny = d[:, 0] / dist, d[:, 1] / dist
        wi, wj = w[i], w[j]
        ws = wi + wj
        if it == 0:
            rel = (V[j, 0] - V[i, 0]) * nx + (V[j, 1] - V[i, 1]) * ny
            app = rel < 0
            if app.any():
                imp = np.where(app, -(1 + e) * rel / ws, 0.0)
                V[:, 0] += np.bincount(j, imp * wj * nx, n) - np.bincount(i, imp * wi * nx, n)
                V[:, 1] += np.bincount(j, imp * wj * ny, n) - np.bincount(i, imp * wi * ny, n)
                hits = int(app.sum())
        pen = np.maximum(rr - dist, 0.0) * relax / ws
        P[:, 0] += np.bincount(j, pen * wj * nx, n) - np.bincount(i, pen * wi * nx, n)
        P[:, 1] += np.bincount(j, pen * wj * ny, n) - np.bincount(i, pen * wi * ny, n)
    return hits


def overlap_stats(P: np.ndarray, R, deep: float = 0.3, min_px: float = 1.5):
    """(share of discs overlapping a neighbour by more than `deep` x the smaller radius and more
    than min_px pixels, max ratio)."""
    n = len(P)
    if n < 2:
        return 0.0, 0.0
    Rv = np.full(n, float(R)) if np.isscalar(R) else np.asarray(R, float)
    I, J = disc_pairs(P, 2.0 * float(Rv.max()))
    if not len(I):
        return 0.0, 0.0
    d = P[J] - P[I]
    px = Rv[I] + Rv[J] - np.hypot(d[:, 0], d[:, 1])
    pen = px / np.minimum(Rv[I], Rv[J])
    bad = (pen > deep) & (px > min_px)
    if not bad.any():
        return 0.0, float(max(0.0, pen.max()))
    flag = np.zeros(n, bool)
    flag[I[bad]] = True
    flag[J[bad]] = True
    return float(flag.mean()), float(pen.max())


# ------------------------------------------------------------------ ball vs gapped ring

def gap_half_angle(R: float, clear: float, cap_r: float) -> float:
    """Half angle of a gap whose clear opening (between the two round caps) is `clear` px."""
    return math.asin(min(1.0, (clear / 2 + cap_r) / R))


def ring_contact(x, y, vx, vy, r, cx, cy, R, lw, gap_c, half, omega=0.0, cap_r=None,
                 e=1.0, solid=False):
    """Ball (x, y, r) against a ring centred at (cx, cy), radius R, band width lw, with a gap of
    +-half around angle gap_c (solid=True: no gap). The ring spins at omega rad/s.

    Returns (x, y, vx, vy, kind) where kind is None (no contact), "band" (hit the solid ring)
    or "cap" (hit a gap edge). Velocity is reflected only when the ball moves into the wall."""
    cap = lw / 2 if cap_r is None else cap_r
    dx, dy = x - cx, y - cy
    d = math.hypot(dx, dy)
    if d < 1e-9:
        return x, y, vx, vy, None
    ux, uy = dx / d, dy / d
    ang = math.atan2(dy, dx)
    in_gap = (not solid) and abs(wrap(ang - gap_c)) <= half
    if not in_gap:
        inner, outer = R - lw / 2, R + lw / 2
        if d <= R:
            if d + r <= inner:
                return x, y, vx, vy, None
            nx, ny = -ux, -uy           # wall normal points back towards the centre
            nd = inner - r
        else:
            if d - r >= outer:
                return x, y, vx, vy, None
            nx, ny = ux, uy
            nd = outer + r
        x, y = cx + ux * nd, cy + uy * nd
        wvx, wvy = -omega * (y - cy), omega * (x - cx)   # surface speed (only tangential)
        vn = (vx - wvx) * nx + (vy - wvy) * ny
        if vn < 0:
            vx -= (1 + e) * vn * nx
            vy -= (1 + e) * vn * ny
        return x, y, vx, vy, "band"
    kind = None
    # a ball wedged between both posts needs a few passes to settle against both
    for sg in (-1.0, 1.0, -1.0, 1.0, -1.0, 1.0):
        a = gap_c + sg * half
        px, py = cx + R * math.cos(a), cy + R * math.sin(a)
        qx, qy = x - px, y - py
        q = math.hypot(qx, qy)
        lim = r + cap
        if q >= lim:
            continue
        if q < 1e-9:
            qx, qy, q = ux, uy, 1.0
        nx, ny = qx / q, qy / q
        x, y = px + nx * lim, py + ny * lim
        wvx, wvy = -omega * (py - cy), omega * (px - cx)
        vn = (vx - wvx) * nx + (vy - wvy) * ny
        if vn < 0:
            vx -= (1 + e) * vn * nx
            vy -= (1 + e) * vn * ny
        kind = "cap"
    return x, y, vx, vy, kind


def ring_overlap(x, y, r, cx, cy, R, lw, gap_c, half, cap_r=None, solid=False) -> float:
    """How deep (px) the ball sits inside the drawn ring (band or caps); <= 0 means clear."""
    cap = lw / 2 if cap_r is None else cap_r
    dx, dy = x - cx, y - cy
    d = math.hypot(dx, dy)
    ang = math.atan2(dy, dx)
    if solid or abs(wrap(ang - gap_c)) > half:
        return r + lw / 2 - abs(d - R)
    best = -1e9
    for sg in (-1.0, 1.0):
        a = gap_c + sg * half
        best = max(best, r + cap - math.hypot(x - cx - R * math.cos(a), y - cy - R * math.sin(a)))
    return best


# ------------------------------------------------------------------ sanity counters

class Sanity:
    """Worst values seen while a mechanic runs. Limits live in qc.PHYSICS_LIMITS."""

    def __init__(self):
        self.v = {}
        self.hist = {}

    def worst(self, key, val):
        if val > self.v.get(key, float("-inf")):
            self.v[key] = float(val)

    def sustained(self, key, val, n=3):
        """Worst value that held for n checks in a row (a one-frame squeeze is invisible at 60 fps)."""
        h = self.hist.setdefault(key, [])
        h.append(float(val))
        del h[:-n]
        self.worst(key, min(h) if len(h) == n else 0.0)

    def as_dict(self):
        return {k: round(v, 3) for k, v in self.v.items()}
