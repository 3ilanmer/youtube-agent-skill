#!/usr/bin/env python3
"""lang.py - the word lists every tool in this pack shares, in English and Turkish.

    from lang import resolve, words, lower, LEX
    lang = resolve("auto", text)      # "en" or "tr"
    LEX[lang]["vague"]                # the word stems that read as hype

Turkish is agglutinative: "şaşırtıcı", "şaşırtıcıydı" and "şaşırtan" are one idea. So the Turkish
lists are matched as STEMS (a word matches when it starts with one), and the English lists as whole
words, which is how the original pack behaved. `lower()` knows that "I" lowercases to "ı" and "İ"
to "i" in Turkish - Python's own str.lower() gets both wrong.

No dependencies. Every tool imports this from skills/yt-script/, the same way they already read
hooks.json from there.
"""
import re

TR_CHARS = set("çğıöşüÇĞİÖŞÜ")
TR_HINTS = {"ve", "bir", "bu", "için", "ile", "çok", "ama", "değil", "gibi", "daha", "nasıl",
            "neden", "kadar", "olan", "var", "yok", "ben", "sen", "siz", "şey", "yani", "işte"}

def lower(t, lang="en"):
    if lang == "tr":
        t = t.replace("I", "ı").replace("İ", "i")
    return t.lower()

def detect(text):
    """'tr' when the text carries Turkish letters or enough Turkish function words, else 'en'."""
    if not text: return "en"
    tr_letters = sum(1 for c in text if c in TR_CHARS)
    w = re.findall(r"[^\W\d_]+", lower(text, "tr"))
    hints = sum(1 for x in w if x in TR_HINTS)
    if tr_letters >= 2 or (w and hints / len(w) >= 0.12) or (tr_letters and hints):
        return "tr"
    return "en"

def resolve(lang, text=""):
    lang = (lang or "auto").lower()
    if lang in ("en", "tr"): return lang
    return detect(text)

def words(t, lang="en"):
    """Lowercased words, Unicode-aware: keeps ç ğ ı ö ş ü, digits, %, $, ₺ and apostrophes."""
    return re.findall(r"[^\W_]+(?:['’][^\W_]+)?|[%$₺]", lower(t, lang))

def stem(w, lang):
    """A crude stem: for Turkish, the first five letters, which is enough to match 'taktik' with
    'taktiği' and 'şaşırtıcı' with 'şaşırtıcıydı'. English words are left alone."""
    w = w.split("'")[0].split("’")[0]
    return w[:5] if lang == "tr" and len(w) > 5 else w

def hit(w, vocab, lang):
    """True when word w belongs to a filler or vague list: exact for English, by stem prefix for
    Turkish. Stop words are always matched exactly with `in`."""
    if lang == "tr":
        return any(w.startswith(s) for s in vocab)
    return w in vocab

def arg_lang(argv):
    """Pull --lang X out of an argv list. Returns (lang, rest)."""
    if "--lang" in argv:
        i = argv.index("--lang")
        val = argv[i + 1] if i + 1 < len(argv) else "auto"
        return val, argv[:i] + argv[i + 2:]
    return "auto", argv

