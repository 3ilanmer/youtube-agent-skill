"""Physics helpers, the render quality gate, and the glitches they were written to stop."""
import math
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "shorts_factory"))

import factory  # noqa: E402
import qc  # noqa: E402
from engine import ALL_PALETTES, CX, CY, SCALES, background_surface  # noqa: E402
from mechanics import MECHANICS  # noqa: E402
from physics import collide_discs, gap_half_angle, overlap_stats, ring_contact, ring_overlap  # noqa: E402

RULES = factory.load_rules()


# ------------------------------------------------------------------ physics helpers

def test_collide_discs_separates_and_keeps_momentum():
    rng = np.random.default_rng(0)
    P = rng.uniform(0, 200, (300, 2))
    V = rng.normal(0, 300, (300, 2))
    p0 = V.sum(0).copy()
    for _ in range(40):
        collide_discs(P, V, 6.0, e=1.0, iters=2)
    assert np.allclose(V.sum(0), p0, atol=1e-6)  # equal masses: impulses cancel in pairs
    share, _ = overlap_stats(P, 6.0)
    assert share < 0.02


def test_coincident_discs_are_split():
    P = np.array([[100.0, 100.0], [100.0, 100.0]])
    V = np.zeros((2, 2))
    for _ in range(10):
        collide_discs(P, V, 5.0, e=0.0, iters=2)
    assert np.hypot(*(P[1] - P[0])) > 9.0


def test_ring_gap_posts_instead_of_an_invisible_wall():
    R, lw, cap, clear = 400.0, 12.0, 8.0, 100.0
    h = gap_half_angle(R, clear, cap)
    # a ball that fits, centred in the gap and moving out: no contact at all
    x, y, vx, vy, kind = ring_contact(CX + R, CY, 500.0, 0.0, 40.0, CX, CY, R, lw, 0.0, h, cap_r=cap)
    assert kind is None and vx == 500.0
    # a ball too big for the gap touches the posts (not the missing ring) and bounces back
    x, y, vx, vy, kind = ring_contact(CX + R - 40, CY, 500.0, 0.0, 70.0, CX, CY, R, lw, 0.0, h, cap_r=cap)
    assert kind == "cap" and vx < 0
    assert ring_overlap(x, y, 70.0, CX, CY, R, lw, 0.0, h, cap_r=cap) < 0.05
    # the solid part reflects as before
    x, y, vx, vy, kind = ring_contact(CX - R + 10, CY, -500.0, 0.0, 20.0, CX, CY, R, lw, 0.0, h, cap_r=cap)
    assert kind == "band" and vx > 0
    assert math.hypot(x - CX, y - CY) + 20.0 <= R - lw / 2 + 1e-6


def _mech(name, k):
    rng = np.random.default_rng(k)
    c = factory.sample_concept(rng, [], RULES, force=name, month=12)
    if name == "split_shape":
        c["params"]["target"] = 300
    m = MECHANICS[name](np.random.default_rng(k), ALL_PALETTES[c["palette"]],
                        {"root": 60, "scale": SCALES["major"]}, c["params"])
    m.render = False
    return m, c


@pytest.mark.parametrize("name", ["split_shape", "saw_cut", "giant_ball", "giant_escape", "core_dive", "core_race"])
def test_mechanics_stay_inside_physics_limits(name):
    for k in range(2):
        m, c = _mech(name, k)
        factory.run(m, c["window"][1] + 4, check=True)
        assert qc.physics_problems(m.sanity.as_dict()) == [], (name, k, m.sanity.as_dict())


def test_split_shape_reveal_has_no_holes():
    from shapes import inside
    m, c = _mech("split_shape", 3)
    factory.run(m, 40)
    assert m.done_t is not None
    # tiles drawn at the final radius cover the outline almost completely
    r = m.relax_r * 1.12
    ys, xs = np.mgrid[600:1500:6, 100:1000:6]
    pts = np.stack([xs.ravel(), ys.ravel()], 1).astype(float)
    pts = pts[inside(pts, m.A, m.B)]
    d = np.hypot(*(pts[:, None, :] - m.P[None, :, :]).transpose(2, 0, 1)).min(1)
    assert (d > r).mean() < 0.04


# ------------------------------------------------------------------ quality gate

def test_physics_limits_flag_glitches():
    assert qc.physics_problems({"overlap_share": 0.01, "wall_clip_px": 0.5}) == []
    probs = qc.physics_problems({"overlap_share": 0.5, "outside_wall": 3, "wall_clip_px": 9})
    assert len(probs) == 3


def _frames(n, moving=True):
    rng = np.random.default_rng(1)
    f = np.full((n, 240, 135), 10.0, np.float32)
    for i in range(n):
        x = (i * 3) % 120 if moving else 40
        f[i, 100:130, x:x + 15] = 220
    f[:, 0, :] += rng.random(135)[None]  # tiny static texture
    return f


def test_picture_checks_pass_a_clean_clip():
    assert qc.picture_problems(_frames(600), payoff_s=7.0) == []


def test_picture_checks_catch_freeze_flicker_and_abrupt_end():
    f = _frames(600)
    f[200:260] = f[199]                       # 1 s frozen mid-action
    f[400] += 60                               # one bright frame
    probs = qc.picture_problems(f, payoff_s=9.5)
    kinds = " ".join(probs)
    assert "frozen" in kinds and "flicker" in kinds and "abrupt" in kinds


def test_picture_checks_catch_an_empty_start():
    f = np.full((300, 240, 135), 10.0, np.float32)
    f[100:, 100:140, 50:90] = 220
    assert any("empty" in p for p in qc.picture_problems(f, payoff_s=2.0))


def test_background_is_dithered_and_cached():
    s1 = background_surface((0.02, 0.02, 0.05))
    assert background_surface((0.02, 0.02, 0.05)) is s1
    a = np.frombuffer(s1.get_data(), np.uint8).reshape(1920, 1080, 4)[:, :, 2].astype(int)
    row = a[1500, 100:400]
    assert len(set(row.tolist())) > 1          # dither present (no flat bands)
    assert np.abs(np.diff(row)).max() <= 3     # but only +-1 level of grain
