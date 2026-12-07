#!/usr/bin/env python3
"""retention.py - read a YouTube Studio audience-retention export and find the leaks.

    python3 retention.py retention.csv
    python3 retention.py retention.csv --transcript transcript.srt   # names what was said at each drop
    python3 retention.py retention.csv --json
    python3 retention.py retention.csv --axis seconds   # when the file does not say and the video is
                                                        # under 100 seconds long

Get the file from Studio: Analytics -> a video -> Engagement -> the audience-retention chart ->
the download icon -> "Audience retention". Two columns, a position (percent or seconds) and a
percentage still watching.

It reports three things, because they are three different problems with three different fixes:
  HOOK LEAK    what you lost in the first 30 seconds
  CLIFFS       single steep drops - a specific moment people left at
  SLIDE        the steady bleed rate across the flat middle

With --transcript it prints what you were saying at each cliff, which is the only version of this
report you can act on without scrubbing the video yourself.
"""
import csv, json, os, re, sys

def cell(c):
    """A number out of one CSV cell: '45.2%', '1,234', '0:30' and '1:02:03' all parse."""
    c = c.strip().replace("%", "")
    if re.match(r"^\d+(:\d{1,2}){1,2}(\.\d+)?$", c):
        parts = [float(p) for p in c.split(":")]
        return sum(p * 60 ** i for i, p in enumerate(reversed(parts))), True
    c = c.replace(",", "") if re.match(r"^-?[\d,]+(\.\d+)?$", c) else c.replace(",", ".")
    try: return float(c), False
    except ValueError: return None, False

def load_csv(path):
    """Rows of (position, retention) plus what the header and cells say the axis is:
    'seconds', 'pct' or None when nothing says."""
    rows, axis, header = [], None, []
    with open(path, newline="", encoding="utf-8-sig", errors="replace") as fh:
        for r in csv.reader(fh):
            parsed = [cell(c) for c in r]
            vals = [(v, clock) for v, clock in parsed if v is not None]
            if len(vals) >= 2:
                rows.append((vals[0][0], vals[1][0]))
                if vals[0][1]: axis = "seconds"
            elif not rows and r:
                header = [h.strip().lower() for h in r]
    first = header[0] if header else ""
    if axis is None and first:
        if re.search(r"second|saniye|time|zaman|\(s\)", first): axis = "seconds"
        elif re.search(r"%|percent|yüzde|position|konum|ratio|oran", first): axis = "pct"
    return rows, axis

def normalise(rows, axis):
    """Studio exports positions and retention either as 0-100 or as 0-1 ratios. Bring both to 0-100
    so the thresholds below mean the same thing for every file."""
    xs = [r[0] for r in rows]; ys = [r[1] for r in rows]
    if axis != "seconds" and max(xs) <= 1.0001:
        xs = [x * 100 for x in xs]; axis = "pct"
    if max(ys) <= 3.0:          # relative or ratio retention: 1.0 means 100%
        ys = [y * 100 for y in ys]
    return list(zip(xs, ys)), axis

def main():
    a = sys.argv[1:]
    as_json = "--json" in a; a = [x for x in a if x != "--json"]
    tr = a[a.index("--transcript") + 1] if "--transcript" in a else None
    forced = a[a.index("--axis") + 1] if "--axis" in a else None
    dur = float(a[a.index("--duration") + 1]) if "--duration" in a else None
    skip = {tr, forced, str(dur) if dur else None}
    files = [x for x in a if not x.startswith("--") and x not in skip and os.path.exists(x)]
    if not files: print(__doc__); sys.exit(1)
    rows, axis = load_csv(files[0])
    if len(rows) < 8: print("could not read at least 8 data points from that csv"); sys.exit(1)
    rows, axis = normalise(rows, forced or axis)
    xs = [r[0] for r in rows]; ys = [r[1] for r in rows]
    if axis is None:
        # Nothing in the file says. A 0-100 axis that ends at ~100 is a percentage; anything that
        # runs past 100 is seconds. A short video in seconds needs --axis seconds.
        axis = "pct" if max(xs) <= 100.5 else "seconds"
    pct_axis = axis == "pct"
    def at(x): return (x / 100.0 * dur) if (pct_axis and dur) else x
    start = ys[0] or 100.0
    # HOOK: the first 30 seconds, or the first 10% when the axis is a percentage and we have no duration
    cutoff = 30.0 if not pct_axis else (30.0 / dur * 100 if dur else 10.0)
    hook_end = min((y for x, y in rows if x <= cutoff), default=start)
    hook_leak = start - hook_end
    drops = []
    for i in range(1, len(rows)):
        d = ys[i - 1] - ys[i]
        span = xs[i] - xs[i - 1] or 1
        drops.append((d / span, xs[i - 1], xs[i], d))
    drops.sort(reverse=True)
    # The opening is the hook leak's job. Counting its drops as cliffs too reported the same loss
    # twice and pushed the real mid-video cliffs off the list.
    body = [d for d in drops if d[1] >= cutoff]
    # A cliff is a drop clearly steeper than the video's own typical drop, not just any loss: on a
    # steady bleed every step loses something, and calling each one a cliff leaves no slide.
    rates = sorted(r for r, _, _, _ in body)
    typical = rates[len(rates) // 2] if rates else 0
    cliffs = [{"from": round(a1, 2), "to": round(b1, 2), "lost": round(d, 2),
               "at_seconds": round(at(a1), 1) if (not pct_axis or dur) else None}
              for r, a1, b1, d in body[:5] if d > 0.8 and r > 2 * max(typical, 0.01)]
    cliff_starts = {c["from"] for c in cliffs}
    # The slide is the steady bleed, so it leaves the cliffs out
    mid = [r for r, x0, _, _ in body if round(x0, 2) not in cliff_starts]
    slide = sum(mid) / len(mid) if mid else 0
    said = {}
    if tr and os.path.exists(tr):
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "yt-edit"))
        from deadair import load as load_cues
        cues = load_cues(tr)
        for c in cliffs:
            if c["at_seconds"] is None: continue
            t = c["at_seconds"]
            near = [q[2] for q in cues if q[0] <= t + 4 and q[1] >= t - 4]
            said[str(c["from"])] = " ".join(near)[:140]
    out = {"points": len(rows), "axis": axis, "start": start, "hook_leak": round(hook_leak, 2),
           "end": ys[-1], "cliffs": cliffs, "slide_per_unit": round(slide, 3), "said": said}
    if as_json: print(json.dumps(out, indent=1)); return
    print(f"\n  {files[0]}   {len(rows)} points   {ys[0]:.1f}% -> {ys[-1]:.1f}%\n")
    verdict = "healthy" if hook_leak < 25 else "leaking" if hook_leak < 40 else "severe"
    print(f"  HOOK LEAK   {hook_leak:.1f}% lost in the opening   [{verdict}]")
    print(f"              under 25 is healthy for this length. Fix the first line before anything else.\n")
    print("  CLIFFS      the moments people actually left")
    for c in cliffs:
        where = f"{c['at_seconds']:.0f}s" if c["at_seconds"] is not None else f"{c['from']}"
        print(f"    -{c['lost']:5.1f}%  at {where:>8}" + (f"   \"{said.get(str(c['from']),'')}\"" if said else ""))
    if not cliffs: print("    none steeper than 0.8% - the loss is all slide, not moments")
    unit = "second" if not pct_axis else "% of the video"
    print(f"\n  SLIDE       {slide:.3f}% lost per {unit} across the middle, cliffs left out")
    print( "              a flat slide is pacing, not content. Cut the middle, do not rewrite it.\n")

if __name__ == "__main__":
    main()