LEX = {
 "en": {
  "stop": set("the a an of for to in on and or is are was were be been with this that it as at by "
              "from you your i my we our they them he she but so if then than there here what which "
              "who how when where why not no yes do does did just really very like about into over "
              "out up down can could will would should have has had get got make made go going went "
              "one two".split()),
  "filler": {"basically", "actually", "literally", "just", "really", "very", "so", "kind", "sort",
             "like", "guys", "hey", "welcome", "today", "video", "subscribe", "channel"},
  "vague": {"amazing", "incredible", "insane", "crazy", "huge", "massive", "ultimate", "best",
            "powerful", "secret", "revolutionary", "mindblowing", "epic", "perfect", "complete",
            "everything", "game", "changer", "mind", "blowing", "unbelievable"},
  "filler_only": r"(um+|uh+|er+|ah+|so|okay|ok|right|yeah|like|anyway|basically|actually|you know|"
                 r"i mean|let me see|hold on)",
  "you": r"\b(you|your|you're|youre|yourself)\b",
  "stake": r"\b(lose|lost|wasting|waste|quit|fail|broke|cost|risk|before|stop|never|die|dying|dead)\b",
  "curiosity": r"\b(why|how|what|which|until|before|but|nobody|almost|except|reason|actually)\b",
  "closed": r"\b(because|so that|which means)\b",
  "concrete": r"\b(\d[\d,.]*\s?(%|k|m|x|s|h)?|\$\d|\d+\s?(second|minute|hour|day|week|month|year)s?)\b",
  "wpm": 150,
  "brevity": (9, 24),
 },
 "tr": {
  # stop words are matched exactly; filler and vague are STEMS (a word matches when it starts
  # with one of them)
  "stop": {"ve", "ile", "bir", "bu", "şu", "o", "da", "de", "ki", "mi", "mı", "mu", "mü", "için",
           "gibi", "çok", "daha", "en", "ne", "ama", "ya", "veya", "ben", "sen", "biz", "siz",
           "onlar", "her", "olarak", "olan", "var", "yok", "nasıl", "neden", "kadar", "sonra",
           "önce", "diye", "ise", "hem", "bunu", "şunu", "bunlar", "nasi"},
  "filler": {"yani", "şey", "işte", "hani", "aslı", "gerçe", "cidde", "resme", "falan", "filan",
             "arkad", "merha", "selam", "hoşge", "hoş", "bugün", "video", "abone", "kanal", "beğen",
             "açıkç", "valla"},
  "vague": {"inanı", "efsan", "müthi", "harik", "çılgı", "şok", "şaşır", "devas", "muhte", "mükem",
            "nihai", "gizli", "sırrı", "sırla", "güçlü", "olağa", "süper", "bomba", "akıla",
            "dehşe", "kusur"},
  "filler_only": r"(ı+|ıı+|e+|ee+|eee+|hı+|hmm+|öhm+|yani|şey|işte|hani|aslında|falan|tamam|peki|evet|"
                 r"şimdi|neyse|bak|bakın|ne diyordum|nasıl desem|valla|açıkçası)",
  "you": r"\b(sen|siz|sana|size|seni|sizi|senin|sizin|kendin|kendiniz)\w*|"
         r"\b\w{2,}(ıyorsun|iyorsun|uyorsun|üyorsun|ıyorsunuz|iyorsunuz|uyorsunuz|üyorsunuz|"
         r"acaksın|eceksin|malısın|melisin|abilirsin|ebilirsin|sın|sin|sun|sün|sınız|siniz|"
         r"ysan|ysen|san|sanız|seniz)\b",   # last row: "if you ..." (altındaysan, istersen)
  "stake": r"\b(kaybe|kayıp|kayb|boşa|israf|bırak|vazgeç|başarısız|batır|maliyet|zarar|risk|"
           r"önce|dur|asla|hiç|ölü|ölüm|öldü|kaçır|yanlış|hata)\w*",
  "curiosity": r"\b(neden|niye|nasıl|hangi|kimse|neredeyse|hariç|sebep|aslında|meğer|ama|fakat|"
               r"ancak|kadar|sadece)\w*|\b(ne)\b",
  "closed": r"\b(çünkü|bu yüzden|bu sebeple|böylece|yani)\b",
  "concrete": r"(%\s?\d+|\b\d[\d.,]*\s?(%|k|bin|milyon|x|tl|₺)?|\b\d+\s?(saniye|dakika|saat|gün|hafta|ay|yıl)\w*|₺\s?\d+)",
  "wpm": 120,          # Turkish packs more meaning into fewer, longer words
  "brevity": (7, 20),
 },
}

def filler_only_re(lang):
    return re.compile(r"^[\s,.…-]*(" + LEX[lang]["filler_only"] + r"[\s,.…-]*)+$", re.I)
