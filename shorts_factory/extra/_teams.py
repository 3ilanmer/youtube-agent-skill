"""Named, high-contrast team colours for the pick-a-side mechanics.

The name is shown on screen and in the title ("RED or BLUE?"), so each colour must
read as its name at a glance; the palette's hue sweep can't promise that.
"""
from __future__ import annotations

import math

import cairo

from engine import FONT

TEAMS = {
    "RED": (1.0, 0.24, 0.30),
    "BLUE": (0.25, 0.55, 1.0),
    "GREEN": (0.30, 0.95, 0.45),
    "YELLOW": (1.0, 0.86, 0.20),
    "PURPLE": (0.72, 0.42, 1.0),
    "ORANGE": (1.0, 0.56, 0.12),
    "PINK": (1.0, 0.45, 0.78),
    "CYAN": (0.30, 0.95, 1.0),
}
XMAS_TEAMS = ["RED", "GREEN", "YELLOW", "CYAN"]   # reads festive next to the winter skins
PAIRS = [("RED", "BLUE"), ("GREEN", "PURPLE"), ("ORANGE", "CYAN"), ("PINK", "GREEN"),
         ("YELLOW", "PURPLE"), ("RED", "CYAN"), ("BLUE", "ORANGE")]


def pick_teams(rng, n, winter=False):
    names = list(XMAS_TEAMS if winter and n <= len(XMAS_TEAMS) else TEAMS)
    idx = rng.permutation(len(names))[:n]
    return [names[i] for i in idx]


def chips(cr, items, y, size=40, gap=34):
    """A centred row of (label, rgb) text chips, e.g. a live leaderboard."""
    cr.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
    cr.set_font_size(size)
    widths = [cr.text_extents(s).x_advance for s, _ in items]
    total = sum(widths) + gap * (len(items) - 1)
    x = 540 - total / 2
    for (s, rgb), w in zip(items, widths):
        cr.set_source_rgba(0, 0, 0, 0.5)
        cr.move_to(x + 3, y + 4)
        cr.show_text(s)
        cr.set_source_rgb(*rgb)
        cr.move_to(x, y)
        cr.show_text(s)
        x += w + gap


def ball(cr, x, y, r, rgb, glow=1.0):
    for k, a in ((2.0, 0.10 * glow), (1.45, 0.20 * glow)):
        cr.set_source_rgba(*rgb, a)
        cr.arc(x, y, r * k, 0, 2 * math.pi)
        cr.fill()
    g = cairo.RadialGradient(x - r * 0.35, y - r * 0.35, r * 0.1, x, y, r)
    g.add_color_stop_rgb(0, *(min(1, c * 0.5 + 0.6) for c in rgb))
    g.add_color_stop_rgb(1, *rgb)
    cr.set_source(g)
    cr.arc(x, y, r, 0, 2 * math.pi)
    cr.fill()
