"""Plug-in mechanics in shorts_factory/extra/: contract, titles, length tuning."""
import os
import sys

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cairo")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "shorts_factory"))
os.environ.setdefault("SHORTS_LOG", os.devnull)

import factory  # noqa: E402
from extra import EXTRA  # noqa: E402

RULES = factory.DEFAULT_RULES
NAMES = sorted(EXTRA)


def test_plugins_are_registered_with_a_research_weight():
    assert {"cut_crush", "shape_fill", "giant_escape", "block_breaker",
            "core_dive", "core_race", "orbit_duel", "marble_race"} <= set(NAMES)
    w = factory.mech_weights(RULES, [])
    for name in NAMES:
        assert name in factory.MECHANICS
        assert w.get(name, 0) > 0, name


@pytest.mark.parametrize("name", NAMES)
def test_plugin_titles_follow_the_rules(name):
    rng = np.random.default_rng(0)
    for tpl in factory.templates_for(name, RULES):
        params, _ = EXTRA[name].sample(np.random.default_rng(1))
        concept = {"mechanic": name, "template": tpl, "N": 1991, "params": params}
        _, full, _, hook = factory.make_title(concept, RULES, rng)
        factory.check_title(full, RULES)
        assert "{" not in full and hook


@pytest.mark.parametrize("name", NAMES)
@pytest.mark.parametrize("short", [False, True])
def test_plugin_tunes_into_the_length_window(name, short):
    rng = np.random.default_rng(5 + short)
    for _ in range(50):  # draw until the sampler picks the variant under test
        c = factory.sample_concept(rng, [], RULES, force=name, month=12)
        if (c["variant"] == "short") == short:
            break
    else:
        pytest.skip("variant not drawn")
    mech, _ = factory.make(c, 1234, rng)
    assert mech is not None, f"could not tune {c['signature']}"
    mech.render = False
    done, _ = factory.run(mech, c["window"][1] + 4)
    lo, hi = c["window"]
    assert done is not None and lo <= done <= hi


def _after_the_finish(m):
    """Step a mechanic through its finale like factory.run does; the counters shown each frame."""
    from engine import FPS
    sub = m.substeps
    dt = 1.0 / (FPS * sub)
    shown, frame = [], 0
    while frame < FPS * 45:
        t0 = frame / FPS
        for s in range(sub):
            m.step(dt, t0 + s * dt)
        if m.done_t is not None:
            shown.append(list(m.left()))
            if t0 - m.done_t > m.finale_len:
                break
        frame += 1
    return shown


def test_center_counter_stays_at_zero_after_the_finish():
    # 2026-12-17: in the finale the ball slipped back out of the innermost ring and the counter
    # under "CENTER!" went back to 1 (the run below is the one that was rendered)
    from engine import ALL_PALETTES, SCALES
    from extra import core_dive
    p = {"rings": 5, "target": 5, "balls": 1, "gap": 127.4143243530585, "gravity": 1116.4965059902888,
         "vmin": 593.9719424993734, "omega": 0.9277575412563095, "alternate": True, "back_out": True,
         "theme": "xmas", "window": [13.0, 17.4], "aim": [13.8, 17.0]}
    m = factory.MECHANICS["core_dive"](np.random.default_rng(0), ALL_PALETTES["frost"],
                                       {"root": 60, "scale": SCALES["major"]}, dict(p))
    m.sim = core_dive._Sim(p, 715530845)
    m.render = False
    shown = _after_the_finish(m)
    assert shown and all(s == [0] for s in shown), sorted({s[0] for s in shown})


def test_race_counters_freeze_at_the_finish():
    rng = np.random.default_rng(3)
    c = factory.sample_concept(rng, [], RULES, force="core_race", month=12)
    m, _ = factory.make(c, 1234, rng)
    assert m is not None
    m.render = False
    shown = _after_the_finish(m)
    assert shown and all(s == shown[0] for s in shown)
    assert min(shown[0]) == 0  # the winner is in


def _string_cut_concept(rng, short):
    for _ in range(60):
        c = factory.sample_concept(rng, [], RULES, force="string_cut", month=6)
        if (c["variant"] == "short") == short:
            return c
    pytest.skip("variant not drawn")


@pytest.mark.parametrize("short", [True, False])
def test_string_cut_snaps_one_growing_layer_per_bounce_down_to_zero(short):
    from engine import FPS
    from extra import string_cut as sc
    rng = np.random.default_rng(21 + short)
    c = _string_cut_concept(rng, short)
    mech, _ = factory.make(c, 4321, rng)
    assert mech is not None
    mech.render = False
    m, L = c["params"]["mult"], c["params"]["layers"]
    assert mech.counts == [m ** k for k in range(L)]
    assert c["N"] == mech.total == (m ** L - 1) // (m - 1)   # the title quotes the whole stack
    dt = 1.0 / (FPS * mech.substeps)
    cuts, prev, t = [], 0, 0.0
    while mech.done_t is None and t < 45:
        mech.step(dt, t)
        mech.check(t)
        if mech.cut != prev:
            cuts.append(mech.cut - prev)
            prev = mech.cut
        t += dt
    assert cuts == mech.counts                      # one whole layer per bounce, each m times the last
    assert mech.total - mech.cut == 0 and mech.next == L
    assert mech.sanity.v.get("outside_wall", 0.0) == 0.0
    assert sc.WL + mech.r - 1e-6 <= mech.x <= sc.WR - mech.r + 1e-6
    lo, hi = c["window"]
    assert lo <= mech.done_t <= hi


def test_string_cut_layer_labels_stay_short():
    from extra.string_cut import compact
    assert [compact(n) for n in (1, 6561, 59049, 1594323, 387420489, 1162261467)] == \
        ["1", "6,561", "59K", "1.6M", "387M", "1.2B"]


def test_titles_with_a_formatted_count_are_preferred_like_numbered_ones():
    # "Can 1 ball cut all {N:,} strings?" is a numbered title too (numbers in titles: 1.33x)
    rng = np.random.default_rng(11)
    picks = []
    for _ in range(60):
        c = factory.sample_concept(rng, [], RULES, force="string_cut", month=6)
        if c["template"] != factory.SONG_TEMPLATE:
            picks.append("{N" in c["template"])
    assert len(picks) >= 20 and sum(picks) / len(picks) > 0.6
