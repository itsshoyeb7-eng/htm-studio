"""B1 Stickman pack renderer — port of Shoyeb's proven B1 build.

Same-to-same with the approved B1 videos (crypto satire 'সুখ দিয়ে
দুঃখ কিনুন', Kagaku6 Japanese phone / maa-iika), whose layout was
measured from the delivered frames + build_manifest.py:

  * off-white paper background, faint grid
  * headline top-left (big bold ink) + red underline that draws in
  * grey sub-headline under it
  * info CARD beside/below the headline in EVERY shot (icon left,
    card word, red rule, grey sub) — pops in at 0.3s, then holds
  * big stickman actor on the right with a large prop, progressive
    forward translation over the shot — NO idle sway, no rotation,
    no bobbing (his locked rule)
  * caption chunk bottom-centre, plain ink text, NO background,
    synced to the voice word timings
  * hard cut per narration line (one line = one shot)

Scene art comes from the bundled B1 art library (assets/b1-art/):
the original builds' own AI-drawn scene illustrations plus new ones
in the identical style, selected per line by keyword/emotion — or,
in AI/Auto scene-art mode (htm.b1_ai_art), freshly generated per
line via free Cloudflare Workers AI so any script gets its own
scenes, with the library as per-line fallback. The code-drawn actor
remains only as a last-resort fallback.

Script: same line format as the family-drama pack, plus optional
per-line override before a line:

    [B1: headline | sub | card word | icon]
    [NARRATION] ...

Plain numbered lines (the original B1 script.md style) also work.
Without [B1: ...], headline/sub/card/icon are derived from the line.
"""
import json
import math
import os
import re

from PIL import Image, ImageDraw

from . import fonts

BG = (252, 252, 249)
INK = (25, 25, 22)
RED = (236, 67, 56)
YEL = (250, 205, 60)
CREAM = (253, 243, 205)
WHITE = (255, 255, 252)
GREY = (110, 110, 105)
GREEN = (70, 180, 90)
BLUE = (120, 180, 230)
PINK = (245, 150, 175)
ORANGE = (240, 140, 60)
SKIN = (255, 220, 190)

# keyword -> (icon, prop, emotion, pose); EN + JA + BN, first hit wins
KEYWORDS = [
    (("スマホ", "phone", "ফোন", "মোবাইল"), "phone", "phone", "neutral", "tap"),
    (("ドーパミン", "dopamine", "ご褒美", "reward"), "heart", "brain", "happy", "celebrate"),
    (("脳", "brain", "মস্তিষ্ক"), "brain", "brain", "neutral", "think"),
    (("通知", "notification", "bell"), "bell", "bell", "worried", "point"),
    (("スクロール", "scroll", "無限", "infinite"), "infinity", "phone", "tired", "tap"),
    (("ギャンブル", "slot", "gambl"), "slot", "slot", "hopeful", "kick"),
    (("時間", "clock", "hour", "ঘণ্টা", "সময়"), "clock", "clock", "tired", "tired"),
    (("寝", "sleep", "night", "夜", "ঘুম", "রাত"), "moon", "moon", "tired", "tired"),
    (("本", "book", "বই"), "book", "book", "neutral", "hold"),
    (("部屋", "door", "room", "দরজা", "ঘর"), "door", "door", "neutral", "step"),
    (("鍵", "key", "答え", "answer", "উত্তর"), "key", "key", "hopeful", "celebrate"),
    (("ケーキ", "cake", "diet", "ダイエット", "খাবার"), "cake", "cake", "guilty", "hold"),
    (("鏡", "mirror", "আয়না"), "mirror", "mirror", "sad", "think"),
    (("コメント", "comment", "কমেন্ট"), "comment", "comment", "happy", "point"),
    (("恐怖", "fear", "不安", "anxiety", "ভয়"), "crowd", "crowd", "worried", "step"),
    (("仕組み", "system", "設計", "design", "gear"), "gear", "gear", "neutral", "point"),
    (("習慣", "habit", "繰り返し", "অভ্যাস"), "loop", "loop", "happy", "step"),
    (("お金", "money", "coin", "টাকা", "cash"), "cash", "coin", "happy", "hold"),
    (("crypto", "クリプト", "chart", "price", "দাম", "invest", "ইনভেস্ট"),
     "chartdown", "chart", "shocked", "point"),
    (("成功", "success", "win", "trophy", "জয়"), "trophy", "trophy", "happy", "celebrate"),
    (("愛", "love", "heart", "ভালোবাসা"), "heart", "heart", "happy", "hold"),
    (("なぜ", "why", "question", "কেন"), "question", "question", "neutral", "think"),
    (("幸せ", "happy", "সুখ"), "sun", "sun", "happy", "celebrate"),
    (("悲しい", "sad", "দুঃখ", "কষ্ট"), "ghost", "ghost", "sad", "tired"),
    (("星", "star", "তারা"), "star", "star", "hopeful", "point"),
    (("カレンダー", "calendar", "明日", "tomorrow", "আগামীকাল"),
     "calendar", "calendar", "neutral", "point"),
]
DEFAULT_META = ("question", "question", "neutral", "point")
POSES = ["tap", "point", "step", "kick", "think", "celebrate",
         "tired", "hold"]


def _clauses(text):
    parts = [p.strip(" 　") for p in
             re.split(r"[。！？.!?、,，;；:：]", text) if p.strip(" 　")]
    return parts or [text.strip()]


def _short(text, ja_chars=12, words=4):
    text = text.strip()
    if re.search(r"[぀-ヿ一-鿿]", text):
        return text[:ja_chars]
    return " ".join(text.split()[:words])

# ---------------------------------------------------------- art library
_ART_DIR = os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "assets", "b1-art")
_art_manifest = None
_art_cache = {}


def _load_manifest():
    global _art_manifest
    if _art_manifest is None:
        try:
            with open(os.path.join(_ART_DIR, "manifest.json"),
                      encoding="utf-8") as f:
                _art_manifest = json.load(f)
        except Exception:
            _art_manifest = []
    return _art_manifest


