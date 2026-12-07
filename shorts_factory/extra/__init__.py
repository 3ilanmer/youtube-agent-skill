"""Pluggable mechanics. Each module in this package defines:

    NAME   = "my_mechanic"            # id used in logs, filenames and --mechanic
    CLASS  = MyMechanic               # subclass of mechanics.Mechanic
    HOOKS  = ["... {param} ..."]      # on-screen question, str.format(**params)
    TAGS   = ["#satisfying", ...]     # 5 hashtags, first two go in the title
    TUNE   = ("knob", lo, hi) or None # param that speeds the run up when raised
    TARGET = (25.0, 33.0)             # seconds of action before the finale
    def sample(rng) -> (params: dict, key: tuple)   # key goes into the no-repeat signature

The factory discovers every module here automatically.
"""
from __future__ import annotations

import importlib
import pkgutil

EXTRA = {}
for _m in pkgutil.iter_modules(__path__):
    if _m.name.startswith("_"):
        continue
    _mod = importlib.import_module(f"{__name__}.{_m.name}")
    if hasattr(_mod, "NAME") and hasattr(_mod, "CLASS"):
        EXTRA[_mod.NAME] = _mod
