"""Daily feedback loop: learn from our own Shorts and nudge production_rules.json toward what works.

    python feedback.py --yt yt_rows.json --tt tt_rows.json [--ig ig_rows.json] \
        [--shorts /mnt/project-files/shorts] [--rules /mnt/project-files/research/production_rules.json] \
        [--state /mnt/project-files/shorts/feedback] [--now 2026-12-10T20:00:00Z] [--dry-run]

Inputs are the raw `rows` from Metricool analytics (getAnalyticsDataByMetrics) for the Orbit Bliss
YouTube channel ("all videos" connector, YTVV*) and TikTok account (posts connector, TKPO*). Rows can
be dicts keyed by field id (YTVV06) or metric name (views), or lists in the order of YT_FIELDS /
TT_FIELDS below. Instagram Reels (--ig, optional) take dict rows with the canonical keys
(published, url, text, views, likes, comments, shares, avg_watch_s), e.g. built from Buffer's
per-post metrics. Each post is matched to one of our videos through the schedule.json files the
factory writes (publish time within 45 min of the slot, else the title / caption text).

What it does:
  * scores each video that is at least MATURE_H hours old: views / median views on that platform,
    averaged (in log space) over YouTube, TikTok and, when given, Instagram;
  * per research category (mechanic), length band, Istanbul slot and title template: lift = geometric
    mean of the scores;
  * moves mechanics_priority weights by lift ** (n / (n + PRIOR_N)), at most +-MAX_STEP per run, only
    for categories with at least MIN_N mature videos; paused categories (weight 0) stay paused and
    active ones never drop below FLOOR, so every mechanic keeps getting tested;
  * moves length.mix the same way (12-20s share kept within length.short_share_bounds, default 15-60%);
  * flags the first clear winner (score >= WIN_SCORE and >= WIN_VIEWS views) as a paid-promotion
    candidate, once. Nothing is spent or published.

Writes the new rules (with a dated backup and history line), report.md and findings.json in --state.
findings.json["meaningful"] says whether the day is worth a message. Standard library only.
"""
import argparse, datetime as dt, glob, json, math, os, re, shutil, statistics

MATURE_H = 48
MIN_N = 3
PRIOR_N = 4
MAX_STEP = 0.30
FLOOR = 0.05
WIN_SCORE = 3.0
WIN_VIEWS = 1000
MATCH_MIN = 45

YT_FIELDS = ["YTVV02", "YTVV05", "YTVV17", "YTVV06", "YTVV08", "YTVV09", "YTVV11", "YTVV12"]
IG_FIELDS = []  # Instagram rows must be dicts (see the module docstring)
TT_FIELDS = ["TKPO02", "TKPO03", "TKPO05", "TKPO06", "TKPO07", "TKPO08", "TKPO09", "TKPO10",
             "TKPO13", "TKPO15"]
ALIASES = {  # canonical -> keys accepted in a dict row
    "published": ["YTVV02", "TKPO02", "publishedAt", "created", "published"],
    "url": ["YTVV05", "TKPO03", "watchUrl", "shareurl", "url"],
    "text": ["YTVV17", "TKPO05", "title", "description", "text"],
    "views": ["YTVV06", "TKPO07", "views"],
    "likes": ["YTVV09", "TKPO08", "likes"],
    "comments": ["YTVV11", "TKPO09", "comments"],
    "shares": ["YTVV12", "TKPO10", "shares"],
    "avg_watch_s": ["YTVV08", "TKPO15", "averageViewDuration", "averageTimeWatched", "avg_watch_s"],
    "full_watch_rate": ["TKPO13", "fullVideoWatchedRate"],
}

# research category for each factory mechanic (mirrors factory.RULE_MECH; plug-ins say rule_category)
CATEGORY = {
    "split_shape": "split_multiply_into_shape",
    "ring_tunnel": "ring_escape_big_count",
    "giant_ball": "giant_ball_escape / stuck",
    "saw_cut": "crush_cut_saw",
    "color_war": "color_war",
    "grow_ball": "grow_ball",
    "pendulum_wave": "pendulum_wave",
}


def plugin_categories(extra_dir=os.path.join(os.path.dirname(os.path.abspath(__file__)), "extra")):
    """Plug-in mechanics declare CATEGORY = "..." in extra/<name>.py. Read it as text, so this
    stays standard-library only and a new plug-in is learned without touching this file."""
    out = {}
    for path in glob.glob(os.path.join(extra_dir, "*.py")):
        name = os.path.basename(path)[:-3]
        if name.startswith("_"):
            continue
        try:
            m = re.search(r"""^CATEGORY\s*=\s*["']([^"']+)["']""", open(path, encoding="utf-8").read(), re.M)
        except OSError:
            continue
        if m:
            out[name] = m.group(1)
    return out