def select_art(text, emotion="", index=0):
    """Pick scene art id by keyword score; emotion breaks ties;
    index rotates among near-equal matches so shots vary."""
    entries = _load_manifest()
    if not entries:
        return None
    low = (text or "").lower()
    scored = []
    for e in entries:
        score = 0
        for kw in e.get("keywords", []):
            k = kw.lower()
            if len(k) >= 2 and (k in low or kw in (text or "")):
                score += 3 if len(k) > 3 else 2
        if emotion and e.get("emotion") == emotion:
            score += 1
        scored.append((score, e["id"]))
    scored.sort(reverse=True)
    best = scored[0][0]
    if best <= 0:
        for fallback in ("pause-think", "light-idea", "point-viewer"):
            if any(e["id"] == fallback for e in entries):
                return fallback
        return entries[0]["id"]
    top = [aid for sc, aid in scored if sc >= best - 1][:3]
    return top[index % len(top)]


def _cached_art(art_id):
    if art_id not in _art_cache:
        if len(_art_cache) > 24:
            _art_cache.clear()
        path = os.path.join(_ART_DIR, art_id + ".webp")
        try:
            _art_cache[art_id] = Image.open(path).convert("RGBA")
        except Exception:
            _art_cache[art_id] = None
    return _art_cache[art_id]


def _cached_art_path(path):
    """AI-generated scene art (cache/b1-ai-art/*.webp), same
    transparent-RGBA shape as library art so layout is identical."""
    if path not in _art_cache:
        if len(_art_cache) > 24:
            _art_cache.clear()
        try:
            _art_cache[path] = Image.open(path).convert("RGBA")
        except Exception:
            _art_cache[path] = None
    return _art_cache[path]


def plan_line(ln, index=0):
    """Derive the B1 shot meta for one parsed line (dict, picklable)."""
    meta = dict(getattr(ln, "b1", None) or {})
    text = ln.text
    icon, prop, emotion, pose = DEFAULT_META
    low = text.lower()
    for keys, ic, pr, emo, po in KEYWORDS:
        if any(k in low or k in text for k in keys):
            icon, prop, emotion, pose = ic, pr, emo, po
            break
    emo_tag = (ln.emotions or {}).get("_speaker")
    if emo_tag:
        emotion = emo_tag
    clauses = _clauses(text)
    headline = meta.get("headline") or _short(clauses[0])
    sub = meta.get("sub") or (_short(clauses[1], 14, 5)
                              if len(clauses) > 1 else "")
    card = meta.get("card") or _short(clauses[0], 8, 3)
    return dict(
        line_id=ln.id, index=index, text=text, headline=headline,
        sub=sub, card=card, icon=meta.get("icon") or icon,
        prop=meta.get("prop") or meta.get("icon") or prop,
        emotion=meta.get("emotion") or emotion,
        pose=meta.get("pose") or pose, endcard=bool(ln.endcard),
        art=meta.get("art") or select_art(text, emotion, index),
        # AI scene-art mode (htm.b1_ai_art) fills these in place;
        # art_path None = use the library pick in `art` above.
        art_path=None, art_source="library")


def caption_chunks(words, line_start, line_end):
    """Chunk timed words into caption phrases (manifest grammar:
    split at punctuation, JA <=26 chars, EN <=42 chars)."""
    if not words:
        return []
    ja = bool(re.search(r"[぀-ヿ一-鿿]",
                        "".join(w["text"] for w in words)))
    joiner = "" if ja else " "
    maxlen = 26 if ja else 42
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        txt = joiner.join(x["text"] for x in cur)
        if (w["text"][-1:] in "、。？！,.!?;:" and len(txt) >= 8) \
                or len(txt) >= maxlen:
            chunks.append(cur)
            cur = []
    if cur:
        if chunks and len(joiner.join(x["text"] for x in cur)) < 6:
            chunks[-1] += cur
        else:
            chunks.append(cur)
    return [dict(start=c[0]["start"], end=c[-1]["end"] + 0.15,
                 text=joiner.join(x["text"] for x in c))
            for c in chunks]


# ------------------------------------------------------------------ fonts
def _font(size, text="", family=None):
    """Japanese/Bangla glyphs first when the text needs them."""
    if re.search(r"[぀-ヿ一-鿿]", text or ""):
        return fonts.load_font(size, "noto-jp")
    if re.search(r"[ঀ-৿]", text or ""):
        return fonts.load_font(size, "bengali")
    return fonts.load_font(size, family)


def _fit(draw, text, max_w, start, family=None):
    size = start
    while size > 12:
        f = _font(size, text, family)
        b = draw.textbbox((0, 0), text, font=f)
        if b[2] - b[0] <= max_w:
            return f, size, b[2] - b[0]
        size -= 3
    f = _font(size, text, family)
    b = draw.textbbox((0, 0), text, font=f)
    return f, size, b[2] - b[0]


def _center(draw, cx, y, text, size, color=INK, family=None):
    f = _font(size, text, family)
    b = draw.textbbox((0, 0), text, font=f)
    draw.text((cx - (b[2] - b[0]) / 2 - b[0], y), text, font=f, fill=color)


