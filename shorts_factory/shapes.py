"""Outline shapes for split_shape, in local coordinates (y points down),
normalised to fit [-1, 1]. Each has a colour map used for the final mosaic reveal."""
from __future__ import annotations

import math

import numpy as np


def _norm(pts):
    p = np.array(pts, float)
    lo, hi = p.min(0), p.max(0)
    p = p - (lo + hi) / 2
    return p / (np.abs(p).max())


def _star(n, r_in, rot=-math.pi / 2):
    return [((1.0 if i % 2 == 0 else r_in) * math.cos(rot + i * math.pi / n),
             (1.0 if i % 2 == 0 else r_in) * math.sin(rot + i * math.pi / n)) for i in range(2 * n)]


def _heart():
    pts = []
    for t in np.linspace(0, 2 * math.pi, 72, endpoint=False):
        x = 16 * math.sin(t) ** 3
        y = 13 * math.cos(t) - 5 * math.cos(2 * t) - 2 * math.cos(3 * t) - math.cos(4 * t)
        pts.append((x, -y))
    return pts


TREE = [(0, -1), (0.45, -0.45), (0.25, -0.45), (0.7, 0.15), (0.4, 0.15), (0.9, 0.7), (0.15, 0.7),
        (0.15, 1.0), (-0.15, 1.0), (-0.15, 0.7), (-0.9, 0.7), (-0.4, 0.15), (-0.7, 0.15), (-0.25, -0.45),
        (-0.45, -0.45)]
GIFT = [(-0.9, -0.3), (-0.12, -0.3), (-0.55, -0.8), (0, -0.42), (0.55, -0.8), (0.12, -0.3), (0.9, -0.3),
        (0.9, 0.95), (-0.9, 0.95)]
BELL = [(0, -1.0), (0.12, -0.95), (0.18, -0.85), (0.35, -0.7), (0.45, -0.4), (0.5, 0.1), (0.6, 0.45),
        (0.85, 0.7), (0.85, 0.82), (-0.85, 0.82), (-0.85, 0.7), (-0.6, 0.45), (-0.5, 0.1), (-0.45, -0.4),
        (-0.35, -0.7), (-0.18, -0.85), (-0.12, -0.95)]
DIAMOND = [(-0.55, -0.55), (0.55, -0.55), (0.95, -0.15), (0, 0.95), (-0.95, -0.15)]


def _hash(a, b):
    return ((a * 73856093) ^ (b * 19349663)) & 0xFFFF


def tree_color(x, y):
    if y > 0.72:
        return (0.48, 0.30, 0.16)
    if y < -0.82:
        return (1.0, 0.82, 0.25)
    h = _hash(int(math.floor(x * 6 + 10)), int(math.floor(y * 7 + 10))) % 11
    if h == 0:
        return (0.95, 0.15, 0.2)
    if h == 1:
        return (1.0, 0.8, 0.25)
    if h == 2:
        return (0.35, 0.6, 1.0)
    g = 0.42 + 0.3 * (1 - (y + 1) / 2)
    return (0.08, g, 0.22)


def star_color(x, y):
    r = min(1.0, math.hypot(x, y))
    return (1.0, 0.72 + 0.2 * (1 - r), 0.15 + 0.35 * (1 - r))


def heart_color(x, y):
    hl = math.exp(-((x + 0.4) ** 2 + (y + 0.3) ** 2) * 7) * 0.55
    return (min(1, 0.88 + hl), min(1, 0.1 + hl), min(1, 0.2 + hl))


def gift_color(x, y):
    if y < -0.3 or abs(x) < 0.12 or abs(y - 0.32) < 0.12:
        return (1.0, 0.8, 0.28)
    return (0.85, 0.12, 0.18)


def bell_color(x, y):
    if y > 0.62:
        return (0.85, 0.58, 0.14)
    hl = math.exp(-((x + 0.25) ** 2 * 6 + (y + 0.2) ** 2 * 2)) * 0.25
    return (1.0, min(1, 0.76 + hl), min(1, 0.22 + hl))


def snow_color(x, y):
    r = min(1.0, math.hypot(x, y))
    return (0.72 + 0.28 * (1 - r), 0.88 + 0.12 * (1 - r), 1.0)


def diamond_color(x, y):
    sector = int((math.atan2(y, x) + math.pi) / (math.pi / 4)) % 3
    return [(0.55, 0.9, 1.0), (0.3, 0.7, 1.0), (0.9, 0.98, 1.0)][sector]


SHAPES = {
    "tree": {"emoji": "🎄", "pts": _norm(TREE), "color": tree_color, "winter": True,
             "payoff": "MERRY CHRISTMAS!", "word": "TREE"},
    "gift": {"emoji": "🎁", "pts": _norm(GIFT), "color": gift_color, "winter": True,
             "payoff": "GIFT WRAPPED!", "word": "GIFT"},
    "bell": {"emoji": "🔔", "pts": _norm(BELL), "color": bell_color, "winter": True,
             "payoff": "JINGLE!", "word": "BELL"},
    "snowflake": {"emoji": "❄️", "pts": _norm(_star(6, 0.34)), "color": snow_color, "winter": True,
                  "payoff": "LET IT SNOW!", "word": "SNOWFLAKE"},
    "star": {"emoji": "⭐", "pts": _norm(_star(5, 0.45)), "color": star_color, "winter": True,
             "payoff": "FULL STAR!", "word": "STAR"},
    "heart": {"emoji": "❤️", "pts": _norm(_heart()), "color": heart_color, "winter": False,
              "payoff": "FULL HEART!", "word": "HEART"},
    "diamond": {"emoji": "💎", "pts": _norm(DIAMOND), "color": diamond_color, "winter": False,
                "payoff": "SHINE!", "word": "DIAMOND"},
}


def polygon_area(pts):
    x, y = pts[:, 0], pts[:, 1]
    return 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def inside(P, A, B):
    """Even-odd point-in-polygon for many points. P (n,2); A, B (m,2) edge endpoints."""
    px, py = P[:, 0:1], P[:, 1:2]
    ax, ay, bx, by = A[:, 0], A[:, 1], B[:, 0], B[:, 1]
    crosses = (ay > py) != (by > py)
    with np.errstate(divide="ignore", invalid="ignore"):
        xint = (bx - ax) * (py - ay) / (by - ay) + ax
    return (np.sum(crosses & (px < xint), 1) % 2) == 1
