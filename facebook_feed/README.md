# Orbit Bliss → Facebook Page (Zapier)

Only for the **Orbit Bliss** Facebook Page. Never connect or post to any other Page.

- `queue.json`: videos for Facebook, 3 per day at 13:00, 19:00 and 21:30 Istanbul
  (10:00, 16:00, 18:30 UTC). Each item: `slot_utc`, `video` (path on the
  `claude/media-videos-2026-12-07` branch), `title`, `description`.
- `build_feed.py`: writes an RSS feed with every item whose slot has passed.
- `.github/workflows/facebook-feed.yml`: runs every 30 minutes and pushes the feed to
  the `facebook-feed` branch: https://raw.githubusercontent.com/3ilanmer/youtube-agent-skill/facebook-feed/feed.xml
- Zapier Zap (2 steps, free plan): RSS by Zapier "New Item in Feed" → Facebook Pages
  "Create Page Video" (Video = item enclosure URL, Title = item title, Description = item description).
  About 90 tasks a month at 3 per day (free plan: 100).

To add new videos: upload the mp4 to the media branch and append items to `queue.json`.
