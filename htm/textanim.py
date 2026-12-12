"""B1-style narration captions + clean speech/thought bubbles.

Family Drama now uses the same text design as the proven B1 videos:
a short caption *chunk* (not one-word karaoke) appears as one clean,
bold ink line, pops/fades/slides in with its spoken words, and a red
accent rule draws underneath as the chunk is spoken.  The dashboard
controls still work: on/off, drag position (x/y %), text colour,
accent colour, font and size.  ``words_per_phrase`` caps chunk length.

Dialogue/thought bubbles use the same clean ink-on-cream language as
the B1 info cards: soft shadow, rounded cream body, ink outline and a
small red accent.  Thought bubbles keep trailing circles.
"""
import math
import re

from PIL import Image, ImageDraw, ImageFilter

from . import fonts
from .rig import W, H, INK

B1_INK = (37, 35, 31)
B1_RED = (236, 67, 56)
B1_CREAM = (255, 250, 238)

DEFAULT_SETTINGS = dict(
    enabled=True, font_size=48, max_width=1500, words_per_phrase=7,
    spoken_color=B1_RED, text_color=B1_INK,
    outline_width=5, pop_scale=1.03, bottom_y=982,
    canvas_w=1920, canvas_h=1080,
    # Subtitle controls (dashboard main view): anchor = caption-block
    # centre as % of frame, so one position works for 16:9 and 9:16.
    # Default = B1 look: bottom-centre, bold ink, red accent rule.
    x_pct=50.0, y_pct=91.5, font=fonts.DEFAULT_FONT,
    style="b1_caption",
)


def _rgb(value, fallback):
    """'#rrggbb' or (r,g,b) -> (r,g,b)."""
    if isinstance(value, str) and value.startswith("#") and len(value) == 7:
        try:
            return tuple(int(value[i:i + 2], 16) for i in (1, 3, 5))
        except ValueError:
            return fallback
    if isinstance(value, (list, tuple)) and len(value) == 3:
        return tuple(int(v) for v in value)
    return fallback


def _clamp01(x):
    return min(1.0, max(0.0, x))


def _ease_out(x):
    x = _clamp01(x)
    return 1.0 - (1.0 - x) ** 3


def _ease_back(x, s=1.65):
    x = _clamp01(x)
    return 1.0 + (s + 1.0) * (x - 1.0) ** 3 + s * (x - 1.0) ** 2


def caption_chunks(words, max_words=7, max_chars=42):
    """Chunk timed words exactly like B1 captions.

    Split at punctuation once the chunk is long enough, otherwise at
    the character/word cap.  Japanese/Bangla text uses a tighter
    character cap and no artificial spaces for Japanese.
    """
    if not words:
        return []
    joined = "".join(w["text"] for w in words)
    japanese = bool(re.search(r"[぀-ヿ一-鿿]", joined))
    joiner = "" if japanese else " "
    if japanese:
        max_chars = min(max_chars, 26)
    max_words = max(3, int(max_words or 7))
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        txt = joiner.join(x["text"] for x in cur)
        punct = w["text"][-1:] in "、。？！,.!?;:"
        if (punct and len(txt) >= 8) or len(txt) >= max_chars \
                or len(cur) >= max_words:
            chunks.append(cur)
            cur = []
    if cur:
        if chunks and len(joiner.join(x["text"] for x in cur)) < 6 \
                and len(chunks[-1]) + len(cur) <= max_words + 2:
            chunks[-1] += cur
        else:
            chunks.append(cur)
    return chunks


def phrases_for(words, max_words=7):
    """Backward-compatible name used by older callers/tests."""
    return caption_chunks(words, max_words=max_words)


