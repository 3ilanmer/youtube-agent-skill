"""Checks on shorts_factory: title rules, length windows, no repeats, determinism, tuning."""
import collections
import json
import os
import sys

import pytest

np = pytest.importorskip("numpy")
pytest.importorskip("cairo")

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "shorts_factory"))

import factory  # noqa: E402
from shapes import SHAPES, inside  # noqa: E402

RULES = factory.DEFAULT_RULES
LIVE = ["split_shape", "ring_tunnel", "giant_ball", "saw_cut", "color_war", "grow_ball"]


def test_every_template_makes_a_valid_title():
    rng = np.random.default_rng(0)
    for mech in LIVE:
        for tpl in factory.templates_for(mech, RULES) + [factory.SONG_TEMPLATE]:
            concept = {"mechanic": mech, "template": tpl, "N": 1000,
                       "params": {"shape": "tree"} if mech == "split_shape" else {}}

            class Probe:
                bounces = 157

            _, full, tags, hook = factory.make_title(concept, RULES, rng, Probe())
            factory.check_title(full, RULES)  # raises on a broken rule
            assert 2 <= len(tags) <= 3 and "{" not in full
            assert hook and not factory.EMOJI_RE.search(hook)
            if "{EMOJI_SHAPE}" in tpl:
                assert hook == "Multiplying balls inside a tree"


def test_check_title_rejects_rule_breakers():
    with pytest.raises(ValueError):
        factory.check_title("This title is far too long for the rule we follow 😳 #a #b", RULES)
    with pytest.raises(ValueError):
        factory.check_title("No emoji here #satisfying #shorts", RULES)
    with pytest.raises(ValueError):
        factory.check_title("One hashtag only 😳 #shorts", RULES)


def test_on_screen_hook_drops_emoji_and_brackets():
    hook = factory.on_screen_hook("Multiplying balls inside a 🎄 (Wait for the reveal!)")
    assert hook == "Multiplying balls inside a"
    assert factory.on_screen_hook("Can the Ball Escape All 500 Rings? 😳") == "Can the Ball Escape All 500 Rings?"


def test_length_windows_follow_rules():
    rng = np.random.default_rng(1)
    seen = collections.Counter()
    for _ in range(400):
        variant, (lo, hi) = factory.pick_length(rng, RULES)
        seen[variant] += 1
        total_hi = hi + 2.6
        assert total_hi <= RULES["length"]["hard_max_s"]
        if variant == "main":
            assert (lo + 2.0, total_hi) == tuple(RULES["length"]["target_s"])
        else:
            assert (lo + 2.0, total_hi) == tuple(RULES["length"]["allowed_short_variant_s"])
    share = RULES["length"]["mix"]["12-20s"]
    assert share - 0.1 < seen["short"] / 400 < share + 0.1


def test_short_versions_lead_and_last_15_to_20_seconds():
    assert RULES["length"]["mix"]["12-20s"] >= 0.6
    assert RULES["length"]["allowed_short_variant_s"] == [15, 20]


def test_opening_starts_close_and_settles_within_a_second():
    z = [factory.intro_zoom(i / 60) for i in range(90)]
    assert z[0] == pytest.approx(factory.INTRO_ZOOM) and z[0] > 1.2
    assert all(a >= b for a, b in zip(z, z[1:]))  # only ever pulls back
    assert z[60] == 1.0 and z[-1] == 1.0


