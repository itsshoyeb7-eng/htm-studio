"""Narration text animation + speech/thought bubbles.

Narration: big bold bottom-center text, white + black outline, NO
background/pill, popping in word by word, spoken word yellow with a slight
scale pop. Dialogue = speech bubble, thought = thought bubble with
trailing circles. Layout/timing machinery from expr_render_v2.py, with
layer caches so frame rendering stays fast.
"""
import math

from PIL import Image, ImageDraw

from .fonts import font_path, load_font
from .rig import W, H, INK

# Kept for compatibility; load_font() is the cross-platform entry point.
FONT_PATH = font_path()
FONT_OBLIQUE = font_path(oblique=True)

DEFAULT_SETTINGS = dict(
    enabled=True, font_size=58, max_width=1520, words_per_phrase=8,
    spoken_color=(255, 213, 0), text_color=(255, 255, 255),
    outline_width=7, pop_scale=1.08, bottom_y=1002,
    canvas_w=1920, canvas_h=1080,
)


def phrases_for(words, max_words=8):
    """Split a line's timed words into sentence phrases (<= max_words)."""
    sentences, cur = [], []
    for w in words:
        cur.append(w)
        if w["text"] and w["text"][-1] in ".!?":
            sentences.append(cur)
            cur = []
    if cur:
        sentences.append(cur)
    out = []
    for sent in sentences:
        if len(sent) <= max_words:
            out.append(sent)
        else:
            nch = math.ceil(len(sent) / (max_words - 1))
            per = math.ceil(len(sent) / nch)
            for i in range(0, len(sent), per):
                out.append(sent[i:i + per])
    return out


