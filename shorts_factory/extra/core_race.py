"""Core race: the core dive with 3 named balls ("RED, GREEN or BLUE? Pick one").
Asking the viewer to pick a side up front is the strongest hold we have: once you
picked, you stay to see if you were right, and you say so in the comments.
First ball into the core wins; a live RINGS LEFT leaderboard re-sorts on every
lead change, and the pre-run prefers seeds with the most lead changes.
"""
from __future__ import annotations

from extra import core_dive
from extra._teams import pick_teams

NAME = "core_race"
CATEGORY = "spiral_reach_center"
TUNE = core_dive.TUNE
TITLES = ["{A}, {B} or {C}? Pick one 👇", "Which ball reaches the center first? 👇",
          "Pick a ball. Will it win? 🤔"]


def sample(rng, winter=False):
    p, key = core_dive.sample(rng)
    teams = pick_teams(rng, 3, winter)
    p.update({"balls": 3, "teams": teams, "back_out": True,
              "title_fill": {"A": teams[0].title(), "B": teams[1].title(), "C": teams[2].title()}})
    p["gap"] = float(rng.uniform(80, 120))
    return p, ("race", p["rings"], p["alternate"], "-".join(teams))


adjust = core_dive.adjust


class CoreRace(core_dive.CoreDive):
    pass


CLASS = CoreRace