CATEGORY.update(plugin_categories())


# ---------- parsing ----------

def num(v):
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", "")
    m = re.match(r"^(\d+):(\d+)(?::(\d+))?$", s)  # 0:23 or 0:00:23 durations
    if m:
        a, b, c = m.groups()
        return float(int(a) * 3600 + int(b) * 60 + int(c)) if c else float(int(a) * 60 + int(b))
    try:
        return float(s.rstrip("%"))
    except ValueError:
        return None


def when(v):
    if v in (None, ""):
        return None
    if isinstance(v, (int, float)):
        return dt.datetime.fromtimestamp(v / 1000 if v > 1e11 else v, dt.timezone.utc)
    s = str(v).strip()
    if re.fullmatch(r"\d{14}", s):  # Metricool compact form 20261208060207 (UTC)
        return dt.datetime.strptime(s, "%Y%m%d%H%M%S").replace(tzinfo=dt.timezone.utc)
    s = s.replace("Z", "+00:00").replace(" ", "T", 1)
    try:
        t = dt.datetime.fromisoformat(s)
    except ValueError:
        return None
    return t if t.tzinfo else t.replace(tzinfo=dt.timezone.utc)


def rows(raw, fields):
    if isinstance(raw, dict):
        raw = raw.get("rows", raw.get("data", []))
    out = []
    for r in raw or []:
        if isinstance(r, (list, tuple)):
            r = dict(zip(fields, r))
        rec = {}
        for canon, keys in ALIASES.items():
            rec[canon] = next((r[k] for k in keys if k in r and r[k] not in (None, "")), None)
        rec["published"] = when(rec["published"])
        for k in ("views", "likes", "comments", "shares", "avg_watch_s", "full_watch_rate"):
            rec[k] = num(rec[k])
        rec["text"] = str(rec["text"] or "")
        f = r.get("file")  # exact video from buffer_scheduled.jsonl, when the export knows it
        rec["file"] = os.path.basename(str(f)).rsplit(".", 1)[0] if f else None
        if rec["views"] is not None:
            out.append(rec)
    return out


def norm(s):
    s = re.sub(r"#\w+", " ", s.lower())
    return " ".join(re.findall(r"[a-z0-9]+", s))


