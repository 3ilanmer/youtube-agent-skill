"""Feedback loop: matching posts to videos, weight nudges, guard rails, one-time winner flag."""
import datetime as dt, json, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shorts_factory"))
import feedback  # noqa: E402

RULES = {"length": {"mix": {"25-35s": 0.7, "12-20s": 0.3}},
         "mechanics_priority": [
             {"mechanic": "split_multiply_into_shape", "weight": 0.30},
             {"mechanic": "ring_escape_big_count", "weight": 0.25},
             {"mechanic": "giant_ball_escape / stuck", "weight": 0.15},
             {"mechanic": "crush_cut_saw", "weight": 0.15},
             {"mechanic": "color_war", "weight": 0.10},
             {"mechanic": "grow_ball", "weight": 0.05},
             {"mechanic": "pendulum_wave", "weight": 0.0}]}
MECHS = ["split_shape", "ring_tunnel", "saw_cut", "giant_ball"]
VIEWS = {"split_shape": 5000, "ring_tunnel": 400, "saw_cut": 500, "giant_ball": 450}


def setup(tmp):
    shorts = tmp / "shorts"
    start = dt.datetime(2026, 12, 8, 6, tzinfo=dt.timezone.utc)
    yt, tt = [], []
    for day in range(4):
        items = []
        for i, m in enumerate(MECHS):
            slot = start + dt.timedelta(days=day, hours=[0, 6, 10, 15][i])
            title = f"Video {day} {m} 😳 #satisfying #shorts"
            items.append({"slot_utc": slot.strftime("%Y-%m-%dT%H:%M:%SZ"), "file": f"d{day}-{m}.mp4",
                          "title": title, "tiktok_caption": f"Video {day} {m}\nGuess 👇", "duration_s": 30, "mechanic": m})
            pub = slot + dt.timedelta(minutes=2)
            yt.append({"YTVV02": pub.isoformat(), "YTVV17": title.split(" #")[0], "YTVV06": VIEWS[m], "YTVV05": f"https://y/{day}{m}"})
            tt.append([pub.strftime("%Y-%m-%d %H:%M:%S"), f"https://t/{day}{m}", f"Video {day} {m}", 30, VIEWS[m] * 2])
        (shorts / f"2026-12-{8 + day:02d}").mkdir(parents=True)
        (shorts / f"2026-12-{8 + day:02d}" / "schedule.json").write_text(json.dumps(items))
    rules = tmp / "rules.json"
    rules.write_text(json.dumps(RULES))
    return shorts, rules, {"rows": yt}, {"rows": tt}


def test_winner_mechanic_gains_weight_and_is_flagged_once(tmp_path):
    shorts, rules, yt, tt = setup(tmp_path)
    now = dt.datetime(2026, 12, 14, 20, tzinfo=dt.timezone.utc)
    f, report = feedback.run(yt, tt, str(shorts), str(rules), str(tmp_path / "fb"), now)
    assert f["matched"] == {"youtube": 16, "tiktok": 16, "instagram": 0}
    assert f["mature_videos"] == 16
    new = {r["mechanic"]: r["weight"] for r in json.loads(rules.read_text())["mechanics_priority"]}
    assert new["split_multiply_into_shape"] > 0.30
    assert new["split_multiply_into_shape"] <= round(0.30 * 1.3 * 1.2, 3)  # capped step
    assert new["pendulum_wave"] == 0.0  # paused stays paused
    assert new["grow_ball"] >= feedback.FLOOR - 1e-9  # untested keeps a floor
    assert abs(sum(new.values()) - 1.0) < 0.01
    assert f["promotion_candidate"]["mechanic"] == "split_shape"
    assert f["meaningful"]
    f2, _ = feedback.run(yt, tt, str(shorts), str(rules), str(tmp_path / "fb"), now)
    assert f2["promotion_candidate"] is None


def test_young_videos_change_nothing(tmp_path):
    shorts, rules, yt, tt = setup(tmp_path)
    now = dt.datetime(2026, 12, 8, 20, tzinfo=dt.timezone.utc)
    f, _ = feedback.run(yt, tt, str(shorts), str(rules), str(tmp_path / "fb"), now, dry_run=True)
    assert f["mature_videos"] == 0 and f["changes"] == [] and not f["meaningful"]


def test_empty_metricool_rows(tmp_path):
    shorts, rules, _, _ = setup(tmp_path)
    f, _ = feedback.run({"rows": []}, {"rows": []}, str(shorts), str(rules), str(tmp_path / "fb"),
                        dt.datetime(2026, 12, 20, tzinfo=dt.timezone.utc), dry_run=True)
    assert f["matched"] == {"youtube": 0, "tiktok": 0, "instagram": 0} and not f["meaningful"]


