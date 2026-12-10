"""Build the Orbit Bliss Facebook RSS feed that a Zapier Zap posts from.

Zap: RSS by Zapier "New Item in Feed" -> Facebook Pages "Create Page Video".
Each queue item whose slot_utc has passed is published in feed.xml; Zapier sees
the new item and posts it to the Orbit Bliss Page. One item = one Zapier task.

Usage: python facebook_feed/build_feed.py [--now 2026-12-10T10:00:00Z]
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from email.utils import format_datetime
from pathlib import Path
from xml.sax.saxutils import escape

HERE = Path(__file__).resolve().parent
MEDIA_BASE = "https://raw.githubusercontent.com/3ilanmer/youtube-agent-skill/claude/media-videos-2026-12-07/"
KEEP = 30  # items kept in the feed; older ones were already seen by Zapier


def parse_utc(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00")).astimezone(timezone.utc)


def build(queue: list[dict], now: datetime) -> str:
    due = sorted((q for q in queue if parse_utc(q["slot_utc"]) <= now),
                 key=lambda q: q["slot_utc"], reverse=True)[:KEEP]
    items = []
    for q in due:
        url = MEDIA_BASE + q["video"]
        items.append(
            "    <item>\n"
            f"      <title>{escape(q['title'])}</title>\n"
            f"      <link>{escape(url)}</link>\n"
            f"      <guid isPermaLink=\"false\">orbitbliss-fb-{escape(q['slot_utc'])}</guid>\n"
            f"      <pubDate>{format_datetime(parse_utc(q['slot_utc']))}</pubDate>\n"
            f"      <description>{escape(q['description'])}</description>\n"
            f"      <enclosure url=\"{escape(url)}\" type=\"video/mp4\" length=\"0\"/>\n"
            "    </item>")
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0">\n  <channel>\n'
        "    <title>Orbit Bliss Facebook queue</title>\n"
        "    <link>https://www.youtube.com/@orbitbliss</link>\n"
        "    <description>Due Orbit Bliss videos for the Facebook Page</description>\n"
        + "\n".join(items) + ("\n" if items else "")
        + "  </channel>\n</rss>\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--now", help="UTC time to build for (default: now)")
    ap.add_argument("--out", default=str(HERE / "feed.xml"))
    a = ap.parse_args()
    now = parse_utc(a.now) if a.now else datetime.now(timezone.utc)
    queue = json.loads((HERE / "queue.json").read_text(encoding="utf-8"))
    Path(a.out).write_text(build(queue, now), encoding="utf-8")


if __name__ == "__main__":
    main()