def catalog(shorts_dir):
    """Every scheduled video: slot, mechanic, length, title, caption."""
    vids = {}
    for path in sorted(glob.glob(os.path.join(shorts_dir, "*", "schedule.json"))):
        try:
            items = json.load(open(path, encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for it in items:
            slot = when(it.get("slot_utc"))
            if not slot or not it.get("file"):
                continue
            vid = it["file"].rsplit(".", 1)[0]
            vids[vid] = {
                "id": vid, "slot": slot, "mechanic": it.get("mechanic") or vid.split("-")[-1],
                "duration_s": float(it.get("duration_s") or 0), "title": it.get("title", ""),
                "caption": it.get("tiktok_caption", ""),
            }
    return list(vids.values())


def match(posts, vids, field):
    """post -> video: nearest slot within MATCH_MIN minutes, else exact title/caption prefix."""
    out, taken = {}, set()
    for p in posts:
        best = None
        if p.get("file"):
            best = next((v for v in vids if v["id"] == p["file"] and v["id"] not in taken), None)
        if best is None and p["published"]:
            near = [(abs((v["slot"] - p["published"]).total_seconds()), v) for v in vids if v["id"] not in taken]
            near = [x for x in near if x[0] <= MATCH_MIN * 60]
            if near:
                best = min(near, key=lambda x: x[0])[1]
        if best is None and p["text"]:
            t = norm(p["text"])
            cands = [v for v in vids if v["id"] not in taken and norm(v[field]) and
                     (t.startswith(norm(v[field])[:40]) or norm(v[field]).startswith(t[:40]))]
            exact = [v for v in cands if norm(v[field]) == t]
            cands = exact or cands
            if len(cands) > 1 and p["published"]:  # same title on several days: nearest slot wins
                cands = [min(cands, key=lambda v: abs((v["slot"] - p["published"]).total_seconds()))]
            if len(cands) == 1:
                best = cands[0]
        if best is not None:
            taken.add(best["id"])
            out[best["id"]] = p
    return out


# ---------- scoring ----------

def gmean(xs):
    return math.exp(sum(math.log(max(x, 1e-3)) for x in xs) / len(xs)) if xs else None


def score(vids, yt, tt, now, ig=None):
    mature = [v for v in vids if (now - v["slot"]).total_seconds() >= MATURE_H * 3600]
    per = {}
    for name, m in (("youtube", yt), ("tiktok", tt), ("instagram", ig or {})):
        got = [(v, m[v["id"]]) for v in mature if v["id"] in m]
        if not got:
            continue
        med = statistics.median(p["views"] for _, p in got) or 1.0
        for v, p in got:
            d = per.setdefault(v["id"], {"video": v, "views": {}, "scores": {}, "posts": {}})
            d["views"][name] = p["views"]
            d["scores"][name] = max(p["views"], 1.0) / max(med, 1.0)
            d["posts"][name] = p
    for d in per.values():
        d["score"] = gmean(list(d["scores"].values()))
    return per


def band(v):
    return "12-20s" if v["duration_s"] and v["duration_s"] <= 22 else "25-35s"


def slot_label(v):
    return (v["slot"] + dt.timedelta(hours=3)).strftime("%H:%M")


def template(v):
    t = re.sub(r"#\w+", "", v["title"]).strip()
    return re.sub(r"\d[\d,]*", "{N}", t)


def group(scored, key):
    g = {}
    for d in scored.values():
        g.setdefault(key(d["video"]), []).append(d["score"])
    return {k: {"n": len(s), "lift": round(gmean(s), 3)} for k, s in g.items()}


def step(lift, n):
    f = lift ** (n / (n + PRIOR_N))
    return min(1 + MAX_STEP, max(1 - MAX_STEP, f))


def cap_shares(w, total, cap):
    """Keep any one mechanic at or below cap * total; the excess goes to the
    others in proportion to their weight, so one winner can't crowd out the rest."""
    if not cap or len(w) * cap < 1:
        return w
    w = dict(w)
    for _ in range(len(w)):
        hi = {k for k, v in w.items() if v > cap * total + 1e-9}
        if not hi:
            break
        extra = sum(w[k] - cap * total for k in hi)
        for k in hi:
            w[k] = cap * total
        rest = {k: v for k, v in w.items() if v < cap * total - 1e-9}
        rs = sum(rest.values()) or 1.0
        for k, v in rest.items():
            w[k] = v + extra * v / rs
    return w


def update_rules(rules, by_cat, by_band):
    changes = []
    pri = rules["mechanics_priority"]
    active = [r for r in pri if float(r.get("weight", 0)) > 0]
    total = sum(float(r["weight"]) for r in active)
    new = {}
    for r in active:
        st = by_cat.get(r["mechanic"])
        f = step(st["lift"], st["n"]) if st and st["n"] >= MIN_N else 1.0
        new[r["mechanic"]] = float(r["weight"]) * f
    s = sum(new.values()) or 1.0
    new = {k: max(FLOOR, w * total / s) for k, w in new.items()}
    s = sum(new.values())
    new = {k: w * total / s for k, w in new.items()}
    new = cap_shares(new, total, rules.get("feedback", {}).get("max_mechanic_share"))
    new = {k: round(w, 3) for k, w in new.items()}
    for r in active:
        old = float(r["weight"])
        if abs(new[r["mechanic"]] - old) >= 0.005:
            changes.append({"what": r["mechanic"], "from": old, "to": new[r["mechanic"]]})
            r["weight"] = new[r["mechanic"]]
    mix = rules.setdefault("length", {}).setdefault("mix", {"25-35s": 0.7, "12-20s": 0.3})
    a, b = by_band.get("12-20s"), by_band.get("25-35s")
    if a and b and a["n"] >= MIN_N and b["n"] >= MIN_N:
        rel = step(a["lift"] / b["lift"], min(a["n"], b["n"]))
        old = float(mix.get("12-20s", 0.3))
        lo_b, hi_b = rules["length"].get("short_share_bounds", [0.15, 0.6])
        short = round(min(hi_b, max(lo_b, old * rel)), 2)
        if abs(short - old) >= 0.01:
            changes.append({"what": "length 12-20s share", "from": old, "to": short})
            mix["12-20s"], mix["25-35s"] = short, round(1 - short, 2)
    return changes


# ---------- main ----------

def run(yt_raw, tt_raw, shorts_dir, rules_path, state_dir, now, dry_run=False, ig_raw=None):
    vids = catalog(shorts_dir)
    yt = match(rows(yt_raw, YT_FIELDS), vids, "title")
    tt = match(rows(tt_raw, TT_FIELDS), vids, "caption")
    ig = match(rows(ig_raw, IG_FIELDS), vids, "caption") if ig_raw else {}
    scored = score(vids, yt, tt, now, ig)
    rules = json.load(open(rules_path, encoding="utf-8"))
    by_cat = group(scored, lambda v: CATEGORY.get(v["mechanic"], v["mechanic"]))
    by_band = group(scored, band)
    by_slot = group(scored, slot_label)
    by_tpl = group(scored, template)
    changes = update_rules(rules, by_cat, by_band)

    os.makedirs(state_dir, exist_ok=True)
    state_path = os.path.join(state_dir, "state.json")
    state = json.load(open(state_path)) if os.path.exists(state_path) else {}
    winner = None
    if not state.get("promotion_candidate"):
        best = sorted(scored.values(), key=lambda d: -d["score"])
        for d in best:
            if d["score"] >= WIN_SCORE and max(d["views"].values()) >= WIN_VIEWS:
                winner = {"id": d["video"]["id"], "mechanic": d["video"]["mechanic"],
                          "title": d["video"]["title"], "views": d["views"],
                          "score": round(d["score"], 2),
                          "urls": {k: p.get("url") for k, p in d["posts"].items()}}
                state["promotion_candidate"] = winner
                break

    rules.setdefault("feedback", {})
    rules["feedback"].update({
        "updated": now.strftime("%Y-%m-%d"), "mature_videos": len(scored),
        "by_category": by_cat, "by_length": by_band, "by_slot_istanbul": by_slot,
    })
    first_data = bool(scored) and not state.get("had_data")
    state["had_data"] = state.get("had_data") or bool(scored)
    meaningful = bool(winner) or first_data or any(
        abs(c["to"] - c["from"]) >= 0.03 for c in changes)

    findings = {
        "date": now.strftime("%Y-%m-%d"), "matched": {"youtube": len(yt), "tiktok": len(tt), "instagram": len(ig)},
        "mature_videos": len(scored), "changes": changes, "promotion_candidate": winner,
        "meaningful": meaningful, "by_category": by_cat, "by_length": by_band,
        "by_slot_istanbul": by_slot, "by_title_template": by_tpl,
    }
    lines = [f"# Orbit Bliss feedback {findings['date']}", "",
             f"Matched posts: YouTube {len(yt)}, TikTok {len(tt)}, Instagram {len(ig)}. Mature (>= {MATURE_H}h): {len(scored)}.", ""]
    for name, g in (("Mechanic", by_cat), ("Length", by_band), ("Slot (Istanbul)", by_slot),
                    ("Title template", by_tpl)):
        if g:
            lines += [f"## {name}", "", "| | n | lift |", "|---|---|---|"]
            lines += [f"| {k} | {v['n']} | {v['lift']}x |" for k, v in sorted(g.items(), key=lambda x: -x[1]["lift"])]
            lines.append("")
    if changes:
        lines += ["## Rule changes", ""] + [f"- {c['what']}: {c['from']} -> {c['to']}" for c in changes] + [""]
    if winner:
        lines += ["## Paid promotion candidate (nothing spent)", "",
                  f"- {winner['title']} ({winner['mechanic']}), {winner['score']}x median, views {winner['views']}", ""]
    report = "\n".join(lines)

    if not dry_run:
        if changes:
            hist = os.path.join(state_dir, "rules_backup")
            os.makedirs(hist, exist_ok=True)
            shutil.copy(rules_path, os.path.join(hist, f"production_rules.{now:%Y%m%d}.json"))
            with open(os.path.join(state_dir, "rules_history.jsonl"), "a") as f:
                f.write(json.dumps({"date": findings["date"], "changes": changes}) + "\n")
        tmp = rules_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rules, f, ensure_ascii=False, indent=2)
        os.replace(tmp, rules_path)
        json.dump(state, open(state_path, "w"), ensure_ascii=False, indent=2)
        day = os.path.join(state_dir, findings["date"])
        os.makedirs(day, exist_ok=True)
        json.dump(findings, open(os.path.join(day, "findings.json"), "w"), ensure_ascii=False, indent=2)
        open(os.path.join(day, "report.md"), "w").write(report)
    return findings, report


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--yt", required=True)
    ap.add_argument("--tt", required=True)
    ap.add_argument("--ig", help="Instagram Reels rows (optional)")
    ap.add_argument("--shorts", default="/mnt/project-files/shorts")
    ap.add_argument("--rules", default=os.environ.get("SHORTS_RULES", "/mnt/project-files/research/production_rules.json"))
    ap.add_argument("--state", default="/mnt/project-files/shorts/feedback")
    ap.add_argument("--now")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    now = when(a.now) if a.now else dt.datetime.now(dt.timezone.utc)
    ig = json.load(open(a.ig)) if a.ig else None
    findings, report = run(json.load(open(a.yt)), json.load(open(a.tt)), a.shorts, a.rules, a.state, now,
                           a.dry_run, ig_raw=ig)
    print(report)
    print(json.dumps({k: findings[k] for k in ("meaningful", "changes", "promotion_candidate")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