class TextAnimator:
    """B1 caption chunks synced to narration word timings."""

    def __init__(self, settings=None):
        self.s = dict(DEFAULT_SETTINGS)
        if settings:
            self.s.update(settings)
        self.s["text_color"] = _rgb(self.s.get("text_color"), B1_INK)
        self.s["spoken_color"] = _rgb(self.s.get("spoken_color"), B1_RED)
        if self.s.get("font") not in fonts.FONT_FAMILIES:
            self.s["font"] = fonts.DEFAULT_FONT
        cw, ch = self.s["canvas_w"], self.s["canvas_h"]
        margin = 24
        self.anchor_x = min(max(self.s["x_pct"] / 100.0 * cw, margin),
                            cw - margin)
        self.anchor_y = min(max(self.s["y_pct"] / 100.0 * ch,
                                self.s["font_size"] * 0.85),
                            ch - self.s["font_size"] * 0.85)
        # list of (words, layout, end_time); layout is a dict so the
        # timeline can serialize/restore it without word-by-word rows.
        self.phrases = []
        self._layer_cache = {}

    def add_line(self, words, line_end, next_start):
        """words: timed word dicts (text/start/end, absolute times)."""
        if not self.s["enabled"] or not words:
            return
        for chunk in caption_chunks(words, self.s["words_per_phrase"]):
            layout = self._layout(chunk)
            end = min(chunk[-1]["end"] + 0.22, line_end + 0.22)
            if next_start is not None and next_start - chunk[0]["start"] > 0.3:
                end = min(end, next_start - 0.03)
            self.phrases.append((chunk, layout, end))

    def _join(self, words):
        joined = "".join(w["text"] for w in words)
        if re.search(r"[぀-ヿ一-鿿]", joined):
            return joined
        return " ".join(w["text"] for w in words)

    def _layout(self, chunk):
        """Fit one chunk, wrapping to two balanced rows only if needed."""
        probe = ImageDraw.Draw(Image.new("RGB", (4, 4)))
        base = int(self.s["font_size"])
        text = self._join(chunk)
        for size in (base, int(base * 0.92), int(base * 0.84),
                     int(base * 0.76)):
            fnt = fonts.load_font(size, self.s["font"])
            width = probe.textlength(text, font=fnt)
            if width <= self.s["max_width"]:
                return dict(font=fnt, size=size, rows=[text],
                            widths=[width])
            # Two rows, split near the middle word boundary.
            best = None
            for i in range(1, len(chunk)):
                rows = [self._join(chunk[:i]), self._join(chunk[i:])]
                widths = [probe.textlength(r, font=fnt) for r in rows]
                if max(widths) <= self.s["max_width"]:
                    score = abs(widths[0] - widths[1])
                    if best is None or score < best[0]:
                        best = (score, rows, widths)
            if best:
                return dict(font=fnt, size=size, rows=best[1],
                            widths=best[2])
        # Last resort: smallest size, two rows (never crash a build).
        size = max(28, int(base * 0.68))
        fnt = fonts.load_font(size, self.s["font"])
        mid = max(1, len(chunk) // 2)
        rows = [self._join(chunk[:mid]), self._join(chunk[mid:])]
        return dict(font=fnt, size=size, rows=rows,
                    widths=[probe.textlength(r, font=fnt) for r in rows])

    def draw(self, im, t):
        for idx, (chunk, layout, end) in enumerate(self.phrases):
            start = chunk[0]["start"]
            if not (start - 0.02 <= t <= end):
                continue
            # Quantize animation progress so layer caching stays useful.
            p_in = _clamp01((t - start) / 0.18)
            p_out = _clamp01((end - t) / 0.16)
            progress = _clamp01((t - start) /
                                max(0.05, chunk[-1]["end"] - start))
            key = (idx, round(p_in, 2), round(p_out, 2),
                   round(progress, 2))
            layer = self._layer_cache.get(key)
            if layer is None:
                if len(self._layer_cache) > 900:
                    self._layer_cache.clear()
                layer = self._render_layer(chunk, layout, p_in, p_out,
                                           progress)
                self._layer_cache[key] = layer
            img, offset = layer
            im.paste(img, offset, img)
            return

    def _render_layer(self, chunk, layout, p_in, p_out, progress):
        size = layout["size"]
        rows, widths = layout["rows"], layout["widths"]
        row_h = int(size * 1.22)
        block_w = int(max(widths)) + 56
        block_h = row_h * len(rows) + 34
        # Extra room for the soft shadow / pop scale.
        pad = 34
        layer = Image.new("RGBA", (block_w + pad * 2, block_h + pad * 2),
                          (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        x0, y0 = pad, pad
        # Very light warm paper wash: B1 captions sit on paper; in a
        # coloured room this keeps ink text clean without a heavy pill.
        wash_alpha = 212
        shadow = Image.new("RGBA", layer.size, (0, 0, 0, 0))
        sd = ImageDraw.Draw(shadow)
        sd.rounded_rectangle([x0 + 4, y0 + 8, x0 + block_w - 4,
                              y0 + block_h], radius=24,
                             fill=(54, 42, 28, 74))
        shadow = shadow.filter(ImageFilter.GaussianBlur(9))
        layer.alpha_composite(shadow)
        d = ImageDraw.Draw(layer)
        d.rounded_rectangle([x0, y0, x0 + block_w, y0 + block_h],
                            radius=24, fill=B1_CREAM + (wash_alpha,),
                            outline=(255, 255, 255, 118), width=2)
        fnt = layout["font"]
        text_color = tuple(self.s["text_color"]) + (255,)
        for i, (row, width) in enumerate(zip(rows, widths)):
            cx = x0 + block_w / 2
            cy = y0 + 15 + row_h * i + row_h / 2
            # Soft halo first, then clean ink text (no thick karaoke
            # outline, no per-word colour change).
            d.text((cx, cy + 2), row, font=fnt,
                   fill=(255, 255, 255, 150), anchor="mm",
                   stroke_width=3, stroke_fill=(255, 255, 255, 130))
            d.text((cx, cy), row, font=fnt, fill=text_color, anchor="mm")
        # Red B1 accent rule draws in as the chunk is spoken.  The
        # dashboard "spoken colour" control drives this accent.
        accent = tuple(self.s["spoken_color"]) + (255,)
        rule_w = min(block_w - 72, max(90, int(max(widths) * 0.72)))
        rule_x = x0 + (block_w - rule_w) / 2
        rule_y = y0 + block_h - 13
        d.line([rule_x, rule_y, rule_x + rule_w, rule_y],
               fill=(190, 178, 160, 120), width=5)
        drawn = rule_w * _ease_out(progress)
        if drawn > 3:
            d.line([rule_x, rule_y, rule_x + drawn, rule_y],
                   fill=accent, width=6)
            r = 5
            d.ellipse([rule_x + drawn - r, rule_y - r,
                       rule_x + drawn + r, rule_y + r], fill=accent)

        alpha = min(_clamp01(p_in / 0.65), p_out)
        scale = 0.965 + 0.035 * _ease_back(p_in)
        if scale != 1.0:
            nw = max(8, int(layer.width * scale))
            nh = max(8, int(layer.height * scale))
            layer = layer.resize((nw, nh), Image.BILINEAR)
        if alpha < 0.99:
            layer = fade(layer, round(alpha, 2))
        slide_y = int(18 * (1 - _ease_out(p_in)))
        offset = (int(self.anchor_x - layer.width / 2),
                  int(self.anchor_y - layer.height / 2) + slide_y)
        # Clamp the whole caption inside the frame.
        offset = (min(max(offset[0], 8),
                      max(8, self.s["canvas_w"] - layer.width - 8)),
                  min(max(offset[1], 8),
                      max(8, self.s["canvas_h"] - layer.height - 8)))
        return layer, offset


_bubble_font = None


def _font_bubble(size=38):
    # Via fonts.load_font: cross-platform candidates with fallback,
    # never raises. (Hardcoded Linux paths here crashed Windows builds
    # with "OSError: cannot open resource" on the first bubble.)
    global _bubble_font
    if _bubble_font is None:
        _bubble_font = fonts.load_font(size, oblique=True)
    return _bubble_font


def bubble_layer(kind, text, cx, cy, tail, canvas_w=W, canvas_h=H):
    """Clean B1-style speech/thought bubble on a transparent layer."""
    layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    fnt = _font_bubble()
    # Wrap to a readable measure; long thoughts get balanced lines.
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > 32 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    tw = max(d.textlength(l, font=fnt) for l in lines)
    bw, bh = tw + 104, 72 + 50 * len(lines)
    cx = max(bw / 2 + 18, min(canvas_w - bw / 2 - 18, cx))
    cy = max(bh / 2 + 18, min(canvas_h - bh / 2 - 18, cy))
    box = [cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2]
    tx, ty = tail

    # Soft shadow, offset down-right (drawn before tail/body).
    shadow = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shadow)
    sd.rounded_rectangle([box[0] + 5, box[1] + 10, box[2] + 5,
                          box[3] + 10], radius=42, fill=(54, 42, 28, 82))
    layer.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(10)))
    d = ImageDraw.Draw(layer)

    if kind == "speech":
        # Tail anchored toward the speaker, cream fill + ink edges.
        base_y = box[3] - 5
        spread = min(58, bw * 0.16)
        anchor_x = min(max(tx, box[0] + 54), box[2] - 54)
        d.polygon([(anchor_x - spread, base_y),
                   (anchor_x + spread, base_y), (tx, ty)],
                  fill=B1_CREAM + (255,))
        d.line([(anchor_x - spread, base_y), (tx, ty)],
               fill=INK + (255,), width=3)
        d.line([(anchor_x + spread, base_y), (tx, ty)],
               fill=INK + (255,), width=3)
    d.rounded_rectangle(box, radius=42, fill=B1_CREAM + (255,),
                        outline=INK + (255,), width=3)
    # Small red B1 accent tick at the top-left of the bubble.
    d.line([box[0] + 34, box[1] + 18, box[0] + 82, box[1] + 18],
           fill=B1_RED + (255,), width=6)
    d.ellipse([box[0] + 78, box[1] + 13, box[0] + 88, box[1] + 23],
              fill=B1_RED + (255,))
    if kind == "thought":
        # Trailing circles from bubble toward the thinker's head.
        for frac, r in ((0.30, 18), (0.58, 13), (0.82, 9)):
            ox = cx + (tx - cx) * frac - 34 * (1 - frac)
            oy = box[3] + (ty - box[3]) * frac
            d.ellipse([ox - r, oy - r, ox + r, oy + r],
                      fill=B1_CREAM + (255,), outline=INK + (255,),
                      width=3)
    for i, line in enumerate(lines):
        d.text((cx, cy + 8 + (i - (len(lines) - 1) / 2) * 50), line,
               font=fnt, fill=B1_INK + (255,), anchor="mm")
    bbox = layer.getbbox()
    if bbox:
        return layer.crop(bbox), (bbox[0], bbox[1])
    return layer, (0, 0)


def fade(layer, alpha):
    if alpha >= 0.99:
        return layer
    out = layer.copy()
    a = out.split()[3].point(lambda v: int(v * alpha))
    out.putalpha(a)
    return out