def test_late_post_with_repeated_title_matches_nearest_day(tmp_path):
    shorts = tmp_path / "shorts"
    for day, slot in ((8, "2026-12-08T06:00:00Z"), (12, "2026-12-12T06:00:00Z")):
        (shorts / f"2026-12-{day}").mkdir(parents=True)
        (shorts / f"2026-12-{day}" / "schedule.json").write_text(json.dumps([
            {"slot_utc": slot, "file": f"d{day}-split_shape.mp4", "mechanic": "split_shape",
             "title": "1 ball became 1000 😳 #satisfying #shorts", "duration_s": 26}]))
    posts = feedback.rows({"rows": [{"published": "2026-12-08T08:31:23Z",
                                     "text": "1 ball became 1000 😳 #satisfying #shorts", "views": 1213}]},
                          feedback.YT_FIELDS)
    m = feedback.match(posts, feedback.catalog(str(shorts)), "title")
    assert list(m) == ["d8-split_shape"]


def test_metricool_compact_timestamp():
    t = feedback.when("20261208060207")
    assert t == dt.datetime(2026, 12, 8, 6, 2, 7, tzinfo=dt.timezone.utc)


def test_plugin_mechanics_map_to_their_research_category():
    # core_race and core_dive share "spiral_reach_center", orbit_duel is "pick_a_side_battle":
    # without this their feedback lands in a bucket no mechanics_priority row is named after.
    extra = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shorts_factory", "extra")
    names = [f[:-3] for f in os.listdir(extra) if f.endswith(".py") and not f.startswith("_")]
    for name in names:
        assert name in feedback.CATEGORY, name
    assert feedback.CATEGORY["core_race"] == "spiral_reach_center"
    assert feedback.CATEGORY["orbit_duel"] == "pick_a_side_battle"


def test_instagram_rows_count_toward_the_score(tmp_path):
    shorts, rules, yt, tt = setup(tmp_path)
    now = dt.datetime(2026, 12, 14, 20, tzinfo=dt.timezone.utc)
    ig = {"rows": []}
    for day in range(4):
        for i, m in enumerate(MECHS):
            pub = dt.datetime(2026, 12, 8 + day, 6, 3, tzinfo=dt.timezone.utc) + dt.timedelta(hours=[0, 6, 10, 15][i])
            # Instagram flips the YouTube/TikTok picture: giant_ball is the hit there
            ig["rows"].append({"published": pub.isoformat(), "text": f"Video {day} {m}\n\nGuess 👇\n\n#reels",
                               "views": 50000 if m == "giant_ball" else 800, "averageTimeWatched": 11.3})
    f, _ = feedback.run(yt, tt, str(shorts), str(rules), str(tmp_path / "fb"), now, ig_raw=ig)
    assert f["matched"]["instagram"] == 16
    no_ig, _ = feedback.run(yt, tt, str(shorts), str(rules), str(tmp_path / "fb2"), now, dry_run=True)
    lift = lambda g: g["giant_ball_escape / stuck"]["lift"]  # noqa: E731
    assert lift(f["by_category"]) > lift(no_ig["by_category"])


def test_file_key_beats_publish_time(tmp_path):
    shorts = tmp_path / "shorts"
    (shorts / "2026-12-12").mkdir(parents=True)
    (shorts / "2026-12-12" / "schedule.json").write_text(json.dumps([
        {"slot_utc": "2026-12-12T06:00:00Z", "file": "a-split_shape.mp4", "mechanic": "split_shape", "title": "A", "duration_s": 26},
        {"slot_utc": "2026-12-12T12:00:00Z", "file": "b-ring_tunnel.mp4", "mechanic": "ring_tunnel", "title": "B", "duration_s": 30}]))
    posts = feedback.rows({"rows": [{"published": "2026-12-12T06:01:00Z", "text": "swapped song", "views": 10,
                                     "file": "2026-12-12/b-ring_tunnel.mp4"}]}, feedback.YT_FIELDS)
    assert list(feedback.match(posts, feedback.catalog(str(shorts)), "title")) == ["b-ring_tunnel"]


def test_short_share_stays_inside_the_rule_bounds():
    rules = json.loads(json.dumps(RULES))
    rules["length"].update({"mix": {"25-35s": 0.3, "12-20s": 0.7}, "short_share_bounds": [0.5, 0.85]})
    n = feedback.MIN_N * 5
    worse = {"12-20s": {"n": n, "lift": 0.2}, "25-35s": {"n": n, "lift": 2.0}}
    for _ in range(12):
        feedback.update_rules(rules, {}, worse)
    assert rules["length"]["mix"]["12-20s"] == 0.5   # Enes wants short versions first: never below half
    better = {"12-20s": {"n": n, "lift": 3.0}, "25-35s": {"n": n, "lift": 0.5}}
    for _ in range(12):
        feedback.update_rules(rules, {}, better)
    assert rules["length"]["mix"]["12-20s"] == 0.85


def test_cap_shares_moves_excess_to_others():
    cap_shares = feedback.cap_shares
    w = cap_shares({"a": 0.6, "b": 0.3, "c": 0.1}, 1.0, 0.4)
    assert abs(w["a"] - 0.4) < 1e-9
    assert abs(sum(w.values()) - 1.0) < 1e-9
    assert w["b"] > 0.3 and w["c"] > 0.1 and w["b"] <= 0.4 + 1e-9
    assert cap_shares({"a": 0.6, "b": 0.4}, 1.0, None) == {"a": 0.6, "b": 0.4}