# ------------------------------------------------------------------ icons
def draw_icon(d, kind, cx, cy, s=1.0):
    """Card icons ported from the proven make_cards.py (phone +
    maa-iika + crypto sets), scaled by s."""
    def C(x, y, text, size, color=INK):
        _center(d, cx + x * s, cy + y * s, text, int(size * s), color)
    def box(x0, y0, x1, y1, **kw):
        d.rounded_rectangle([cx + x0 * s, cy + y0 * s,
                             cx + x1 * s, cy + y1 * s],
                            radius=int(kw.pop("r", 12) * s), **kw)
    def ell(x0, y0, x1, y1, **kw):
        d.ellipse([cx + x0 * s, cy + y0 * s, cx + x1 * s, cy + y1 * s],
                  **kw)
    def line(pts, **kw):
        kw["width"] = max(2, int(kw.get("width", 5) * s))
        d.line([(cx + x * s, cy + y * s) for x, y in pts], **kw)
    w5 = max(2, int(5 * s))
    if kind == "question":
        C(0, -62, "?", 110, RED)
    elif kind == "clock":
        ell(-52, -52, 52, 52, fill=WHITE, outline=INK, width=w5 + 1)
        line([(0, 0), (0, -34)], fill=INK, width=6)
        line([(0, 0), (30, 12)], fill=RED, width=6)
    elif kind == "brain":
        for dx, dy, r in ((-34, -18, 30), (0, -34, 34), (34, -18, 30),
                          (-38, 14, 28), (38, 14, 28), (0, 8, 40)):
            ell(dx - r, dy - r, dx + r, dy + r, fill=PINK,
                outline=INK, width=max(2, int(4 * s)))
        ell(-40, -28, 40, 44, fill=PINK)
        for bb in ((-34, -24, -6, 4), (6, -24, 34, 4),
                   (-30, 6, -4, 32), (4, 6, 30, 32)):
            d.arc([cx + bb[0] * s, cy + bb[1] * s, cx + bb[2] * s,
                   cy + bb[3] * s], 200, 340, fill=INK,
                  width=max(2, int(4 * s)))
    elif kind == "heart":
        ell(-52, -45, -2, 5, fill=RED, outline=INK, width=max(2, int(4 * s)))
        ell(2, -45, 52, 5, fill=RED, outline=INK, width=max(2, int(4 * s)))
        d.polygon([(cx - 48 * s, cy - 8 * s), (cx + 48 * s, cy - 8 * s),
                   (cx, cy + 62 * s)], fill=RED)
        line([(-48, -8), (0, 62)], fill=INK, width=4)
        line([(48, -8), (0, 62)], fill=INK, width=4)
    elif kind == "star":
        pts = []
        for i in range(10):
            a = -math.pi / 2 + i * math.pi / 5
            r = 58 if i % 2 == 0 else 26
            pts.append((cx + r * math.cos(a) * s, cy + r * math.sin(a) * s))
        d.polygon(pts, fill=YEL, outline=INK)
    elif kind == "slot":
        box(-55, -60, 55, 60, fill=WHITE, outline=INK, width=w5)
        C(0, -45, "777", 52, RED)
        line([(-40, 25), (40, 25)], fill=INK, width=5)
    elif kind == "infinity":
        C(0, -58, "∞", 120, RED)
    elif kind == "book":
        box(-55, -60, 55, 60, r=8, fill=BLUE, outline=INK, width=w5)
        line([(0, -60), (0, 60)], fill=INK, width=4)
        line([(-40, -25), (-12, -25)], fill=WHITE, width=5)
        line([(12, -25), (40, -25)], fill=WHITE, width=5)
    elif kind == "finger":
        box(-22, -65, 22, 45, r=20, fill=SKIN, outline=INK, width=w5)
        ell(-40, 35, 40, 70, outline=RED, width=max(2, int(6 * s)))
    elif kind == "crowd":
        for dx, dy in ((-38, 0), (38, 0), (0, -28)):
            ell(dx - 24, dy - 45, dx + 24, dy + 3, fill=WHITE,
                outline=INK, width=max(2, int(4 * s)))
            line([(dx, dy + 3), (dx, dy + 45)], fill=INK, width=5)
    elif kind in ("bell", "belloff"):
        d.pieslice([cx - 45 * s, cy - 60 * s, cx + 45 * s, cy + 40 * s],
                   180, 360, fill=YEL, outline=INK, width=w5)
        d.rectangle([cx - 45 * s, cy - 10 * s, cx + 45 * s, cy + 35 * s],
                    fill=YEL)
        line([(-52, 35), (52, 35)], fill=INK, width=6)
        ell(-12, 42, 12, 66, fill=RED, outline=INK, width=max(2, int(4 * s)))
        if kind == "belloff":
            line([(-60, -65), (60, 70)], fill=RED, width=10)
    elif kind == "badge":
        box(-34, -62, 34, 62, fill=WHITE, outline=INK, width=w5)
        ell(8, -78, 62, -24, fill=RED, outline=INK, width=max(2, int(4 * s)))
        C(35, -68, "9", 36, WHITE)
    elif kind == "gear":
        for a in range(0, 360, 45):
            line([(38 * math.cos(math.radians(a)),
                   38 * math.sin(math.radians(a))),
                  (62 * math.cos(math.radians(a)),
                   62 * math.sin(math.radians(a)))], fill=GREY, width=14)
        ell(-42, -42, 42, 42, fill=GREY, outline=INK, width=w5)
        ell(-16, -16, 16, 16, fill=WHITE, outline=INK, width=max(2, int(4 * s)))
    elif kind == "key":
        ell(-58, -35, -2, 21, outline=YEL, width=max(2, int(14 * s)))
        line([(-5, -7), (58, -7)], fill=YEL, width=12)
        line([(38, -7), (38, 22)], fill=YEL, width=10)
        line([(58, -7), (58, 28)], fill=YEL, width=10)
    elif kind == "door":
        d.rectangle([cx - 42 * s, cy - 65 * s, cx + 42 * s, cy + 65 * s],
                    fill=(200, 160, 110), outline=INK, width=w5)
        ell(18, -8, 34, 8, fill=INK)
    elif kind == "moon":
        d.pieslice([cx - 55 * s, cy - 55 * s, cx + 55 * s, cy + 55 * s],
                   90, 270, fill=YEL, outline=INK, width=w5)
        ell(-15, -55, 75, 55, fill=CREAM)
        C(35, -70, "Z", 44, BLUE)
    elif kind == "comment":
        box(-62, -48, 62, 32, r=16, fill=WHITE, outline=INK, width=w5)
        d.polygon([(cx - 20 * s, cy + 32 * s), (cx - 35 * s, cy + 62 * s),
                   (cx + 15 * s, cy + 32 * s)], fill=WHITE, outline=INK)
        for dx in (-32, 0, 32):
            ell(dx - 8, -16, dx + 8, 0, fill=RED)
    elif kind == "phone":
        box(-34, -62, 34, 62, fill=ORANGE, outline=INK, width=w5)
        ell(-6, 38, 6, 50, fill=INK)
        C(0, -40, "♥", 40, RED)
    elif kind in ("cash", "coin"):
        ell(-55, -55, 55, 55, fill=YEL, outline=INK, width=w5)
        C(0, -38, "¥" if kind == "coin" else "$", 64, INK)
    elif kind in ("chart", "chartdown"):
        line([(-58, 50), (-58, -55)], fill=INK, width=5)
        line([(-58, 50), (58, 50)], fill=INK, width=5)
        pts = [(-45, -30), (-15, 5), (10, -15), (45, 35)] \
            if kind == "chartdown" else \
            [(-45, 35), (-15, 0), (10, 15), (45, -40)]
        line(pts, fill=RED, width=7)
        ex, ey = pts[-1]
        d.polygon([(cx + ex * s, cy + ey * s),
                   (cx + (ex - 22) * s, cy + (ey - 2) * s),
                   (cx + (ex - 4) * s, cy + (ey - 22) * s)], fill=RED)
    elif kind == "cake":
        d.polygon([(cx - 58 * s, cy + 45 * s), (cx + 58 * s, cy + 45 * s),
                   (cx + 20 * s, cy - 35 * s), (cx - 30 * s, cy - 35 * s)],
                  fill=PINK, outline=INK)
        ell(-12, -62, 14, -36, fill=RED, outline=INK, width=max(2, int(4 * s)))
        line([(-58, 45), (58, 45)], fill=INK, width=5)
    elif kind == "mirror":
        ell(-42, -62, 42, 40, fill=BLUE, outline=INK, width=w5)
        line([(0, 40), (0, 68)], fill=INK, width=8)
        C(0, -45, "?", 56, WHITE)
    elif kind == "trophy":
        d.pieslice([cx - 48 * s, cy - 70 * s, cx + 48 * s, cy + 30 * s],
                   0, 180, fill=YEL, outline=INK, width=w5)
        d.rectangle([cx - 48 * s, cy - 70 * s, cx + 48 * s, cy - 30 * s],
                    fill=YEL, outline=INK, width=w5)
        line([(0, 25), (0, 50)], fill=INK, width=8)
        line([(-32, 62), (32, 62)], fill=INK, width=8)
        C(0, -62, "★", 44, RED)
    elif kind == "sun":
        ell(-38, -38, 38, 38, fill=YEL, outline=INK, width=w5)
        for a in range(0, 360, 45):
            line([(48 * math.cos(math.radians(a)),
                   48 * math.sin(math.radians(a))),
                  (64 * math.cos(math.radians(a)),
                   64 * math.sin(math.radians(a)))], fill=ORANGE, width=7)
    elif kind == "ghost":
        d.pieslice([cx - 45 * s, cy - 65 * s, cx + 45 * s, cy + 25 * s],
                   180, 360, fill=WHITE, outline=INK, width=w5)
        d.rectangle([cx - 45 * s, cy - 20 * s, cx + 45 * s, cy + 45 * s],
                    fill=WHITE)
        for dx in (-30, 0, 30):
            d.polygon([(cx + (dx - 15) * s, cy + 45 * s),
                       (cx + (dx + 15) * s, cy + 45 * s),
                       (cx + dx * s, cy + 68 * s)], fill=WHITE, outline=INK)
        ell(-24, -30, -8, -12, fill=INK)
        ell(8, -30, 24, -12, fill=INK)
    elif kind == "loop":
        d.arc([cx - 52 * s, cy - 52 * s, cx + 52 * s, cy + 52 * s],
              40, 330, fill=RED, width=max(2, int(10 * s)))
        d.polygon([(cx + 52 * s, cy - 28 * s), (cx + 30 * s, cy - 52 * s),
                   (cx + 66 * s, cy - 58 * s)], fill=RED)
    elif kind == "calendar":
        box(-52, -55, 52, 58, r=8, fill=WHITE, outline=INK, width=w5)
        d.rectangle([cx - 52 * s, cy - 55 * s, cx + 52 * s, cy - 22 * s],
                    fill=RED)
        C(0, -8, "1", 56, INK)
    elif kind == "check":
        line([(-50, 5), (-15, 45), (55, -50)], fill=GREEN, width=14)
    elif kind == "cross":
        line([(-45, -45), (45, 45)], fill=RED, width=14)
        line([(45, -45), (-45, 45)], fill=RED, width=14)
    else:
        C(0, -55, "★", 100, YEL)


