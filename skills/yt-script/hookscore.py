#!/usr/bin/env python3
"""hookscore.py - score a YouTube hook before you waste a take on it.

Five properties, 0-100 each, and a verdict that is 60% the mean and 40% the weakest one. The
weakest-link weighting is deliberate: a hook with four strong properties and one dead one is a hook
that leaks at the dead one, and averaging hides that.

    python3 hookscore.py hooks.txt            # one hook per line, ranked
    python3 hookscore.py --hook "one line"    # score a single hook
    python3 hookscore.py --json hooks.txt     # machine-readable
    python3 hookscore.py --lang tr hooks.txt  # Turkish lists and formulas (default: auto-detect)

WHAT THIS CAN AND CANNOT TELL YOU. Measured against 74 real short-form hooks (first 15 seconds of
auto-captions, top-8 and bottom-8 by views across five channels): it separates deliberately bad
hooks from real ones well, and it separates a creator's own hits from their own misses barely at
all. Treat a low score as a reason to look again, never a high score as a promise.
"""
import json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from lang import LEX, resolve, words, hit, arg_lang  # noqa: E402

FORMULAS = json.load(open(os.path.join(HERE, "hooks.json"), encoding="utf-8"))["hooks"]

def specificity(t, lang):
    L = LEX[lang]
    w = words(t, lang)
    if not w: return 0
    nums = len(re.findall(L["concrete"], t, re.I))
    vague = sum(1 for x in w if hit(x, L["vague"], lang))
    filler = sum(1 for x in w if hit(x, L["filler"], lang))
    s = 34 + nums * 22 - vague * 16 - filler * 5
    # proper nouns that are not sentence-initial read as named things
    s += min(18, 6 * sum(1 for x in t.split()[1:] if x[:1].isupper()))
    return max(0, min(100, s))

def address(t, lang):
    you = LEX[lang]["you"]
    n = len(re.findall(you, t, re.I))
    first = 30 if re.search(you, " ".join(t.split()[:6]), re.I) else 0
    return max(0, min(100, 26 + n * 20 + first))

def stakes(t, lang):
    L = LEX[lang]
    n = len(re.findall(L["stake"], t, re.I))
    return max(0, min(100, 22 + n * 26 + (14 if re.search(L["concrete"], t, re.I) else 0)))

def curiosity(t, lang):
    L = LEX[lang]
    n = len(re.findall(L["curiosity"], t, re.I))
    q = 18 if t.strip().endswith("?") else 0
    # a hook that resolves itself has no gap left
    closed = -18 if re.search(L["closed"], t, re.I) else 0
    return max(0, min(100, 24 + n * 17 + q + closed))

def brevity(t, lang):
    n = len(words(t, lang))
    if n == 0: return 0
    # the band a spoken hook lands in inside 10 seconds: 9-24 words in English at ~150wpm, 7-20 in
    # Turkish at ~120wpm, because Turkish words are longer
    lo, hi = LEX[lang]["brevity"]
    if lo <= n <= hi: return 100
    if n < lo:  return max(30, 100 - (lo - n) * 11)
    return max(10, 100 - (n - hi) * 7)

PROPS = [("SPECIFICITY", specificity), ("ADDRESS", address), ("STAKES", stakes),
         ("CURIOSITY", curiosity), ("BREVITY", brevity)]

def patterns(f, lang):
    return f.get("match_tr", []) if lang == "tr" else f["match"]

def classify(t, lang="en"):
    best, hits = None, 0
    for f in FORMULAS:
        n = sum(1 for p in patterns(f, lang) if re.search(p, t, re.I))
        if n > hits: best, hits = f, n
    return (best["name"] if best else "Unclassified"), hits

def score(t, lang="auto"):
    lang = resolve(lang, t)
    parts = {n: fn(t, lang) for n, fn in PROPS}
    vals = list(parts.values())
    verdict = round(0.6 * (sum(vals) / len(vals)) + 0.4 * min(vals))
    name, hits = classify(t, lang)
    return parts, verdict, name, hits

def band(v): return "STRONG" if v >= 72 else "WORKABLE" if v >= 55 else "WEAK"

def report(t, parts, verdict, name, hits, lang="en"):
    print(f"\n  {t.strip()}")
    print(f"  {'-' * min(72, max(20, len(t.strip())))}")
    for k, v in parts.items():
        print(f"    {k:<12} {v:3d}  {'#' * (v // 5)}")
    print(f"    {'VERDICT':<12} {verdict:3d}  {band(verdict)}")
    print(f"    formula      {name}" + (f"  ({hits} pattern{'s' if hits != 1 else ''} matched)" if hits else "  (no formula matched - that is usually a summary, not a hook)"))
    low = min(parts, key=parts.get)
    fix = (FIX_TR if lang == "tr" else FIX)[low]
    print(f"    weakest      {low} - {fix}")

FIX = {
 "SPECIFICITY": "swap one adjective for a number, a name or a date",
 "ADDRESS": "say 'you' in the first six words",
 "STAKES": "name what it costs them to keep doing it the current way",
 "CURIOSITY": "cut the half of the sentence that answers itself",
 "BREVITY": "9 to 24 words. Read it out loud and stop where you run out of breath",
}

FIX_TR = {
 "SPECIFICITY": "bir sıfatı bir sayı, isim ya da tarihle değiştir",
 "ADDRESS": "ilk altı kelimede izleyiciye 'sen' ya da 'siz' diye seslen",
 "STAKES": "şu anki yöntemi sürdürmenin ona neye mal olduğunu söyle",
 "CURIOSITY": "cümlenin kendi sorusunu cevaplayan yarısını at",
 "BREVITY": "7 ile 20 kelime arası. Sesli oku, nefesin bittiği yerde kes",
}

def main():
    lang, a = arg_lang(sys.argv[1:])
    as_json = "--json" in a
    a = [x for x in a if x != "--json"]
    if "--hook" in a:
        lines = [a[a.index("--hook") + 1]]
    elif a and os.path.exists(a[0]):
        lines = [l for l in open(a[0], encoding="utf-8").read().splitlines() if l.strip()]
    else:
        print(__doc__); sys.exit(1 if not a else 0)
    out = []
    for t in lines:
        parts, verdict, name, hits = score(t, lang)
        out.append({"hook": t.strip(), "lang": resolve(lang, t), "properties": parts, "verdict": verdict,
                    "band": band(verdict), "formula": name, "matched": hits})
    out.sort(key=lambda r: -r["verdict"])
    if as_json:
        print(json.dumps([{k: v for k, v in r.items() if k != "matched"} for r in out], indent=1, ensure_ascii=False)); return
    for r in out:
        report(r["hook"], r["properties"], r["verdict"], r["formula"], r["matched"], r["lang"])
    if len(out) > 1:
        print(f"\n  winner: {out[0]['hook'].strip()}  ({out[0]['verdict']}, {out[0]['band']})\n")

if __name__ == "__main__":
    main()
