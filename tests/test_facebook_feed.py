import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from xml.dom.minidom import parseString

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "facebook_feed"))
import build_feed  # noqa: E402


def test_only_due_items_are_published():
    queue = json.loads((ROOT / "facebook_feed" / "queue.json").read_text(encoding="utf-8"))
    now = datetime(2026, 12, 10, 16, 5, tzinfo=timezone.utc)
    xml = build_feed.build(queue, now)
    doc = parseString(xml.encode("utf-8"))
    guids = [g.firstChild.data for g in doc.getElementsByTagName("guid")]
    assert guids == ["orbitbliss-fb-2026-12-10T16:00:00Z", "orbitbliss-fb-2026-12-10T10:00:00Z"]
    assert all(e.getAttribute("url").endswith(".mp4") for e in doc.getElementsByTagName("enclosure"))


def test_empty_before_first_slot():
    xml = build_feed.build([{"slot_utc": "2030-01-01T00:00:00Z", "video": "x.mp4",
                             "title": "t", "description": "d"}],
                           datetime(2026, 1, 1, tzinfo=timezone.utc))
    assert "<item>" not in xml
