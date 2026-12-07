#!/usr/bin/env python3
"""title.py - lint a YouTube title and thumbnail pairing before you publish it.

    python3 title.py --title "..." --thumb "AI RAN IT"
    python3 title.py titles.txt            # one per line, ranked
    python3 title.py --title "..." --json
    python3 title.py --lang tr --title "..." --thumb "..."   # Turkish (default: auto-detect)

The pairing is the unit, not the title. A title that repeats the thumbnail text wastes half the
click surface, and that is the single most common mistake this checks for.

Length: YouTube truncates around 60 characters on desktop search and around 40 on a mobile home
feed. Both limits are reported because they are different failures - a desktop truncation loses the
tail, a mobile one can lose the subject.
"""
import json, re, sys, os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "yt-script"))
from lang import LEX, resolve, words as lwords, hit, stem, arg_lang  # noqa: E402

DESKTOP, MOBILE, HARD = 60, 40, 100
VAGUE = {"amazing","incredible","insane","crazy","huge","massive","ultimate","best","powerful",
         "secret","revolutionary","mindblowing","epic","perfect","complete","everything"}
STOP = {"the","a","an","of","for","to","in","on","and","or","is","are","with","your","you","my","i",
        "this","that","it","how","what","why"}
VOCAB = {"en": (VAGUE, STOP), "tr": (LEX["tr"]["vague"], LEX["tr"]["stop"])}

MSG = {
 "en": {
  "hard": "{n} characters - YouTube's hard limit is {lim}",
  "desktop": "{n} characters - desktop search cuts near {lim}",
  "fits": "{n} characters, inside the {lim}-character desktop cut",
  "mobile": 'a mobile feed shows about "{head}..." - check the subject survives',
  "shouting": "{k} all-caps words - two is the ceiling before it reads as spam",
  "caps_ok": "{k} all-caps word for emphasis",
  "vague": "{v} - swap for a number, a name or a date",
  "figure": "carries a concrete figure ({f})",
  "no_number": "no number, date or name - the most reliable single fix",
  "question": "open question in the title",
  "front": "the first three words are all filler - move the subject forward",
  "dup": "thumbnail repeats the title on {w} - the thumbnail should say what the title does not",
  "dup_ok": "thumbnail and title carry different words",
  "thumb_len": "{k} words on the thumbnail - three is the ceiling at feed size",
 },
 "tr": {
  "hard": "{n} karakter - YouTube'un kesin sınırı {lim}",
  "desktop": "{n} karakter - masaüstü aramada {lim} civarında kesiliyor",
  "fits": "{n} karakter, {lim} karakterlik masaüstü sınırının içinde",
  "mobile": 'mobil akışta yaklaşık "{head}..." görünüyor - konu kesilmeden kalıyor mu bak',
  "shouting": "{k} tamamı büyük harf kelime - ikiden fazlası spam gibi okunur",
  "caps_ok": "vurgu için {k} büyük harf kelime",
  "vague": "{v} - bunu bir sayı, isim ya da tarihle değiştir",
  "figure": "somut bir rakam var ({f})",
  "no_number": "sayı, tarih ya da isim yok - en güvenilir tek düzeltme bu",
  "question": "başlıkta açık bir soru var",
  "front": "ilk üç kelimenin hepsi dolgu - konuyu öne al",
  "dup": "küçük resim başlığı tekrar ediyor ({w}) - küçük resim başlığın söylemediğini söylemeli",
  "dup_ok": "başlık ve küçük resim farklı kelimeler taşıyor",
  "thumb_len": "küçük resimde {k} kelime - akış boyutunda tavan üç kelime",
 },
}

def words(t, lang="en"):
    return [w for w in lwords(t, lang) if w not in "%$₺"]

def check(title, thumb=None, lang="auto"):
    t = title.strip()
    lang = resolve(lang, t + " " + (thumb or ""))
    M = MSG[lang]
    vague_set, stop = VOCAB[lang]
    n = len(t)
    issues, good = [], []
    if n > HARD: issues.append(("length", M["hard"].format(n=n, lim=HARD)))
    elif n > DESKTOP: issues.append(("length", M["desktop"].format(n=n, lim=DESKTOP)))
    else: good.append(M["fits"].format(n=n, lim=DESKTOP))
    if n > MOBILE:
        head = t[:MOBILE].rsplit(" ", 1)[0]
        issues.append(("mobile", M["mobile"].format(head=head)))
    caps = [w for w in t.split() if len(w) > 2 and w.isupper()]
    if len(caps) > 2: issues.append(("shouting", M["shouting"].format(k=len(caps))))
    elif caps: good.append(M["caps_ok"].format(k=len(caps)))
    v = [w for w in words(t, lang) if hit(w, vague_set, lang)]
    if v: issues.append(("vague", M["vague"].format(v=", ".join(sorted(set(v))))))
    nums = re.findall(r"%?\d[\d,.]*%?", t)
    if nums: good.append(M["figure"].format(f=", ".join(nums[:3])))
    else: issues.append(("no-number", M["no_number"]))
    if t.endswith("?"): good.append(M["question"])
    front = [w for w in words(t, lang)[:3] if w not in stop]
    if not front: issues.append(("front-load", M["front"]))
    if thumb:
        # compared by stem, so Turkish "TAKTİK" on the thumbnail matches "Taktiği" in the title
        tw = {stem(w, lang) for w in words(t, lang) if w not in stop}
        hw = {stem(w, lang) for w in words(thumb, lang) if w not in stop}
        shared = tw & hw
        if shared:
            issues.append(("duplicate", M["dup"].format(w=", ".join(sorted(shared)))))
        else:
            good.append(M["dup_ok"])
        if len(words(thumb, lang)) > 4:
            issues.append(("thumb-length", M["thumb_len"].format(k=len(words(thumb, lang)))))
    score = max(0, min(100, 100 - 14 * len(issues) + 4 * len(good)))
    return {"title": t, "lang": lang, "chars": n, "score": score, "issues": issues, "good": good}

def show(r):
    print(f'\n  "{r["title"]}"')
    print(f"  {r['chars']} chars   score {r['score']}/100")
    for k, m in r["issues"]: print(f"    x  {k:<12} {m}")
    for m in r["good"]:      print(f"    ok              {m}")

def main():
    lang, a = arg_lang(sys.argv[1:])
    as_json = "--json" in a; a = [x for x in a if x != "--json"]
    thumb = a[a.index("--thumb") + 1] if "--thumb" in a else None
    if "--title" in a:
        rows = [check(a[a.index("--title") + 1], thumb, lang)]
    elif a and os.path.exists(a[0]):
        rows = [check(l, thumb, lang) for l in open(a[0], encoding="utf-8").read().splitlines() if l.strip()]
    else:
        print(__doc__); sys.exit(1)
    rows.sort(key=lambda r: -r["score"])
    if as_json: print(json.dumps(rows, indent=1, ensure_ascii=False)); return
    for r in rows: show(r)
    print()

if __name__ == "__main__":
    main()