def card_layer(meta, w=400, font_family=None):
    """The info card, exactly the make_cards.py design (520x340).

    font_family=None keeps the B1 look; Family Drama passes
    "fredoka" so its cards match its captions/bubbles."""
    scale = w / 520.0
    im = Image.new("RGBA", (w, int(340 * scale)), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    fill = CREAM if meta["index"] % 2 == 0 else WHITE
    d.rounded_rectangle([14 * scale, 18 * scale, 500 * scale, 322 * scale],
                        radius=int(18 * scale), fill=fill, outline=INK,
                        width=max(2, int(5 * scale)))
    draw_icon(d, meta["icon"], 125 * scale, 140 * scale, scale)
    txt = meta["card"]
    f, _sz, _w = _fit(d, txt, 285 * scale, int(56 * scale) + 8,
                      family=font_family)
    b = d.textbbox((0, 0), txt, font=f)
    d.text((355 * scale - (b[2] - b[0]) / 2 - b[0], 92 * scale),
           txt, font=f, fill=INK)
    d.line([235 * scale, 215 * scale, 475 * scale, 215 * scale],
           fill=RED, width=max(2, int(6 * scale)))
    sub = meta["sub"] or meta["headline"]
    f2, _s2, _w2 = _fit(d, sub, 270 * scale, int(30 * scale) + 6,
                        family=font_family)
    b2 = d.textbbox((0, 0), sub, font=f2)
    d.text((355 * scale - (b2[2] - b2[0]) / 2 - b2[0], 235 * scale),
           sub, font=f2, fill=GREY)
    return im


# ------------------------------------------------------------------ actor
def _sketch(d, pts, fill=INK, width=7):
    """Ink line with a faint offset echo (hand-drawn feel)."""
    d.line([(x + 2, y + 2) for x, y in pts], fill=(190, 190, 185),
           width=max(2, width - 3))
    d.line(pts, fill=fill, width=width)


def _face(d, cx, cy, r, emotion):
    ex, ey = r * 0.36, cy - r * 0.08
    if emotion in ("tired", "asleep", "sad", "cold"):
        for sgn in (-1, 1):
            d.arc([cx + sgn * ex - r * 0.16, ey - r * 0.10,
                   cx + sgn * ex + r * 0.16, ey + r * 0.14],
                  15, 165, fill=INK, width=6)
    elif emotion in ("shocked", "worried", "guilty"):
        for sgn in (-1, 1):
            d.ellipse([cx + sgn * ex - r * 0.10, ey - r * 0.13,
                       cx + sgn * ex + r * 0.10, ey + r * 0.13],
                      fill=WHITE, outline=INK, width=4)
            d.ellipse([cx + sgn * ex - 5, ey - 5, cx + sgn * ex + 5,
                       ey + 5], fill=INK)
    else:
        for sgn in (-1, 1):
            d.ellipse([cx + sgn * ex - r * 0.07, ey - r * 0.11,
                       cx + sgn * ex + r * 0.07, ey + r * 0.11], fill=INK)
    # brows
    by = ey - r * 0.34
    if emotion in ("angry", "cold"):
        _sketch(d, [(cx - ex - r * .18, by - 8), (cx - ex + r * .18, by + 12)], width=6)
        _sketch(d, [(cx + ex + r * .18, by - 8), (cx + ex - r * .18, by + 12)], width=6)
    elif emotion in ("sad", "worried", "guilty"):
        _sketch(d, [(cx - ex - r * .18, by + 12), (cx - ex + r * .18, by - 8)], width=6)
        _sketch(d, [(cx + ex + r * .18, by + 12), (cx + ex - r * .18, by - 8)], width=6)
    else:
        for sgn in (-1, 1):
            d.arc([cx + sgn * ex - r * .18, by - 12,
                   cx + sgn * ex + r * .18, by + 16], 200, 340,
                  fill=INK, width=5)
    my = cy + r * 0.38
    if emotion in ("happy", "laughing", "hopeful"):
        d.pieslice([cx - r * .34, my - r * .30, cx + r * .34, my + r * .34],
                   10, 170, fill=(120, 50, 45), outline=INK, width=5)
        d.rectangle([cx - r * .34, my - r * .30, cx + r * .34, my - r * .05],
                    fill=WHITE)
        d.arc([cx - r * .34, my - r * .30, cx + r * .34, my + r * .34],
              10, 170, fill=INK, width=5)
    elif emotion in ("sad", "guilty", "worried"):
        d.arc([cx - r * .26, my, cx + r * .26, my + r * .42], 200, 340,
              fill=INK, width=6)
    elif emotion in ("shocked",):
        d.ellipse([cx - r * .13, my - r * .05, cx + r * .13, my + r * .30],
                  fill=(120, 50, 45), outline=INK, width=5)
    elif emotion in ("tired", "asleep"):
        d.ellipse([cx - r * .09, my, cx + r * .09, my + r * .18],
                  outline=INK, width=5)
        _center(d, cx + r * 1.05, cy - r * 1.15, "Z", int(r * .5), BLUE)
        _center(d, cx + r * 1.35, cy - r * 1.45, "Z", int(r * .38), BLUE)
    else:
        d.arc([cx - r * .24, my - r * .18, cx + r * .24, my + r * .22],
              20, 160, fill=INK, width=6)
    # cheek blush
    for sgn in (-1, 1):
        d.ellipse([cx + sgn * r * .58 - 20, cy + r * .22,
                   cx + sgn * r * .58 + 20, cy + r * .22 + 16],
                  fill=(250, 190, 180))


def _prop(d, kind, cx, cy, s=1.0):
    """Large prop beside the actor (the AI art's big object)."""
    if kind in ("phone", "infinity", "badge"):
        w, h = 210 * s, 400 * s
        d.rounded_rectangle([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2],
                            radius=int(34 * s), fill=WHITE, outline=INK,
                            width=8)
        d.rounded_rectangle([cx - w / 2 + 16 * s, cy - h / 2 + 16 * s,
                             cx + w / 2 - 16 * s, cy + h / 2 - 16 * s],
                            radius=int(24 * s), fill=(255, 226, 190))
        for i, col in enumerate((RED, YEL, BLUE, GREEN, PINK)):
            yy = cy - h / 2 + (70 + i * 68) * s
            _center(d, cx - 45 * s, yy, "♥", int(44 * s), col)
            d.line([cx + 5 * s, yy + 22 * s, cx + 65 * s, yy + 22 * s],
                   fill=GREY, width=6)
        if kind == "badge":
            d.ellipse([cx + w / 2 - 55 * s, cy - h / 2 - 35 * s,
                       cx + w / 2 + 35 * s, cy - h / 2 + 55 * s],
                      fill=RED, outline=INK, width=5)
            _center(d, cx + w / 2 - 10 * s, cy - h / 2 - 18 * s, "9",
                    int(52 * s), WHITE)
    elif kind == "brain":
        draw_icon(d, "brain", cx, cy, 3.4 * s)
        for dx, dy, col in ((-190, -170, YEL), (185, -150, RED),
                            (-170, 130, BLUE), (180, 140, GREEN)):
            _center(d, cx + dx * s, cy + dy * s, "✦", int(56 * s), col)
    elif kind == "clock":
        draw_icon(d, "clock", cx, cy, 3.6 * s)
    elif kind in ("coin", "cash"):
        for dx, dy in ((-90, 90), (80, 110), (0, 20)):
            draw_icon(d, "coin", cx + dx * s, cy + dy * s, 1.9 * s)
    elif kind == "chart":
        d.rounded_rectangle([cx - 230 * s, cy - 200 * s, cx + 230 * s,
                             cy + 200 * s], radius=int(18 * s),
                            fill=WHITE, outline=INK, width=7)
        draw_icon(d, "chartdown", cx, cy, 3.2 * s)
    elif kind == "book":
        draw_icon(d, "book", cx, cy, 3.4 * s)
    elif kind in ("bell", "belloff"):
        draw_icon(d, kind, cx, cy, 3.4 * s)
        for dx in (-210, 210):
            for i in range(3):
                d.arc([cx + (dx - 40 - i * 26) * s, cy - (70 + i * 26) * s,
                       cx + (dx + 40 + i * 26) * s, cy + (70 + i * 26) * s],
                      300, 60, fill=ORANGE, width=6)
    elif kind == "key":
        draw_icon(d, "key", cx, cy, 3.6 * s)
    elif kind == "cake":
        draw_icon(d, "cake", cx, cy, 3.6 * s)
    elif kind == "mirror":
        d.rounded_rectangle([cx - 150 * s, cy - 230 * s, cx + 150 * s,
                             cy + 230 * s], radius=int(20 * s),
                            fill=(215, 235, 245), outline=INK, width=8)
        d.ellipse([cx - 62 * s, cy - 130 * s, cx + 62 * s, cy - 6 * s],
                  fill=WHITE, outline=INK, width=6)
        _face(d, cx, cy - 68 * s, 58 * s, "sad")
        _sketch(d, [(cx, cy - 6 * s), (cx, cy + 130 * s)], width=7)
    elif kind == "trophy":
        draw_icon(d, "trophy", cx, cy, 3.6 * s)
    elif kind == "heart":
        draw_icon(d, "heart", cx, cy, 3.6 * s)
    elif kind == "gear":
        draw_icon(d, "gear", cx, cy, 3.4 * s)
    elif kind == "door":
        d.rectangle([cx - 130 * s, cy - 240 * s, cx + 130 * s,
                     cy + 240 * s], fill=(222, 190, 150), outline=INK,
                    width=8)
        d.rectangle([cx - 95 * s, cy - 200 * s, cx + 95 * s, cy - 30 * s],
                    outline=INK, width=5)
        d.rectangle([cx - 95 * s, cy + 10 * s, cx + 95 * s, cy + 200 * s],
                    outline=INK, width=5)
        d.ellipse([cx + 70 * s, cy - 14 * s, cx + 98 * s, cy + 14 * s],
                  fill=INK)
    elif kind == "moon":
        draw_icon(d, "moon", cx, cy, 3.6 * s)
        for dx, dy in ((-190, -160), (170, -190), (200, 60)):
            _center(d, cx + dx * s, cy + dy * s, "★", int(48 * s), YEL)
    elif kind == "slot":
        draw_icon(d, "slot", cx, cy, 3.6 * s)
    elif kind == "crowd":
        for dx, dy, sc in ((-150, 40, 1.0), (0, -30, 1.15), (150, 40, 1.0)):
            hx, hy = cx + dx * s, cy + dy * s
            r = 62 * sc * s
            d.ellipse([hx - r, hy - r, hx + r, hy + r], fill=WHITE,
                      outline=INK, width=6)
            _face(d, hx, hy, r * 0.92, "happy")
            _sketch(d, [(hx, hy + r), (hx, hy + r + 130 * sc * s)], width=7)
    elif kind == "comment":
        draw_icon(d, "comment", cx, cy, 3.6 * s)
    elif kind == "loop":
        draw_icon(d, "loop", cx, cy, 3.6 * s)
    elif kind == "calendar":
        draw_icon(d, "calendar", cx, cy, 3.6 * s)
    elif kind == "sun":
        draw_icon(d, "sun", cx, cy, 3.6 * s)
    elif kind == "ghost":
        draw_icon(d, "ghost", cx, cy, 3.6 * s)
    elif kind == "star":
        draw_icon(d, "star", cx, cy, 3.6 * s)
    else:  # question bubble
        d.ellipse([cx - 150 * s, cy - 190 * s, cx + 150 * s,
                   cy + 90 * s], fill=WHITE, outline=INK, width=7)
        d.ellipse([cx - 120 * s, cy + 110 * s, cx - 70 * s,
                   cy + 155 * s], fill=WHITE, outline=INK, width=6)
        d.ellipse([cx - 160 * s, cy + 165 * s, cx - 128 * s,
                   cy + 195 * s], fill=WHITE, outline=INK, width=5)
        _center(d, cx, cy - 150 * s, "?", int(190 * s), RED)


def actor_layer(meta, w=1080, h=820):
    """Stickman + prop on transparency, doodle ink style."""
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    pose, emotion = meta["pose"], meta["emotion"]
    ground = h - 60
    cx = int(w * 0.38)
    head_r = 148
    head_cy = 235
    neck = head_cy + head_r - 8
    hip = neck + 215
    # prop first (behind arm reach), right side
    _prop(d, meta["prop"], int(w * 0.76), 360, 1.0)
    # legs
    if pose == "kick":
        _sketch(d, [(cx, hip), (cx - 70, ground)], width=9)
        _sketch(d, [(cx, hip), (cx + 190, hip + 60), (cx + 300, hip + 10)],
                width=9)
        feet = [(cx - 70, ground), (cx + 300, hip + 10)]
    elif pose == "step":
        _sketch(d, [(cx, hip), (cx - 120, ground)], width=9)
        _sketch(d, [(cx, hip), (cx + 130, ground - 6)], width=9)
        feet = [(cx - 120, ground), (cx + 130, ground - 6)]
    elif pose == "celebrate":
        _sketch(d, [(cx, hip), (cx - 95, ground)], width=9)
        _sketch(d, [(cx, hip), (cx + 95, ground)], width=9)
        feet = [(cx - 95, ground), (cx + 95, ground)]
    else:
        _sketch(d, [(cx, hip), (cx - 80, ground)], width=9)
        _sketch(d, [(cx, hip), (cx + 85, ground)], width=9)
        feet = [(cx - 80, ground), (cx + 85, ground)]
    for fx, fy in feet:  # shoes
        d.rounded_rectangle([fx - 14, fy - 16, fx + 52, fy + 4],
                            radius=10, fill=RED, outline=INK, width=4)
    # torso
    lean = 26 if pose == "tired" else 0
    _sketch(d, [(cx + lean, neck), (cx, hip)], width=10)
    shoulder = (cx + lean, neck + 42)
    # arms by pose
    if pose in ("tap", "hold"):
        _sketch(d, [shoulder, (cx + 190, neck + 130),
                    (cx + 300, neck + 105)], width=9)
        _sketch(d, [shoulder, (cx - 120, neck + 170)], width=9)
        hand = (cx + 300, neck + 105)
    elif pose == "point":
        _sketch(d, [shoulder, (cx + 265, neck + 55)], width=9)
        _sketch(d, [shoulder, (cx - 115, neck + 175)], width=9)
        hand = (cx + 265, neck + 55)
    elif pose == "celebrate":
        _sketch(d, [shoulder, (cx - 175, neck - 130)], width=9)
        _sketch(d, [shoulder, (cx + 185, neck - 140)], width=9)
        hand = (cx + 185, neck - 140)
    elif pose == "think":
        _sketch(d, [shoulder, (cx + 130, neck + 150),
                    (cx + 62, head_cy + head_r - 30)], width=9)
        _sketch(d, [shoulder, (cx - 120, neck + 170)], width=9)
        hand = (cx + 62, head_cy + head_r - 30)
    elif pose == "kick":
        _sketch(d, [shoulder, (cx - 180, neck + 60)], width=9)
        _sketch(d, [shoulder, (cx + 170, neck + 130)], width=9)
        hand = (cx + 170, neck + 130)
    else:  # step / tired
        _sketch(d, [shoulder, (cx - 130, neck + 185)], width=9)
        _sketch(d, [shoulder, (cx + 135, neck + 180)], width=9)
        hand = (cx + 135, neck + 180)
    d.ellipse([hand[0] - 17, hand[1] - 17, hand[0] + 17, hand[1] + 17],
              fill=WHITE, outline=INK, width=5)
    # head
    hx = cx + lean
    d.ellipse([hx - head_r, head_cy - head_r, hx + head_r,
               head_cy + head_r], fill=WHITE, outline=INK, width=8)
    d.arc([hx - head_r + 10, head_cy - head_r + 10, hx + head_r - 10,
           head_cy + head_r - 10], 100, 250, fill=(200, 200, 195), width=4)
    _face(d, hx, head_cy, head_r, emotion)
    # doodles are NOT baked in: draw_frame pops them in at narration
    # beats (see _doodles), like elements arriving with the voice.
    # ground scribble
    for i in range(7):
        y = ground + 16 + i * 4
        d.line([cx - 260 + i * 22, y, cx + 330 - i * 16, y],
               fill=(205, 205, 198), width=3)
    return im


# ------------------------------------------------------------------ frame
def _clamp01(x):
    return min(1.0, max(0.0, x))


def _ease_out(x):
    x = _clamp01(x)
    return 1.0 - (1.0 - x) ** 3


def _ease_back(x, s=1.9):
    """Ease-out with overshoot — the pop/float-in feel."""
    x = _clamp01(x)
    return 1.0 + (s + 1.0) * (x - 1.0) ** 3 + s * (x - 1.0) ** 2


def _fade(layer, alpha):
    if alpha >= 0.99:
        return layer
    out = layer.copy()
    out.putalpha(out.getchannel("A").point(lambda a: int(a * alpha)))
    return out


def _text_layer(text, font, color):
    """RGBA layer with just the text, tight-cropped."""
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    b = probe.textbbox((0, 0), text, font=font)
    im = Image.new("RGBA", (b[2] - b[0] + 8, b[3] - b[1] + 8),
                   (0, 0, 0, 0))
    ImageDraw.Draw(im).text((4 - b[0], 4 - b[1]), text, font=font,
                            fill=color + (255,))
    return im


# emotion -> doodle marks that pop in around the actor at beats
_DOODLES = {
    "happy": [("✦", YEL), ("♥", RED), ("✦", BLUE), ("★", ORANGE)],
    "laughing": [("✦", YEL), ("♥", RED), ("★", ORANGE), ("✦", BLUE)],
    "hopeful": [("✦", YEL), ("★", ORANGE), ("♥", RED)],
    "celebrate": [("✦", YEL), ("★", ORANGE), ("♥", RED), ("✦", BLUE)],
    "worried": [("☂", BLUE), ("!", RED), ("☂", BLUE)],
    "shocked": [("!", RED), ("✦", YEL), ("!", RED)],
    "guilty": [("☂", BLUE), ("…", GREY), ("☂", BLUE)],
    "sad": [("☂", BLUE), ("…", GREY)],
    "tearful": [("☂", BLUE), ("☂", BLUE), ("…", GREY)],
    "tired": [("Z", BLUE), ("z", BLUE), ("…", GREY)],
    "cold": [("…", GREY), ("✦", BLUE)],
    "angry": [("✦", RED), ("!", RED)],
    "neutral": [("✦", YEL), ("?", BLUE), ("✦", BLUE)],
    "think": [("?", BLUE), ("✦", YEL), ("?", BLUE)],
}
_DOODLE_POS = [(-330, 60), (-285, 300), (95, 40), (-350, 520), (140, 330)]


def _beat_times(shot, local_dur):
    """Narration beat times (shot-local) from word timings: clause
    starts after punctuation; falls back to shot fractions."""
    words = shot.get("words") or []
    beats = []
    for i, w in enumerate(words):
        if i and words[i - 1]["text"][-1:] in "、。？！,.!?;:":
            beats.append(w["start"] - shot["start"])
    if not beats:
        beats = [local_dur * f for f in (0.3, 0.55, 0.8)]
    return beats


def _card_word_time(shot, meta):
    """Shot-local time the card word is spoken (card entrance sync)."""
    words = shot.get("words") or []
    tokens = [re.sub(r"[^\w぀-ヿ一-鿿]", "", t).lower()
              for t in re.split(r"\s+", meta["card"]) if t]
    for w in words:
        wt = re.sub(r"[^\w぀-ヿ一-鿿]", "", w["text"]).lower()
        if wt and any(wt == tok or wt in tok or tok in wt
                      for tok in tokens if tok):
            return w["start"] - shot["start"]
    return None


def draw_frame(tl, t, text_settings):
    """One B1 frame at time t (seconds). tl['b1'] from build_timeline."""
    canvas = tuple(tl.get("canvas") or (1920, 1080))
    cw, ch = canvas
    portrait = ch > cw
    im = Image.new("RGB", canvas, BG)
    d = ImageDraw.Draw(im)
    for gx in range(0, cw, 96):      # faint paper grid
        d.line([gx, 0, gx, ch], fill=(243, 243, 238), width=1)
    for gy in range(0, ch, 96):
        d.line([0, gy, cw, gy], fill=(243, 243, 238), width=1)
    shots = tl["b1"]["shots"]
    shot = shots[-1]
    for s in shots:
        if s["start"] <= t < s["end"]:
            shot = s
            break
    meta = shot["meta"]
    local = t - shot["start"]
    dur = max(0.1, shot["end"] - shot["start"])
    family = (text_settings or {}).get("font")

    if meta["endcard"]:
        f, _sz, _w = _fit(d, meta["text"], cw - 240, 92, family)
        layer = _text_layer(meta["text"], f, INK)
        p = _ease_back(local / 0.45)
        if p < 1.0:
            nw = max(8, int(layer.width * (0.85 + 0.15 * p)))
            layer = _fade(layer.resize(
                (nw, int(layer.height * nw / layer.width)),
                Image.BILINEAR), _clamp01(local / 0.3))
        im.paste(layer, (int(cw / 2 - layer.width / 2),
                         int(ch / 2 - layer.height / 2)), layer)
        return im

    if portrait:
        hx, hy, hmax, hsize = 70, 80, cw - 140, 76
        card_x, card_y, card_w = 70, 360, 470
        actor_box = (40, 700, cw - 80, 760)
        cap_y, cap_size = ch - 190, 54
    else:
        hx, hy, hmax, hsize = 145, 138, 560, 80
        card_x, card_y, card_w = 155, 432, 400
        actor_box = (660, 55, 1180, 900)
        cap_y, cap_size = ch - 128, 48

    # headline slides/fades in, red underline draws in, sub follows —
    # elements arrive with the narration, not all present at frame 0
    f, _sz, hw = _fit(d, meta["headline"], hmax, hsize, family)
    hp = _ease_out(local / 0.35)
    hlayer = _fade(_text_layer(meta["headline"], f, INK),
                   _clamp01(local / 0.25))
    im.paste(hlayer, (int(hx - 46 * (1 - hp)), hy), hlayer)
    prog = _ease_out((local - 0.1) / 0.6)
    uw = min(hmax - 40, max(150, hw)) * prog
    if uw > 4:
        d.line([hx, hy + hsize + 34, hx + uw, hy + hsize + 30],
               fill=RED, width=7)
        d.ellipse([hx + uw - 6, hy + hsize + 24, hx + uw + 6,
                   hy + hsize + 36], fill=RED)
    if meta["sub"]:
        f2, _s2, _w2 = _fit(d, meta["sub"], hmax, 44, family)
        sp = _ease_out((local - 0.18) / 0.4)
        if sp > 0:
            slayer = _fade(_text_layer(meta["sub"], f2, GREY),
                           _clamp01((local - 0.18) / 0.3))
            im.paste(slayer, (hx + 3, int(hy + hsize + 58
                                           + 22 * (1 - sp))), slayer)

    # card FLOATS in at its spoken word (original manifest keys:
    # from lower-right, smaller, transparent -> settled), with
    # overshoot pop + growing shadow, then holds still
    card_at = _card_word_time(shot, meta)
    if card_at is None:
        card_at = 0.3
    card_at = min(max(card_at - 0.05, 0.2), max(0.2, dur - 0.55))
    if local >= card_at:
        p = _clamp01((local - card_at) / 0.45)
        e = _ease_back(p)
        card = _cached_card(meta, card_w)
        scale = 0.8 + 0.2 * e
        nw = max(8, int(card_w * scale))
        nh = int(card.height * nw / card_w)
        cxp = card_x + card_w / 2 + 34 * (1 - e)
        cyp = card_y + card.height / 2 + 48 * (1 - e)
        if p < 1.0:                     # soft shadow grows in
            sh = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
            ImageDraw.Draw(sh).rounded_rectangle(
                [6, 10, nw - 6, nh - 2], radius=18,
                fill=(60, 55, 40, int(70 * p)))
            im.paste(sh, (int(cxp - nw / 2), int(cyp - nh / 2 + 10)), sh)
        card = _fade(card.resize((nw, nh), Image.BILINEAR),
                     _clamp01(p / 0.55))
        im.paste(card, (int(cxp - nw / 2), int(cyp - nh / 2)), card)

    # actor: quick settle-in, then STEPPED forward translation at
    # narration beats (original action keys) — no sway/rotation
    beats = _beat_times(shot, dur)
    dx_total = 52 if meta["pose"] == "kick" else 38
    steps = [b for b in beats if 0.25 < b < dur - 0.15][:2] \
        or [dur * 0.45, dur * 0.78]
    dx = 0.0
    for i, b in enumerate(steps):
        dx += (dx_total / len(steps)) * _ease_out((local - b) / 0.22)
    settle = 40 * (1 - _ease_out(local / 0.35))
    ax, ay, aw, ah = actor_box
    art = _cached_art_path(meta["art_path"]) if meta.get("art_path") \
        else _cached_art(meta["art"]) if meta.get("art") else None
    if art is not None:
        # REAL B1 scene illustration, large on the right; pop/slide-in
        # at line start, then stepped translation at beats (no sway)
        p = _clamp01(local / 0.45)
        e = _ease_back(p)
        scale = min(aw / art.width, ah / art.height) * (0.92 + 0.08 * e)
        nw, nh = max(8, int(art.width * scale)), max(8, int(art.height * scale))
        layer = _fade(art.resize((nw, nh), Image.LANCZOS),
                      _clamp01(p / 0.5))
        px = int(ax + (aw - nw) / 2 + dx + settle)
        py = int(ay + (ah - nh) / 2 + 26 * (1 - e))
        im.paste(layer, (px, py), layer)
    else:
        actor = _cached_actor(meta)
        actor = actor.resize((aw, ah), Image.BILINEAR)
        im.paste(actor, (int(ax + dx + settle), ay), actor)

    # doodle marks pop in staggered at beats around the actor
    marks = _DOODLES.get(meta["emotion"], _DOODLES["neutral"])
    sx = aw / 1080.0
    for i, (ch, col) in enumerate(marks):
        at = beats[i % len(beats)] + 0.12 * i if beats else 0.4 + 0.3 * i
        p = _clamp01((local - at) / 0.3)
        if p <= 0:
            continue
        e = _ease_back(p, s=2.4)
        size = max(10, int(52 * sx * (0.4 + 0.6 * e)))
        ddx, ddy = _DOODLE_POS[i % len(_DOODLE_POS)]
        mx = ax + dx + settle + (410 + ddx) * sx
        my = ay + ddy * (ah / 820.0)
        layer = _fade(_text_layer(ch, _font(size, ch), col),
                      _clamp01(p / 0.5))
        im.paste(layer, (int(mx - layer.width / 2),
                         int(my - layer.height / 2)), layer)

    # caption chunk (plain ink, no background) synced to voice
    if (text_settings or {}).get("enabled", True):
        for cap in tl["b1"]["captions"]:
            if cap["start"] <= t < cap["end"]:
                color = (text_settings or {}).get("text_color") or INK
                if isinstance(color, str) and color.startswith("#"):
                    color = tuple(int(color[i:i + 2], 16)
                                  for i in (1, 3, 5))
                if tuple(color) == (255, 255, 255):
                    color = INK     # B1 caption is ink on paper
                size = int((text_settings or {}).get("font_size") or cap_size)
                size = min(max(size, 36), 72)
                f3, _s3, _w3 = _fit(d, cap["text"], cw - 220, size, family)
                # caption chunk pops in with its spoken words
                cp = _clamp01((t - cap["start"]) / 0.16)
                layer = _fade(_text_layer(cap["text"], f3, tuple(color)),
                              cp)
                im.paste(layer,
                         (int(cw / 2 - layer.width / 2),
                          int(cap_y + 14 * (1 - _ease_out(cp)))),
                         layer)
                break
    return im


_actor_cache = {}
_card_cache = {}


def _cached_actor(meta):
    key = (meta["prop"], meta["emotion"], meta["pose"])
    if key not in _actor_cache:
        if len(_actor_cache) > 64:
            _actor_cache.clear()
        _actor_cache[key] = actor_layer(meta)
    return _actor_cache[key]


def _cached_card(meta, w):
    key = (meta["icon"], meta["card"], meta["sub"], meta["index"] % 2, w)
    if key not in _card_cache:
        if len(_card_cache) > 128:
            _card_cache.clear()
        _card_cache[key] = card_layer(meta, w)
    return _card_cache[key]
