"""Plug-in mechanics, one module each, registered into mechanics.MECHANICS on import.

Each module defines:

    NAME      = "my_mechanic"             # id used in logs, filenames and --mechanic
    CLASS     = MyMechanic                # subclass of mechanics.Mechanic
    CATEGORY  = "crush_cut_saw"           # research category in production_rules.json
    TITLES    = ["... {N} ... 😳"]        # at most 8 words, exactly one emoji
    TUNE      = ("knob", lo, hi)          # raising knob makes the run finish sooner
    def sample(rng) -> (params, key)      # key goes into the no-repeat signature

This file turns that into the factory's plug-in contract (rule_category, sample_params,
tune_knob, title_templates; see README "Adding a mechanic").
"""
from __future__ import annotations

import importlib
import inspect
import pkgutil

from mechanics import MECHANICS

EXTRA = {}


def _adapt(mod):
    cls = mod.CLASS

    def sample_params(_cls, rng, window, short, winter):
        if "winter" in inspect.signature(mod.sample).parameters:
            p, key = mod.sample(rng, winter=winter)
        else:
            p, key = mod.sample(rng)
        p.pop("palette", None)  # the factory picks the palette (winter skins in season)
        p["theme"] = "xmas" if winter else "plain"  # festive look follows the winter skin
        p["window"] = [float(window[0]), float(window[1])]
        if hasattr(mod, "adjust"):
            mod.adjust(p, rng, window, short, winter)
        n = p.get("target", p.get("blocks"))
        return p, tuple(key) + (("short",) if short else ()), n

    cls.rule_category = mod.CATEGORY
    cls.sample_params = classmethod(sample_params)
    cls.tune_knob = tuple(mod.TUNE) if mod.TUNE else None
    cls.title_templates = list(mod.TITLES)
    MECHANICS[mod.NAME] = cls
    EXTRA[mod.NAME] = mod


for _m in pkgutil.iter_modules(__path__):
    if not _m.name.startswith("_"):
        _mod = importlib.import_module(f"{__name__}.{_m.name}")
        if hasattr(_mod, "NAME") and hasattr(_mod, "CLASS"):
            _adapt(_mod)
