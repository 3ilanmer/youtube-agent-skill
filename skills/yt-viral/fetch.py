#!/usr/bin/env python3
"""fetch.py - collect a channel's public video list into the JSON swipe.py reads.

    python3 fetch.py @somechannel @another --limit 30 > collected.json
    python3 fetch.py https://www.youtube.com/@somechannel --limit 30 -o collected.json
    python3 fetch.py @somechannel --source api      # YouTube Data API v3, needs YOUTUBE_API_KEY
    python3 fetch.py --from-ytdlp dump.json         # a `yt-dlp --flat-playlist -J` dump you made

READS PUBLIC LISTINGS ONLY. Two ways in, and neither logs in as you:
  ytdlp  runs `yt-dlp --flat-playlist -J <channel>/videos` if yt-dlp is installed (the default)
  api    the YouTube Data API v3 with an API key from YOUTUBE_API_KEY - a key, not your account.
         Costs about 3 quota units per 50 videos out of the free 10,000 a day.

Writes [{"channel", "title", "views", "url", "duration", "published"}], one per video, newest first.
Nothing here posts, comments, likes or touches an account.
"""
import json, os, re, shutil, subprocess, sys, urllib.parse, urllib.request

API = "https://www.googleapis.com/youtube/v3/"


def channel_url(ref):
    ref = ref.strip()
    if ref.startswith("http"):
        return ref.rstrip("/")
    if ref.startswith("@"):
        return "https://www.youtube.com/" + ref
    if re.match(r"^UC[\w-]{22}$", ref):
        return "https://www.youtube.com/channel/" + ref
    return "https://www.youtube.com/@" + ref


def parse_ytdlp(dump, limit=None):
    """Rows from a `yt-dlp --flat-playlist -J` dump of a channel or its /videos tab."""
    channel = dump.get("channel") or dump.get("uploader") or dump.get("title") or "?"
    channel = re.sub(r"\s*-\s*Videos$", "", channel)
    entries = dump.get("entries") or []
    # a channel root dumps its tabs as nested playlists; take the Videos tab
    if entries and entries[0].get("_type") == "playlist":
        tab = next((e for e in entries if str(e.get("title", "")).endswith("Videos")), entries[0])
        entries = tab.get("entries") or []
    rows = []
    for e in entries:
        if e.get("view_count") is None:
            continue
        vid = e.get("id")
        rows.append({"channel": channel, "title": e.get("title", ""), "views": int(e["view_count"]),
                     "url": e.get("url") or (f"https://www.youtube.com/watch?v={vid}" if vid else ""),
                     "duration": e.get("duration"), "published": e.get("upload_date")})
    return rows[:limit] if limit else rows


def via_ytdlp(ref, limit):
    exe = shutil.which("yt-dlp")
    if not exe:
        sys.exit("yt-dlp is not installed. `pip install yt-dlp`, or use --source api with YOUTUBE_API_KEY.")
    url = channel_url(ref)
    if not re.search(r"/(videos|shorts|streams)$", url):
        url += "/videos"
    cmd = [exe, "--flat-playlist", "-J", "--no-warnings"]
    if limit:
        cmd += ["--playlist-end", str(limit)]
    out = subprocess.run(cmd + [url], capture_output=True, text=True, encoding="utf-8")
    if out.returncode != 0:
        sys.exit(f"yt-dlp failed on {url}: {out.stderr.strip()[:300]}")
    return parse_ytdlp(json.loads(out.stdout), limit)


def api_get(path, key, **params):
    q = urllib.parse.urlencode({**params, "key": key})
    with urllib.request.urlopen(API + path + "?" + q, timeout=30) as r:
        return json.load(r)


def iso_seconds(d):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    if not m: return None
    dd, h, mi, s = (int(x or 0) for x in m.groups())
    return dd * 86400 + h * 3600 + mi * 60 + s


def via_api(ref, limit, key):
    ref = ref.strip()
    m = re.search(r"youtube\.com/(@[\w.-]+|channel/(UC[\w-]{22}))", ref)
    if m: ref = m.group(2) or m.group(1)
    if re.match(r"^UC[\w-]{22}$", ref):
        ch = api_get("channels", key, part="snippet,contentDetails", id=ref)
    else:
        ch = api_get("channels", key, part="snippet,contentDetails",
                     forHandle=ref if ref.startswith("@") else "@" + ref)
    if not ch.get("items"):
        sys.exit(f"no channel found for {ref}")
    item = ch["items"][0]
    name = item["snippet"]["title"]
    uploads = item["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, token = [], None
    while len(ids) < (limit or 50):
        page = api_get("playlistItems", key, part="contentDetails", playlistId=uploads,
                       maxResults=50, **({"pageToken": token} if token else {}))
        ids += [i["contentDetails"]["videoId"] for i in page.get("items", [])]
        token = page.get("nextPageToken")
        if not token: break
    ids = ids[:limit or 50]
    rows = []
    for i in range(0, len(ids), 50):
        vids = api_get("videos", key, part="snippet,statistics,contentDetails", id=",".join(ids[i:i + 50]))
        for v in vids.get("items", []):
            views = v.get("statistics", {}).get("viewCount")
            if views is None: continue   # hidden counts
            rows.append({"channel": name, "title": v["snippet"]["title"], "views": int(views),
                         "url": "https://www.youtube.com/watch?v=" + v["id"],
                         "duration": iso_seconds(v["contentDetails"].get("duration")),
                         "published": v["snippet"].get("publishedAt", "")[:10]})
    return rows


def main():
    a = sys.argv[1:]
    def opt(name, default=None):
        if name in a:
            i = a.index(name); v = a[i + 1]; del a[i:i + 2]; return v
        return default
    limit = int(opt("--limit", "30"))
    source = opt("--source", "ytdlp")
    outfile = opt("-o")
    dump = opt("--from-ytdlp")
    refs = [x for x in a if not x.startswith("-")]
    if dump:
        rows = parse_ytdlp(json.load(open(dump, encoding="utf-8")), limit)
    elif refs:
        rows = []
        key = os.environ.get("YOUTUBE_API_KEY")
        if source == "api" and not key:
            sys.exit("--source api needs YOUTUBE_API_KEY in the environment.")
        for r in refs:
            got = via_api(r, limit, key) if source == "api" else via_ytdlp(r, limit)
            if len(got) < 4:
                print(f"warning: only {len(got)} videos with public view counts for {r}; "
                      "swipe.py needs four per channel", file=sys.stderr)
            rows += got
    else:
        print(__doc__); sys.exit(1)
    text = json.dumps(rows, indent=1, ensure_ascii=False)
    if outfile:
        open(outfile, "w", encoding="utf-8").write(text + "\n")
        print(f"{len(rows)} videos from {len({r['channel'] for r in rows})} channel(s) -> {outfile}",
              file=sys.stderr)
    else:
        print(text)


if __name__ == "__main__":
    main()
