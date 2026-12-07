"""Headless checks for shorts_factory (skipped where pycairo is not installed)."""
import os
import sys

import pytest

pytest.importorskip("cairo")
np = pytest.importorskip("numpy")

HERE = os.path.join(os.path.dirname(__file__), "..", "shorts_factory")
sys.path.insert(0, os.path.abspath(HERE))
os.environ.setdefault("SHORTS_LOG", os.devnull)

import factory  # noqa: E402
from engine import MELODIES, PALETTES, midi_freq  # noqa: E402
from extra import EXTRA  # noqa: E402


def test_extra_mechanics_are_discovered():
    assert {"cut_crush", "shape_fill", "giant_escape", "block_breaker"} <= set(EXTRA)
    for name, mod in EXTRA.items():
        assert mod.NAME == name and mod.HOOKS and len(mod.TAGS) >= 2
        assert mod.TARGET[1] <= 35


@pytest.mark.parametrize("name", sorted(EXTRA))
def test_extra_mechanic_lands_in_target_window(name):
    rng = np.random.default_rng(11)
    mech_name, pal, music, params, hook, sig = factory.sample_concept(rng, [], name)
    assert pal in PALETTES and hook
    mech = factory.make(mech_name, pal, music, params, hook, 1234)
    assert mech is not None, "length tuning failed"
    mech.render = False
    done, _ = factory.run(mech, 60)
    lo, hi = EXTRA[name].TARGET
    assert done is not None and lo - 1 <= done <= hi + 1


def test_melody_plays_one_carol_note_per_hit():
    from mechanics import RingEscape
    rng = np.random.default_rng(0)
    music = {"root": 60, "scale": [0, 2, 4, 5, 7, 9, 11], "melody": MELODIES["jingle_bells"]}
    m = RingEscape(rng, PALETTES["xmas"], music, {"rings": 3, "alternate": True, "w0": 1, "w_inc": 0,
                                                 "twist": 0, "gap_deg": 40, "ball_r": 15, "gravity": 1000,
                                                 "vmin": 900})
    for k in range(5):
        m.play(k * 0.1, None, 0.5)
    m.play(0.6, None, 0.5, "pop")  # a pop must not skip ahead in the tune
    freqs = [round(e[1], 2) for e in m.events]
    want = [round(midi_freq(72 + s), 2) for s in MELODIES["jingle_bells"][:5]]
    assert freqs[:5] == want and freqs[5] == want[4]


def test_seasonal_concepts_never_repeat():
    os.environ["SHORTS_SEASON_P"] = "1"
    rng = np.random.default_rng(3)
    hist, sigs = [], set()
    for _ in range(60):
        m, pal, music, p, hook, sig = factory.sample_concept(rng, hist)
        assert sig not in sigs
        sigs.add(sig)
        hist.append({"signature": sig, "mechanic": m, "hook": hook})