class TextAnimator:
    def __init__(self, settings=None):
        self.s = dict(DEFAULT_SETTINGS)
        if settings:
            self.s.update(settings)
        self.phrases = []        # list of (words, layout, end_time)
        self._layer_cache = {}

    def add_line(self, words, line_end, next_start):
        """words: timed word dicts (text/start/end, absolute times)."""
        if not self.s["enabled"] or not words:
            return
        for ph in phrases_for(words, self.s["words_per_phrase"]):
            layout = self._layout(ph)
            end = min(ph[-1]["end"] + 0.28, line_end + 0.28)
            if next_start is not None:
                end = min(end, next_start - 0.04) if next_start - ph[0]["start"] > 0.3 else end
            self.phrases.append((ph, layout, end))

    def _layout(self, ph):
        tmp = ImageDraw.Draw(Image.new("RGB", (4, 4)))
        base = self.s["font_size"]
        for size in (base, int(base * 0.9), int(base * 0.8)):
            fnt = load_font(size)
            widths = [tmp.textlength(w["text"], font=fnt) for w in ph]
            space = tmp.textlength(" ", font=fnt) * 1.9 + 10
            total = sum(widths) + space * (len(ph) - 1)
            if total <= self.s["max_width"]:
                rows, x = [[]], (self.s["canvas_w"] - total) / 2
                for w, ww in zip(ph, widths):
                    rows[0].append((w, x, ww))
                    x += ww + space
                return fnt, size, rows
            best, acc = 1, 0
            for i, ww in enumerate(widths[:-1]):
                acc += ww + space
                cur_best = sum(widths[:best]) + space * (best - 1)
                if abs(acc - total / 2) < abs(cur_best - total / 2):
                    best = i + 1
            rows = []
            for part in (list(zip(ph, widths))[:best],
                         list(zip(ph, widths))[best:]):
                tw = sum(ww for _, ww in part) + space * (len(part) - 1)
                if tw > self.s["max_width"] + 40:
                    break
                row, x = [], (W - tw) / 2
                for w, ww in part:
                    row.append((w, x, ww))
                    x += ww + space
                rows.append(row)
            if len(rows) == 2:
                return fnt, size, rows
        raise RuntimeError(f"phrase too wide: {[w['text'] for w in ph]}")

    def draw(self, im, t):
        for idx, (ph, (fnt, size, rows), end) in enumerate(self.phrases):
            if not (ph[0]["start"] - 0.02 <= t <= end):
                continue
            started = [w for row in rows for (w, x, ww) in row
                       if t >= w["start"] - 0.02]
            cur_idx = len(started) - 1
            key = (idx, cur_idx)
            layer = self._layer_cache.get(key)
            if layer is None:
                layer = self._render_layer(ph, fnt, size, rows, cur_idx)
                self._layer_cache[key] = layer
            img, offset = layer
            im.paste(img, offset, img)
            return

    @property
    def _strip_y(self):
        return self.s["bottom_y"] - 122

    def _render_layer(self, ph, fnt, size, rows, cur_idx):
        layer = Image.new("RGBA", (self.s["canvas_w"],
                                   self.s["canvas_h"] - self._strip_y),
                          (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        by = self.s["bottom_y"] - self._strip_y
        ys = [by] if len(rows) == 1 else [by - 44, by + 24]
        flat = [(w, x, ww, y) for row, y in zip(rows, ys) for (w, x, ww) in row]
        for i, (w, x, ww, y) in enumerate(flat):
            if i > cur_idx:
                continue
            if i == cur_idx:
                pad = 26
                tile = Image.new("RGBA", (int(ww) + 2 * pad, size + 2 * pad),
                                 (0, 0, 0, 0))
                td = ImageDraw.Draw(tile)
                td.text((pad, pad), w["text"], font=fnt,
                        fill=tuple(self.s["spoken_color"]) + (255,),
                        stroke_width=self.s["outline_width"],
                        stroke_fill=(0, 0, 0, 255))
                ps = self.s["pop_scale"]
                big = tile.resize((int(tile.width * ps), int(tile.height * ps)),
                                  Image.LANCZOS)
                layer.paste(big, (int(x + ww / 2 - big.width / 2),
                                  int(y - size * 0.62 - big.height / 2
                                      + size * 0.31)), big)
            else:
                d.text((x, y), w["text"], font=fnt,
                       fill=tuple(self.s["text_color"]),
                       anchor="lm", stroke_width=self.s["outline_width"],
                       stroke_fill=(0, 0, 0))
        bbox = layer.getbbox()
        if bbox:
            return layer.crop(bbox), (bbox[0], bbox[1] + self._strip_y)
        return layer, (0, self._strip_y)


_bubble_font = None


def _font_bubble(size=40):
    global _bubble_font
    if _bubble_font is None:
        _bubble_font = load_font(size, oblique=True)
    return _bubble_font


def bubble_layer(kind, text, cx, cy, tail, canvas_w=W, canvas_h=H):
    """Speech/thought bubble on a full-frame transparent layer."""
    layer = Image.new("RGBA", (canvas_w, canvas_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    fnt = _font_bubble()
    # wrap long bubble text to <= 34 chars/line
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > 34 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    tw = max(d.textlength(l, font=fnt) for l in lines)
    bw, bh = tw + 90, 56 + 48 * len(lines)
    cx = max(bw / 2 + 16, min(canvas_w - bw / 2 - 16, cx))
    cy = max(bh / 2 + 16, cy)
    box = [cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2]
    if kind == "speech":
        tx, ty = tail
        d.polygon([(cx + bw * 0.18, cy + bh / 2 - 4),
                   (cx + bw * 0.34, cy + bh / 2 - 4), (tx, ty)],
                  fill=(255, 255, 255, 255))
        d.line([(cx + bw * 0.18, cy + bh / 2 - 4), (tx, ty)],
               fill=INK + (255,), width=3)
        d.line([(cx + bw * 0.34, cy + bh / 2 - 4), (tx, ty)],
               fill=INK + (255,), width=3)
    d.rounded_rectangle(box, radius=44, fill=(255, 255, 255, 255),
                        outline=INK + (255,), width=3)
    if kind == "thought":
        # trailing circles from bubble toward the thinker's head
        tx, ty = tail
        for frac, r in ((0.35, 17), (0.62, 12), (0.85, 8)):
            ox = cx + (tx - cx) * frac - 40
            oy = cy + bh / 2 + (ty - (cy + bh / 2)) * frac
            d.ellipse([ox - r, oy - r, ox + r, oy + r],
                      fill=(255, 255, 255, 255), outline=INK + (255,), width=3)
    for i, l in enumerate(lines):
        d.text((cx, cy + (i - (len(lines) - 1) / 2) * 48), l, font=fnt,
               fill=INK + (255,), anchor="mm")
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
