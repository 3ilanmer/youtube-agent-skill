"""Runs every tool the way a skill does - as a script, with --json - against examples/.

    python3 -m pytest tests/
"""
import json, os, re, subprocess, sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SK = os.path.join(ROOT, "skills")
EX = os.path.join(ROOT, "examples")
sys.path.insert(0, os.path.join(SK, "yt-script"))
import lang  # noqa: E402


def run(tool, *args):
    out = subprocess.run([sys.executable, os.path.join(SK, tool), *args, "--json"],
                         capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    assert out.returncode == 0, out.stderr or out.stdout
    return json.loads(out.stdout)


def ex(name): return os.path.join(EX, name)


# lang.py ---------------------------------------------------------------------------------------

@pytest.mark.parametrize("text,want", [
    ("Your first 30 seconds are why nobody finishes your videos.", "en"),
    ("İlk 30 saniyen yüzünden kimse videolarını izlemiyor.", "tr"),
    ("Bu video senin için", "tr"),
    ("I Tested 50 Thumbnails in 30 Days", "en"),
])
def test_detect(text, want):
    assert lang.detect(text) == want


def test_turkish_lowercase():
    assert lang.lower("IŞIK İZMİR", "tr") == "ışık izmir"
    assert lang.words("ŞAŞIRTICI TAKTİK", "tr") == ["şaşırtıcı", "taktik"]


# hookscore.py ----------------------------------------------------------------------------------

def test_hookscore_english_ranks_real_hook_over_channel_intro():
    rows = {r["hook"][:20]: r for r in run("yt-script/hookscore.py", ex("hooks.en.txt"))}
    assert rows["Your first 30 second"]["verdict"] > rows["Hey guys welcome bac"]["verdict"]
    assert rows["97% of the people wh"]["formula"] == "The Statistic"


def test_hookscore_turkish():
    rows = run("yt-script/hookscore.py", ex("hooks.tr.txt"))
    assert all(r["lang"] == "tr" for r in rows)
    by = {r["hook"][:12]: r for r in rows}
    intro = by["Merhaba arka"]
    assert intro["band"] == "WEAK"
    assert by["İlk 30 saniy"]["verdict"] > intro["verdict"]
    assert by["Eğer 1000 ab"]["formula"] == "The Direct Address"
    assert by["Eğer 1000 ab"]["properties"]["ADDRESS"] >= 66


# title.py --------------------------------------------------------------------------------------

def test_title_turkish_catches_hype_and_stem_duplicates():
    r = run("yt-package/title.py", "--title", "Küçük Kanallar İçin Şaşırtıcı Büyüme Taktiği",
            "--thumb", "ŞAŞIRTICI TAKTİK")[0]
    kinds = {k for k, _ in r["issues"]}
    assert r["lang"] == "tr"
    assert {"vague", "duplicate", "no-number"} <= kinds


def test_title_turkish_clean():
    r = run("yt-package/title.py", "--title", "30 Günde 1000 Aboneye Nasıl Ulaştım?",
            "--thumb", "SIFIRDAN")[0]
    assert r["issues"] == []


def test_title_shouting_in_turkish():
    rows = run("yt-package/title.py", ex("titles.tr.txt"))
    worst = rows[-1]
    assert "shouting" in {k for k, _ in worst["issues"]}


def test_title_english_ranking():
    rows = run("yt-package/title.py", ex("titles.en.txt"))
    assert rows[0]["title"].startswith("I Tested 50")
    assert rows[0]["lang"] == "en"


# deadair.py ------------------------------------------------------------------------------------

@pytest.mark.parametrize("srt,filler,repeat", [
    ("transcript.en.srt", "um", "here is what i found"),
    ("transcript.tr.srt", "ıı yani", "şimdi size küçük resim"),
])
def test_deadair(srt, filler, repeat):
    r = run("yt-edit/deadair.py", ex(srt))
    kinds = [c["kind"] for c in r["cuts"]]
    assert "DEAD" in kinds
    assert any(c["kind"] == "FILLER" and c["why"] == filler for c in r["cuts"])
    assert any(c["kind"] == "REPEAT" and repeat in c["why"] for c in r["cuts"])
    assert 0 < r["out"] < r["duration"]


# chapters.py -----------------------------------------------------------------------------------

def test_chapters_turkish_valid_and_named_in_turkish():
    r = run("yt-chapters/chapters.py", ex("transcript.tr.srt"), "--target", "4")
    assert r["valid"] and r["lang"] == "tr"
    assert r["chapters"][0]["start"] == 0
    assert all(c["seconds"] >= 10 for c in r["chapters"])
    assert "Küçük" in r["chapters"][0]["draft_title"]


def test_chapters_flags_invalid_list():
    r = run("yt-chapters/chapters.py", ex("transcript.en.srt"))
    assert r["valid"] is False   # 40 seconds cannot hold three 10-second chapters here


def test_chapters_deterministic():
    a = run("yt-chapters/chapters.py", ex("transcript.en.srt"))
    b = run("yt-chapters/chapters.py", ex("transcript.en.srt"))
    assert a == b


# retention.py ----------------------------------------------------------------------------------

def test_retention_seconds():
    r = run("yt-retention/retention.py", ex("retention.seconds.csv"))
    assert r["axis"] == "seconds"
    assert r["hook_leak"] == 30.0
    assert [c["at_seconds"] for c in r["cliffs"]] == [60.0]
    assert r["slide_per_unit"] > 0


def test_retention_ratio_export_with_header():
    r = run("yt-retention/retention.py", ex("retention.ratio.csv"), "--duration", "300")
    assert r["axis"] == "pct" and r["start"] == 100.0
    assert [c["at_seconds"] for c in r["cliffs"]] == [135.0]


def test_retention_clock_positions_are_seconds_even_under_100():
    r = run("yt-retention/retention.py", ex("retention.clock.csv"),
            "--transcript", ex("transcript.tr.srt"))
    assert r["axis"] == "seconds"
    assert r["cliffs"][0]["at_seconds"] == 40.0
    assert "İzlenme" in r["said"]["40.0"] or "izleyici" in r["said"]["40.0"]


def test_retention_hook_drops_are_not_also_cliffs():
    r = run("yt-retention/retention.py", ex("retention.seconds.csv"))
    assert all(c["from"] >= 30 for c in r["cliffs"])


# swipe.py --------------------------------------------------------------------------------------

def test_swipe_mixed_languages():
    r = run("yt-viral/swipe.py", ex("collected.json"), "--min", "2")
    top = {o["title"]: o for o in r["outliers"]}
    assert top["97% of creators quit before video 30"]["formula"] == "The Statistic"
    assert top["Neden kimse videolarını izlemiyor?"]["formula"] == "The Question"
    assert r["skipped_thin_channels"] == []


# fetch.py --------------------------------------------------------------------------------------

def fetch(*args):
    out = subprocess.run([sys.executable, os.path.join(SK, "yt-viral", "fetch.py"), *args],
                         capture_output=True, text=True, encoding="utf-8", cwd=ROOT)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


@pytest.mark.parametrize("dump", ["ytdlp.videos.json", "ytdlp.channel.json"])
def test_fetch_reads_ytdlp_dumps(dump):
    rows = fetch("--from-ytdlp", ex(dump))
    assert len(rows) == 4                       # the video with a hidden count is dropped
    assert rows[0]["channel"] == "Örnek Kanal"  # " - Videos" stripped
    assert rows[0]["url"].startswith("https://www.youtube.com/watch?v=")


def test_fetch_output_feeds_swipe(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps(fetch("--from-ytdlp", ex("ytdlp.videos.json"))), encoding="utf-8")
    r = run("yt-viral/swipe.py", str(p), "--min", "2")
    assert r["outliers"][0]["title"] == "Neden kimse videolarını izlemiyor?"


def test_fetch_helpers():
    sys.path.insert(0, os.path.join(SK, "yt-viral"))
    import fetch as f
    assert f.channel_url("@abc") == "https://www.youtube.com/@abc"
    assert f.channel_url("abc") == "https://www.youtube.com/@abc"
    assert f.iso_seconds("PT1H2M3S") == 3723
    assert f.iso_seconds("PT45S") == 45