def test_question_is_big_readable_and_clear_of_the_counters():
    import cairo
    import engine

    cr = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 1080, 1920))
    hooks = set()
    for mech in sorted(factory.MECHANICS):
        if mech in ("grow_ball", "pendulum_wave", "split_overflow", "ring_escape"):
            continue  # paused or legacy: never sampled
        rng = np.random.default_rng(len(mech))
        for _ in range(12):
            c = factory.sample_concept(rng, [], RULES, force=mech, month=12)
            hooks.add(factory.make_title(c, RULES, rng, None)[3])
    hooks.add(factory.on_screen_hook(factory.SONG_TEMPLATE))
    assert len(hooks) > 20
    for hook in hooks:
        for t in (0.0, 0.15, 1.0):
            size, lines, pop, anchor_y = factory.hook_layout(cr, hook, t)
            assert len(lines) <= 2, hook
            assert size >= (60 if len(lines) == 1 else 52), hook
            cr.select_font_face(engine.FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(size)
            widest = max(cr.text_extents(ln).x_advance for ln in lines)
            assert widest * pop <= 1060, (hook, t)  # never wider than the frame, even mid-pop
            lh = size * 1.18
            bottom = factory.HOOK_Y + lh * (len(lines) - 1) / 2 + size * 0.75
            assert bottom <= 336, (hook, size)       # no lower than the old two-line layout: counters sit below
    assert factory.on_screen_hook("Guess the song 🎵 One note per bounce") == "Guess the song. One note per bounce"


def test_paused_mechanic_is_never_picked_and_no_signature_repeats():
    rng = np.random.default_rng(2)
    history, mechs = [], collections.Counter()
    for _ in range(60):
        c = factory.sample_concept(rng, history, RULES, month=12)
        assert c["signature"] not in {h["signature"] for h in history}
        if history:
            assert c["mechanic"] != history[-1]["mechanic"]
            assert factory.category(c["mechanic"]) != factory.category(history[-1]["mechanic"])
        history.append({"signature": c["signature"], "mechanic": c["mechanic"], "title": c["template"]})
        mechs[c["mechanic"]] += 1
    assert mechs["pendulum_wave"] == 0
    assert mechs["split_shape"] >= mechs["grow_ball"]


def test_a_category_sits_out_right_after_it_was_used():
    w = factory.mech_weights(RULES, [{"mechanic": "giant_escape"}])
    assert w["giant_escape"] == 0 and w["giant_ball"] == 0
    assert w["ring_tunnel"] > 0 and w["split_shape"] > 0


def test_song_videos_take_turns_between_melody_mechanics():
    rules = dict(RULES, song={"share": 0.55})  # songs between other videos, as in production
    rng = np.random.default_rng(4)
    history, songs = [], []
    for _ in range(40):
        c = factory.sample_concept(rng, history, rules, month=12)
        if c["template"] == factory.SONG_TEMPLATE:
            if songs and songs[-1] == c["mechanic"]:
                # only when the other melody mechanic has to sit out: it was the video right
                # before (no two of a kind in a row) or its kind is at the daily limit
                other = ({"ring_tunnel", "giant_ball"} - {c["mechanic"]}).pop()
                day = history[-(factory.videos_per_day(rules) - 1):]
                shown = sum(factory.kind(h["mechanic"]) == factory.kind(other) for h in day)
                assert factory.kind(history[-1]["mechanic"]) == factory.kind(other) \
                    or shown >= factory.MAX_KIND_A_DAY, [h["mechanic"] for h in history[-5:]]
            songs.append(c["mechanic"])
        history.append({"signature": c["signature"], "mechanic": c["mechanic"], "title": c["template"]})
    assert len(songs) >= 12
    assert sum(a != b for a, b in zip(songs, songs[1:])) >= 0.75 * (len(songs) - 1), songs


SIX_SLOTS = {"utc_slots": ["06:00", "10:00", "12:00", "16:00", "18:30", "21:00"]}


def test_outside_the_song_share_a_kind_runs_once_a_day():
    # six slots a day, so the five videos before this one are "today": outside the song share
    # none of their kinds comes back (2026-12-15 first got a third giant ball this way)
    rules = dict(RULES, song={"share": 0}, posting=SIX_SLOTS)
    today = ["giant_ball", "cut_crush", "orbit_duel", "shape_fill", "marble_race"]
    history = [{"signature": f"{m}|today", "mechanic": m, "title": "t"} for m in today]
    seen = {factory.category(m) for m in today}
    for seed in range(60):
        c = factory.sample_concept(np.random.default_rng(seed), history, rules, month=12)
        assert factory.category(c["mechanic"]) not in seen, (seed, c["mechanic"])


def test_no_tune_plays_twice_in_a_day():
    rules = dict(RULES, song={"share": 1.0}, posting=SIX_SLOTS, seasonal="December: carols")
    played = ["jingle_bells", "o_christmas_tree", "silent_night"]
    history = [{"signature": f"{m}|xmas|bell|major|{tune}|short|60|1.0|stuck", "mechanic": m,
                "title": factory.SONG_TEMPLATE}
               for m, tune in zip(["giant_ball", "ring_tunnel", "giant_ball"], played)]
    history.append({"signature": "cut_crush|today", "mechanic": "cut_crush", "title": "t"})
    for seed in range(60):
        c = factory.sample_concept(np.random.default_rng(seed), history, rules, month=12)
        assert c["music"]["melody"] not in played, (seed, c["music"]["melody"])


def test_songs_skip_the_tunes_heard_yesterday():
    # 2026-12-18 first came out with the same three carols as 2026-12-17
    rules = dict(RULES, song={"share": 1.0}, posting=SIX_SLOTS, seasonal="December: carols")
    yesterday = ["jingle_bells", "silent_night", "o_christmas_tree"]
    history = []
    for i, tune in enumerate(yesterday):
        history.append({"signature": f"giant_ball|xmas|bell|major|{tune}|short|60|1.0|stuck",
                        "mechanic": "giant_ball", "title": factory.SONG_TEMPLATE})
        history.append({"signature": f"cut_crush|yesterday{i}", "mechanic": "cut_crush", "title": "t"})
    # today so far: five videos without a tune, so only "yesterday" can keep those carols out
    for m in ["orbit_duel", "shape_fill", "marble_race", "core_dive", "gear_grind"]:
        history.append({"signature": f"{m}|today", "mechanic": m, "title": "t"})
    picked = set()
    for seed in range(60):
        c = factory.sample_concept(np.random.default_rng(seed), history, rules, month=12)
        tune = c["music"]["melody"]
        assert tune not in yesterday, (seed, tune)
        picked.add(tune)
    assert len(picked) >= 3, picked  # still a choice, not a fixed rotation


def test_a_mechanic_never_repeats_its_palette_in_a_day():
    # 2026-12-18 first had two gold ring tunnels (13:00 and 00:00), plus a gold marble race
    rules = dict(RULES, song={"share": 1.0}, posting=SIX_SLOTS, seasonal="December: carols")
    today = [("gear_grind", "candy_cane"), ("ring_tunnel", "gold_snow"), ("marble_race", "gold_snow"),
             ("shape_fill", "fire"), ("giant_ball", "frost")]
    history = [{"signature": f"{m}|{pal}|bell|major|None|short|{i}", "mechanic": m, "title": "t"}
               for i, (m, pal) in enumerate(today)]
    for seed in range(40):
        c = factory.sample_concept(np.random.default_rng(seed), history, rules, month=12,
                                   force="ring_tunnel", song=True)
        assert c["palette"] == "xmas", (seed, c["palette"])  # the one winter palette not shown yet


def test_a_song_skips_a_kind_already_shown_twice_today():
    # 2026-12-15 first came out giant ball, cut, giant ball, fill, giant ball
    rules = dict(RULES, song={"share": 1.0}, posting=SIX_SLOTS, seasonal="December: carols")
    today = [("giant_ball", True), ("cut_crush", False), ("giant_ball", True),
             ("shape_fill", False), ("ring_tunnel", True)]
    history = [{"signature": f"{m}|today{i}", "mechanic": m,
                "title": factory.SONG_TEMPLATE if is_song else "t"}
               for i, (m, is_song) in enumerate(today)]
    seen = {factory.kind(m) for m, _ in today}
    for seed in range(60):
        c = factory.sample_concept(np.random.default_rng(seed), history, rules, month=12)
        assert factory.kind(c["mechanic"]) not in seen, (seed, c["mechanic"])
    # an explicit --song still gets its song
    c = factory.sample_concept(np.random.default_rng(0), history, rules, month=12, song=True)
    assert c["template"] == factory.SONG_TEMPLATE and c["mechanic"] in factory.MELODY_OK


def _day(entries):
    return [{"signature": f"{m}|{i}", "mechanic": m, "title": factory.SONG_TEMPLATE if is_song else "t"}
            for i, (m, is_song) in enumerate(entries)]


def test_a_day_a_song_behind_gets_a_song():
    # 2026-12-19 first came out with one song in six (a 0.55 share expects three or four)
    rules = dict(RULES, song={"share": 0.55}, posting=SIX_SLOTS, seasonal="December: carols")
    history = _day([("giant_ball", True), ("orbit_duel", False), ("color_war", False),
                    ("shape_fill", False), ("core_dive", False)])
    for seed in range(60):
        c = factory.sample_concept(np.random.default_rng(seed), history, rules, month=12)
        assert c["template"] == factory.SONG_TEMPLATE, (seed, c["mechanic"])


def test_a_day_a_song_ahead_skips_the_song():
    rules = dict(RULES, song={"share": 0.3}, posting=SIX_SLOTS, seasonal="December: carols")
    history = _day([("giant_ball", True), ("ring_tunnel", True), ("cut_crush", False),
                    ("giant_ball", True), ("orbit_duel", False)])
    for seed in range(60):
        c = factory.sample_concept(np.random.default_rng(seed), history, rules, month=12)
        assert c["template"] != factory.SONG_TEMPLATE, (seed, c["mechanic"])


def test_a_week_of_six_a_day_keeps_every_day_varied():
    rules = dict(RULES, song={"share": 0.55}, posting=SIX_SLOTS, seasonal="December: carols")
    rng = np.random.default_rng(11)
    history, songs = [], 0
    for _ in range(42):
        c = factory.sample_concept(rng, history, rules, month=12)
        before = history[-5:]
        kinds = collections.Counter(factory.kind(h["mechanic"]) for h in before)
        if c["template"] != factory.SONG_TEMPLATE:  # songs share their two melody mechanics
            assert kinds[factory.kind(c["mechanic"])] == 0, c["mechanic"]
        else:
            songs += 1
        assert kinds[factory.kind(c["mechanic"])] < 2, (c["mechanic"], before)
        tune = c["music"]["melody"]
        assert tune is None or tune not in {factory.melody_of(h) for h in before}, tune
        looks = {(h["mechanic"], factory.palette_of(h)) for h in before}
        assert (c["mechanic"], c["palette"]) not in looks, (c["mechanic"], c["palette"])
        history.append({"signature": c["signature"], "mechanic": c["mechanic"], "title": c["template"]})
    assert songs >= 15  # still three or four songs a day
    for d in range(1, 7):  # after the first day every day of six slots has two to four songs
        day = history[6 * d:6 * d + 6]
        assert 2 <= sum(h["title"] == factory.SONG_TEMPLATE for h in day) <= 4, d


def test_shapes_contain_their_centre():
    for name, s in SHAPES.items():
        A = s["pts"]
        B = np.roll(A, -1, 0)
        assert inside(np.array([[0.0, 0.0]]), A, B)[0], name
        assert not inside(np.array([[1.5, 1.5]]), A, B)[0], name


@pytest.mark.parametrize("mech", ["ring_tunnel", "giant_ball", "saw_cut", "split_shape"])
def test_tuned_run_lands_in_window_and_is_deterministic(mech):
    rng = np.random.default_rng(7)
    c = factory.sample_concept(rng, [], RULES, force=mech, month=12)
    if mech == "split_shape":  # keep the test quick
        c["params"]["target"] = 300
    m, seed = factory.make(c, int(rng.integers(1 << 31)), rng)
    assert m is not None
    m.render = False
    lo, hi = c["window"]
    done, _ = factory.run(m, hi + 4)
    assert lo <= done <= hi
    again, _ = factory.make(dict(c, params=dict(c["params"])), seed, rng)
    again.render = False
    done2, _ = factory.run(again, hi + 4)
    assert done2 == done


def test_rules_file_shape_is_understood(tmp_path, monkeypatch):
    rules = dict(RULES, mechanics_priority=[{"mechanic": "color_war", "weight": 1.0}])
    p = tmp_path / "rules.json"
    p.write_text(json.dumps(rules))
    monkeypatch.setattr(factory, "RULES_PATH", str(p))
    loaded = factory.load_rules()
    assert factory.mech_weights(loaded, []) == {"color_war": 1.0}


def test_next_slot_skips_taken_and_past_slots(tmp_path, monkeypatch):
    import datetime as dt
    import next_slot as ns

    monkeypatch.setattr(ns, "RULES_PATH", str(tmp_path / "none.json"))  # the 4 default slots

    now = dt.datetime(2026, 12, 8, 10, 0, tzinfo=dt.timezone.utc)
    assert ns.next_slot(str(tmp_path), now) == "2026-12-08T12:00:00Z"  # 06:00 already passed
    day = tmp_path / "2026-12-08"
    day.mkdir()
    (day / "schedule.json").write_text(json.dumps([{"slot_utc": "2026-12-08T12:00:00Z"}]))
    assert ns.next_slot(str(tmp_path), now) == "2026-12-08T16:00:00Z"
    other = tmp_path / "2026-12-09"  # a folder rendered elsewhere, no schedule.json
    other.mkdir()
    for i in range(4):
        (other / f"v{i}.mp4").write_bytes(b"")
    late = dt.datetime(2026, 12, 8, 21, 30, tzinfo=dt.timezone.utc)
    assert ns.next_slot(str(tmp_path), late) == "2026-12-10T06:00:00Z"


def test_next_slot_never_fills_past_until(tmp_path, monkeypatch):
    import datetime as dt
    import next_slot as ns

    monkeypatch.setattr(ns, "RULES_PATH", str(tmp_path / "none.json"))  # the 4 default slots

    now = dt.datetime(2026, 12, 8, 20, 7, tzinfo=dt.timezone.utc)
    assert ns.next_slot(str(tmp_path), now, until="2026-12-09") == "2026-12-08T21:00:00Z"
    for day, n in (("2026-12-08", 4), ("2026-12-09", 3)):
        (tmp_path / day).mkdir()
        rows = [{"slot_utc": f"{day}T{s}:00Z"} for s in ns.slots()[:n]]
        (tmp_path / day / "schedule.json").write_text(json.dumps(rows))
    assert ns.next_slot(str(tmp_path), now, until="2026-12-09") == "2026-12-09T21:00:00Z"
    rows.append({"slot_utc": "2026-12-09T21:00:00Z"})
    (tmp_path / "2026-12-09" / "schedule.json").write_text(json.dumps(rows))
    assert ns.next_slot(str(tmp_path), now, until="2026-12-09") is None  # tomorrow is full
    assert ns.next_slot(str(tmp_path), now) == "2026-12-10T06:00:00Z"   # no limit: keeps going


def test_six_slot_plan_fills_half_hour_slots(tmp_path, monkeypatch):
    import datetime as dt
    import next_slot as ns

    rules = tmp_path / "rules.json"
    six = ["06:00", "10:00", "12:00", "16:00", "18:30", "21:00"]
    rules.write_text(json.dumps({"posting": {"utc_slots": six}}))
    monkeypatch.setattr(ns, "RULES_PATH", str(rules))
    day = tmp_path / "shorts" / "2026-12-14"
    day.mkdir(parents=True)
    (day / "schedule.json").write_text("[]")  # its stock was pulled forward to earlier days
    now = dt.datetime(2026, 12, 14, 16, 30, tzinfo=dt.timezone.utc)
    slot = ns.next_slot(str(day.parent), now, until="2026-12-14")
    assert slot == "2026-12-14T18:30:00Z"
    meta = tmp_path / "v.json"
    meta.write_text(json.dumps({"file": "v.mp4", "title": "t", "description": "d",
                                "duration_s": 30, "mechanic": "core_race"}))
    ns.record(str(day.parent), slot, str(meta))
    rows = json.loads((day / "schedule.json").read_text())
    assert [(r["slot_utc"], r["slot_istanbul"], r["file"]) for r in rows] == [(slot, "21:30", "v.mp4")]
    assert ns.next_slot(str(day.parent), now, until="2026-12-14") == "2026-12-14T21:00:00Z"


def test_mechanic_boost_lasts_until_its_date():
    rules = dict(RULES, mechanic_boost={"mechanics": ["orbit_duel", "core_race"], "factor": 2.0,
                                        "until": "2026-12-21"})
    base = factory.mech_weights(RULES, [], today="2026-12-10")
    boosted = factory.mech_weights(rules, [], today="2026-12-21")
    for m in ("orbit_duel", "core_race"):
        assert base[m] > 0 and boosted[m] == pytest.approx(2 * base[m])
    assert {k: v for k, v in boosted.items() if k not in ("orbit_duel", "core_race")} == \
        {k: v for k, v in base.items() if k not in ("orbit_duel", "core_race")}
    assert factory.mech_weights(rules, [], today="2026-12-22") == base  # expired


def test_run_batch_renders_nothing_when_slots_through_until_are_full(tmp_path):
    import datetime as dt
    import subprocess

    today = dt.datetime.now(dt.timezone.utc).date()
    for d in (today, today + dt.timedelta(days=1)):
        (tmp_path / d.isoformat()).mkdir()
        rows = [{"slot_utc": f"{d.isoformat()}T{s}:00Z"} for s in ("06:00", "12:00", "16:00", "21:00")]
        (tmp_path / d.isoformat() / "schedule.json").write_text(json.dumps(rows))
    until = (today + dt.timedelta(days=1)).isoformat()
    env = dict(os.environ, SHORTS_ROOT=str(tmp_path), SHORTS_RULES=str(tmp_path / "none.json"))
    out = subprocess.run(["bash", os.path.join(ROOT, "shorts_factory", "run_batch.sh"), "3", until],
                         env=env, capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert f"every slot through {until} is filled" in out.stdout
    assert not list(tmp_path.glob("*/*.mp4"))


def test_plugin_mechanic_shares_its_category_weight(monkeypatch):
    from mechanics import MECHANICS, SawCut

    class Chop(SawCut):
        rule_category = "crush_cut_saw"
        tune_knob = ("cut_p", 0.05, 80.0)
        title_templates = ["Can it chop {N} times? 😳"]

        @classmethod
        def sample_params(cls, rng, window, short, winter):
            p = {"target": 64, "saw_r": 90.0, "saw_spin": 6.0, "gravity": 1200.0, "cut_p": 1.5}
            return p, (64,), 64

    monkeypatch.setitem(MECHANICS, "chop", Chop)
    w = factory.mech_weights(RULES, [])
    members = [m for m in MECHANICS if factory.category(m) == "crush_cut_saw"]
    assert "chop" in members and "saw_cut" in members
    cat_w = next(r["weight"] for r in RULES["mechanics_priority"] if r["mechanic"] == "crush_cut_saw")
    assert w["chop"] == w["saw_cut"] == pytest.approx(cat_w / len(members))
    rng = np.random.default_rng(3)
    c = factory.sample_concept(rng, [], RULES, force="chop", month=6)
    assert c["N"] == 64 and c["template"] == "Can it chop {N} times? 😳"
    m, _ = factory.make(c, 5, rng)
    assert m is not None


def test_color_war_concepts_keep_the_board_moving():
    rng = np.random.default_rng(11)
    for _ in range(3):
        c = factory.sample_concept(rng, [], RULES, force="color_war", month=6)
        m, _ = factory.make(c, 3, rng)
        m.render = False
        factory.run(m, c["window"][1] + 4)
        assert m.flips / m.grid.size >= 0.3, c["params"]


def test_color_wars_end_with_a_clear_winner():
    # wars used to balance out near 25% each (27% vs 26% twice in a week): now a captured ball
    # changes sides, and the war shown is one that a headless play-out ended with a clear winner
    war = factory.MECHANICS["color_war"]
    rng = np.random.default_rng(21)
    variants = collections.Counter()
    while min(variants["short"], variants["main"]) < 2:
        c = factory.sample_concept(rng, [], RULES, force="color_war", month=6)
        if variants[c["variant"]] >= 2:
            continue
        variants[c["variant"]] += 1
        m, _ = factory.make(c, int(rng.integers(1 << 31)), rng)
        assert c["params"]["picked"] is not None  # recorded with the video's params
        m.render = False
        factory.run(m, c["window"][1] + 4)
        # the render replays the headless war exactly, so the clear lead is still there
        assert m.lead() >= war.DECISIVE and not m.tie, c["params"]
        assert m.captures > 0, c["params"]


def test_a_ball_whose_square_is_painted_over_changes_sides():
    war = factory.MECHANICS["color_war"]
    p = {"cells": 16, "teams": 4, "balls_per_team": 1, "speed": 1000.0, "length": 13, "picked": 1}
    m = war(np.random.default_rng(0), factory.ALL_PALETTES["frost"],
            {"root": 60, "scale": factory.SCALES["major"]}, p)
    m.grid[:] = 1
    m.grid[5, 5] = 0
    row_y = m.y0 + 5.5 * m.cs
    painter = {"team": 0, "flash": 0.0, "pos": np.array([m.x0 + 6 * m.cs - m.br - 1, row_y]),
               "vel": np.array([1000.0, 0.0])}  # its right edge crosses into square (5, 6) now
    victim = {"team": 1, "flash": 0.0, "pos": np.array([m.x0 + 6.5 * m.cs, row_y]),
              "vel": np.array([60.0, 80.0])}   # stands on square (5, 6)
    bystander = {"team": 1, "flash": 0.0, "pos": np.array([m.x0 + 12.5 * m.cs, m.y0 + 12.5 * m.cs]),
                 "vel": np.array([60.0, 80.0])}
    m.balls = [painter, victim, bystander]
    m.render = False
    m.step(1.0 / (factory.FPS * m.substeps), 0.0)
    assert m.grid[5, 6] == 0
    assert victim["team"] == 0 and victim["flash"] == war.FLASH_S
    assert bystander["team"] == 1 and bystander["flash"] == 0.0
    assert m.captures == 1 and m.flips == 1


def test_song_share_makes_guess_the_song_videos():
    import copy
    rules = copy.deepcopy(RULES)
    rules["song"] = {"share": 1.0}
    rng = np.random.default_rng(7)
    history = []
    for _ in range(12):
        c = factory.sample_concept(rng, history, rules, month=12)
        assert c["mechanic"] in factory.MELODY_OK
        assert c["music"]["melody"] and c["template"] == factory.SONG_TEMPLATE
        history.append({"signature": c["signature"], "mechanic": c["mechanic"], "title": c["template"]})
    assert factory.song_share({"song": {"share": "x"}}) == 0.0
    assert factory.song_share({}) == 0.0


def test_forced_song_uses_a_carol_in_december():
    # the live rules name December in "seasonal"; the defaults leave it empty, which made this
    # test pass only while the random draws happened to land on carols
    rules = dict(RULES, seasonal="December: Christmas/winter skins")
    rng = np.random.default_rng(3)
    history = []
    for _ in range(10):
        c = factory.sample_concept(rng, history, rules, month=12, song=True)
        assert c["mechanic"] in factory.MELODY_OK and c["template"] == factory.SONG_TEMPLATE
        assert c["music"]["melody"] in factory.WINTER_MELODIES
        history.append({"signature": c["signature"], "mechanic": c["mechanic"], "title": c["template"]})
    c = factory.sample_concept(rng, [], rules, force="giant_ball", month=12, song=True)
    assert c["music"]["melody"] and c["template"] == factory.SONG_TEMPLATE
    with pytest.raises(ValueError):
        factory.sample_concept(rng, [], rules, force="saw_cut", month=12, song=True)


@pytest.mark.parametrize("day,carols,new_year", [
    ("2026-12-25", True, False), ("2026-12-26", False, False), ("2026-12-31", False, True),
    ("2027-01-01", False, True), ("2027-01-02", False, False)])
def test_carols_stop_after_christmas_day(day, carols, new_year):
    import datetime as dt
    rules = dict(RULES, seasonal="December: Christmas/winter skins")
    rng = np.random.default_rng(5)
    history, tunes, winters = [], set(), set()
    for _ in range(60):
        c = factory.sample_concept(rng, history, rules, song=True, day=dt.date.fromisoformat(day))
        tunes.add(c["music"]["melody"])
        winters.add(c["winter"])
        history.append({"signature": c["signature"], "mechanic": c["mechanic"], "title": c["template"]})
    assert bool(tunes & set(factory.WINTER_MELODIES)) == carols
    assert (True in winters) == carols
    assert ("auld_lang_syne" in tunes) == new_year


def test_melodies_are_playable_midi():
    from engine import MELODIES
    for name, notes in MELODIES.items():
        assert len(notes) >= 25, name
        assert all(48 <= n <= 84 for n in notes), name


def test_song_numbers_continue_from_the_log():
    song, other = {"title": factory.SONG_TEMPLATE + " #shorts"}, {"title": "t"}
    assert factory.next_song_no([]) == 1
    assert factory.next_song_no([song, other, song]) == 3
    # numbered songs lead, also when a rejected video's log line was removed
    assert factory.next_song_no([song, dict(song, song_no=65), other]) == 66
