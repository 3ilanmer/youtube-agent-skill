"""Checks on the cross-post pack: hashtag limits per platform and the posting order."""
import datetime as dt, os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "shorts_factory"))
import platforms  # noqa: E402

META = [{"id": f"x-{m}", "file": f"x-{m}.mp4", "mechanic": m, "hook": "Can it escape?",
         "title": "Can it escape? #satisfying", "description": "d", "duration_s": 30}
        for m in ("pendulum_wave", "ring_escape", "split_overflow", "color_war", "grow_ball")]


def tags(s):
    return [w for w in s.split() if w.startswith("#")]


def test_instagram_max_five_hashtags_and_tiktok_has_no_shorts_tag():
    for m in META:
        c = platforms.captions(m)
        assert len(tags(c["instagram_reels"]["caption"])) <= 5
        assert "#shorts" not in c["tiktok"]["caption"]
        assert c["youtube_shorts"]["title"] == m["title"]


def test_schedule_orders_by_priority_and_wraps_midnight():
    plan = platforms.schedule(META, dt.date(2026, 12, 8), 3)
    assert [m["mechanic"] for _, m in plan][:2] == ["split_overflow", "ring_escape"]
    assert plan[-1][1]["mechanic"] == "pendulum_wave"
    assert [w.strftime("%d %H") for w, _ in plan] == ["08 09", "08 15", "08 19", "09 00", "09 09"]
