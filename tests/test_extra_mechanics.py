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
