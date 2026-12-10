import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "shorts_factory"))

import next_slot as ns  # noqa: E402


def test_record_writes_tiktok_caption_with_matching_prompt(tmp_path):
    day = tmp_path / "2026-12-14"
    day.mkdir()
    meta = tmp_path / "v.json"
    meta.write_text(json.dumps({
        "file": "v.mp4", "title": "Multiplying balls inside a 💎 (Wait for the reveal!) #satisfying #shorts",
        "hook": "Multiplying balls inside a diamond", "description": "d", "duration_s": 17.2,
        "mechanic": "split_shape", "winter": True}))
    ns.record(str(tmp_path), "2026-12-14T06:00:00Z", str(meta))
    row = json.loads((day / "schedule.json").read_text())[0]
    lines = row["tiktok_caption"].split("\n")
    assert lines[0] == "Multiplying balls inside a diamond"
    assert lines[1] == "Guess the shape before it's full 👇"
    assert lines[3] == "#satisfying #oddlysatisfying #multiplyingballs #physics #christmas"
    assert "#shorts" not in row["tiktok_caption"]


def test_song_videos_ask_for_the_song():
    cap = ns.tiktok_caption({"title": "Guess the song 🎵 One note per bounce #satisfying #shorts",
                             "mechanic": "giant_ball"})
    assert cap.split("\n")[:2] == ["Guess the song One note per bounce", "Name the song in the comments 👇"]


def test_every_current_mechanic_has_its_own_prompt():
    extra = [f[:-3] for f in os.listdir(os.path.join(ROOT, "shorts_factory", "extra"))
             if f.endswith(".py") and not f.startswith("_")]
    for mech in extra + ["ring_tunnel", "split_shape", "saw_cut", "giant_ball", "grow_ball", "color_war"]:
        assert mech in ns.ASK, mech
        cap = ns.tiktok_caption({"title": "Can it escape? 😳 #satisfying #shorts", "mechanic": mech})
        assert cap.startswith("Can it escape?\n")
