"""Scene templates: domestic sets + cast slots, drawn in the test-rig style.

Each template provides:
  slots        {slot: dict(cx, base_y, pose, gaze)}   where characters stand/sit
  default_cast {character: slot}
  outfit       {character: top colour override}       (e.g. white shirt at office)
  back(d, tod)     background + furniture behind characters
  front(d, placed, tod)  furniture in front (table slab, counter, blanket, door)

`placed` is a list of dicts: name, slot, pose, cx, base_y.
tod = time of day: morning | day | afternoon | evening | night
"""
from PIL import Image, ImageDraw, ImageFilter

from . import fonts, rig
from .rig import (W, H, WALL, FLOOR, BASEBOARD, INK, WOOD, WOOD_D, RUG,
                  SKIN, PANTS_D, WHITE_SHIRT, chair, hand, shadow)

NIGHT_WALL = (52, 62, 96); NIGHT_FLOOR = (74, 62, 66)
EVENING_WALL = (244, 224, 196)


def _mix(a, b, u):
    return tuple(int(a[i] + (b[i] - a[i]) * u) for i in range(3))


def _gradient(d, box, top, bottom, steps=48):
    """Smooth vertical gradient (soft wall/sky, no flat colour block)."""
    x0, y0, x1, y1 = box
    for i in range(steps):
        yy0 = y0 + (y1 - y0) * i / steps
        yy1 = y0 + (y1 - y0) * (i + 1) / steps + 1
        d.rectangle([x0, yy0, x1, yy1], fill=_mix(top, bottom, i / steps))


def _glow(d, cx, cy, r, color, base=(246, 238, 223), strength=0.36):
    """Soft radial light glow: alpha-blended + blurred, no hard arcs."""
    im = getattr(d, "_image", None)
    if im is None or im.mode not in ("RGB", "RGBA"):
        return
    box = [int(cx - r), int(cy - r * 0.72), int(cx + r),
           int(cy + r * 0.72)]
    ov = Image.new("RGBA", (max(2, box[2] - box[0]),
                            max(2, box[3] - box[1])), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    steps = 24
    for i in range(steps, 0, -1):
        u = i / steps
        a = int(255 * strength * (1.0 - u) ** 1.6)
        od.ellipse([ov.width * (0.5 - u / 2), ov.height * (0.5 - u / 2),
                    ov.width * (0.5 + u / 2), ov.height * (0.5 + u / 2)],
                   fill=tuple(color) + (a,))
    ov = ov.filter(ImageFilter.GaussianBlur(28))
    im.paste(ov, (box[0], box[1]), ov)


def _saturate(c, f=1.6):
    """Push a colour away from its grey point (richer wall tones)."""
    g = sum(c) / 3.0
    return tuple(max(0, min(255, int(g + (v - g) * f))) for v in c)


def _room(d, tod, wall=WALL, floor=FLOOR, floor_y=770, accent=None):
    # Time of day tints the room's own hue instead of replacing it,
    # so every set keeps its colour identity (Shoyeb: background must
    # not read as one flat colour).
    if tod == "night":
        wall = _mix(wall, (44, 40, 84), 0.82)
        floor = _mix(floor, (66, 44, 40), 0.76)
    elif tod == "evening":
        # cinematic sunset: deep orange-purple room, warm highlights
        wall = _mix(wall, (150, 84, 92), 0.55)
        floor = _mix(floor, (110, 62, 44), 0.45)
    elif tod == "morning":
        wall = _mix(wall, (252, 206, 150), 0.30)
    accent = accent or _mix(_saturate(wall, 1.9), (70, 48, 40), 0.42)
    if tod == "night":
        accent = _mix(accent, (30, 36, 64), 0.45)
    # Strong two-tone gradient: bright near the ceiling light,
    # saturated warm tone toward the floor — never one flat block.
    _gradient(d, [0, 0, W, floor_y], _mix(wall, (255, 252, 240), 0.34),
              _mix(_saturate(wall, 1.55), (110, 76, 52), 0.20))
    # Wallpaper stripes: subtle alpha bands over the gradient.
    _im = getattr(d, "_image", None)
    if _im is not None:
        _ov = Image.new("RGBA", _im.size, (0, 0, 0, 0))
        _od = ImageDraw.Draw(_ov)
        for i, x in enumerate(range(0, W, 168)):
            _od.rectangle([x, 0, x + 84, floor_y],
                          fill=(255, 246, 224, 34) if i % 2
                          else (150, 104, 64, 26))
        _im.paste(_ov, (0, 0), _ov)
    # Large soft colour patches (light pools of different hues).
    _glow(d, 420, 300, 560, (255, 226, 170),
          base=_mix(wall, (255, 252, 240), 0.22), strength=0.30)
    _glow(d, W - 430, 360, 580, _mix(accent, (255, 220, 180), 0.55),
          base=_mix(wall, (255, 252, 240), 0.18), strength=0.26)
    # Wainscot: deep accent band + chair rail + filled panels —
    # strong contrast against the upper wall.
    rail_y = floor_y - 205
    d.rectangle([0, rail_y, W, floor_y], fill=accent)
    d.rectangle([0, rail_y, W, rail_y + 12],
                fill=_mix(accent, (255, 244, 220), 0.55))
    d.rectangle([0, rail_y + 12, W, rail_y + 20],
                fill=_mix(accent, (30, 22, 18), 0.35))
    for i, x in enumerate(range(70, W - 180, 300)):
        fill = _mix(accent, (255, 240, 214), 0.16 if i % 2 else 0.30)
        d.rounded_rectangle([x, rail_y + 36, x + 220, floor_y - 34],
                            radius=12, fill=fill,
                            outline=_mix(accent, (24, 18, 14), 0.30),
                            width=3)
        d.rounded_rectangle([x + 16, rail_y + 52, x + 204, floor_y - 50],
                            radius=9,
                            outline=_mix(accent, (255, 244, 220), 0.45),
                            width=2)
    # Floor: richer warm gradient + perspective planks + sheen band.
    _gradient(d, [0, floor_y, W, H], _mix(_saturate(floor, 1.35),
                                          (255, 232, 196), 0.14),
              _mix(floor, (66, 40, 24), 0.38))
    _im = getattr(d, "_image", None)
    if _im is not None:
        _ov = Image.new("RGBA", _im.size, (0, 0, 0, 0))
        ImageDraw.Draw(_ov).polygon(
            [(W * 0.30, floor_y), (W * 0.72, floor_y),
             (W * 0.92, H), (W * 0.08, H)], fill=(255, 236, 200, 46))
        _ov = _ov.filter(ImageFilter.GaussianBlur(30))
        _im.paste(_ov, (0, 0), _ov)
    plank = _mix(floor, (58, 36, 22), 0.42)
    for i, y in enumerate(range(floor_y + 34, H, 42)):
        d.line([0, y, W, y], fill=plank, width=2)
        offset = (i % 3) * 210
        for x in range(offset, W, 420):
            d.line([x, y, x - 34, min(H, y + 42)], fill=plank, width=2)
    d.rectangle([0, floor_y - 8, W, floor_y + 8], fill=BASEBOARD)
    d.rectangle([0, floor_y + 8, W, floor_y + 20],
                fill=_mix(floor, (48, 30, 18), 0.40))
    if tod in ("evening", "night"):
        _glow(d, W // 2, 250, 620,
              (255, 214, 150) if tod == "evening" else (150, 170, 220),
              base=_mix(wall, (255, 252, 240), 0.16),
              strength=0.20 if tod == "evening" else 0.13)


def _clock(d, cx, cy, r=62):
    """Wall clock decor."""
    d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(252, 248, 236),
              outline=WOOD_D, width=8)
    for ang in range(0, 360, 30):
        import math
        x1 = cx + (r - 16) * math.sin(math.radians(ang))
        y1 = cy - (r - 16) * math.cos(math.radians(ang))
        x2 = cx + (r - 7) * math.sin(math.radians(ang))
        y2 = cy - (r - 7) * math.cos(math.radians(ang))
        d.line([x1, y1, x2, y2], fill=INK, width=3)
    d.line([cx, cy, cx - r * 0.42, cy - r * 0.30], fill=INK, width=7)
    d.line([cx, cy, cx + r * 0.18, cy - r * 0.66], fill=INK, width=5)
    d.line([cx, cy, cx + r * 0.55, cy + r * 0.40], fill=(220, 70, 60),
           width=3)
    d.ellipse([cx - 7, cy - 7, cx + 7, cy + 7], fill=(220, 70, 60))


def _frames(d, x, y):
    """Pair of small framed prints (family photos / art)."""
    for i, (w, h, sky, hill) in enumerate((
            (150, 190, (168, 216, 240), (92, 148, 102)),
            (190, 140, (255, 214, 170), (196, 120, 92)))):
        fx = x + i * 196
        fy = y + (0 if i == 0 else 44)
        d.rounded_rectangle([fx - 7, fy - 5, fx + w + 9, fy + h + 11],
                            radius=7, fill=(116, 88, 60))
        d.rectangle([fx, fy, fx + w, fy + h], fill=sky,
                    outline=WOOD_D, width=6)
        d.ellipse([fx + w - 52, fy + 16, fx + w - 16, fy + 52],
                  fill=(255, 205, 92))
        d.polygon([(fx, fy + h), (fx, fy + h * 0.62),
                   (fx + w * 0.45, fy + h * 0.38),
                   (fx + w * 0.75, fy + h * 0.66),
                   (fx + w, fy + h * 0.52), (fx + w, fy + h)],
                  fill=hill)
        # tiny family silhouettes in the first frame
        if i == 0:
            for dx, hh, col in ((-26, 52, (52, 84, 110)),
                                (4, 46, (46, 128, 110)),
                                (28, 30, (232, 120, 155))):
                cxp = fx + w // 2 + dx
                d.ellipse([cxp - 11, fy + h - hh - 22, cxp + 11,
                           fy + h - hh], fill=(246, 203, 164),
                          outline=INK, width=2)
                d.rounded_rectangle([cxp - 13, fy + h - hh, cxp + 13,
                                     fy + h - 6], radius=8, fill=col,
                                    outline=INK, width=2)


def _window(d, x, y, w, h, tod):
    sky_top = (22, 34, 70) if tod == "night" else \
        (122, 74, 138) if tod == "evening" else \
        (255, 176, 110) if tod == "morning" else (150, 205, 238)
    sky_bot = (52, 68, 112) if tod == "night" else \
        (255, 138, 76) if tod == "evening" else \
        (255, 226, 176) if tod == "morning" else (214, 240, 248)
    # frame shadow + sill
    d.rounded_rectangle([x - 10, y - 8, x + w + 14, y + h + 18],
                        radius=12, fill=(120, 92, 66))
    _gradient(d, [x, y, x + w, y + h], sky_top, sky_bot, steps=36)
    if tod == "night":
        d.ellipse([x + 34, y + 30, x + 96, y + 92], fill=(245, 240, 214))
        d.ellipse([x + 58, y + 22, x + 108, y + 82], fill=sky_top)
        for sx, sy in ((150, 46), (210, 90), (120, 130), (240, 40),
                       (270, 150), (90, 190)):
            if sx < w - 16 and sy < h - 16:
                d.ellipse([x + sx, y + sy, x + sx + 7, y + sy + 7],
                          fill=(245, 240, 214))
    else:
        _glow(d, x + 76, y + 72, 150, (255, 190, 90), base=sky_top, strength=0.65)
        d.ellipse([x + 38, y + 34, x + 114, y + 110],
                  fill=(255, 214, 92), outline=(240, 170, 60), width=3)
        for cx0, cy0, cw in ((x + w - 168, y + 54, 118),
                             (x + 52, y + h - 104, 132)):
            d.rounded_rectangle([cx0, cy0, cx0 + cw, cy0 + 38],
                                radius=19, fill=(255, 255, 255))
            d.ellipse([cx0 + 22, cy0 - 20, cx0 + 76, cy0 + 26],
                      fill=(255, 255, 255))
    # distant rooftops / hills silhouette
    d.polygon([(x, y + h), (x, y + h - 58), (x + w * 0.34, y + h - 96),
               (x + w * 0.58, y + h - 54), (x + w * 0.82, y + h - 88),
               (x + w, y + h - 48), (x + w, y + h)],
              fill=(74, 104, 92) if tod != "night" else (34, 48, 72))
    d.rectangle([x, y, x + w, y + h], outline=WOOD_D, width=7)
    d.line([x + w / 2, y, x + w / 2, y + h], fill=WOOD_D, width=5)
    d.line([x, y + h / 2, x + w, y + h / 2], fill=WOOD_D, width=5)
    # curtains with folds + rod + sill plant
    d.line([x - 24, y - 22, x + w + 24, y - 22], fill=WOOD_D, width=7)
    curtain = (196, 104, 92) if tod != "night" else (92, 86, 132)
    for side in (0, 1):
        cx0 = x - 8 if side == 0 else x + w - 54
        d.polygon([(cx0, y - 16), (cx0 + 62, y - 16),
                   (cx0 + 48, y + h * 0.72), (cx0 + 12, y + h * 0.72)],
                  fill=curtain, outline=INK)
        for i in range(4):
            xx = cx0 + 12 + i * 13
            d.line([xx, y - 8, xx - 4, y + h * 0.68],
                   fill=_mix(curtain, (70, 34, 30), 0.28), width=3)
    d.rectangle([x - 18, y + h, x + w + 18, y + h + 18], fill=WOOD,
                outline=INK, width=2)
    if tod != "night":
        # Sun shaft slanting into the room + warm pool on the floor:
        # alpha-blended + blurred light shape, never a cream slab.
        im = getattr(d, "_image", None)
        if im is not None:
            ov = Image.new("RGBA", im.size, (0, 0, 0, 0))
            od = ImageDraw.Draw(ov)
            od.polygon([(x + 24, y + h + 16), (x + w - 30, y + h + 16),
                        (x + w + 300, 1006), (x + 200, 1006)],
                       fill=(255, 214, 150, 118))
            od.ellipse([x + 140, 948, x + w + 400, 1050],
                       fill=(255, 210, 140, 128))
            ov = ov.filter(ImageFilter.GaussianBlur(26))
            im.paste(ov, (0, 0), ov)
    # sunset/window glow halo spilling into the room (Shoyeb:
    # "oder video te glow valo" — glow is a deliberate part)
    if tod != "night":
        _glow(d, x + w / 2, y + h / 2, int(w * 1.15),
              (255, 168, 92), strength=0.42)
    # little potted plant on the sill
    px = x + w - 72
    d.polygon([(px, y + h - 34), (px + 44, y + h - 34),
               (px + 36, y + h), (px + 8, y + h)],
              fill=(190, 96, 66), outline=INK)
    for dx, dy in ((-16, -58), (0, -72), (18, -56), (-6, -44), (12, -40)):
        d.ellipse([px + 22 + dx - 13, y + h - 34 + dy,
                   px + 22 + dx + 13, y + h - 8 + dy],
                  fill=(82, 146, 94), outline=INK, width=2)


def _picture(d, x, y, w=220, h=280):
    d.rounded_rectangle([x - 8, y - 6, x + w + 10, y + h + 12],
                        radius=8, fill=(116, 88, 60))
    d.rectangle([x, y, x + w, y + h], fill=(252, 248, 236),
                outline=WOOD_D, width=7)
    ix, iy, iw, ih = x + 18, y + 18, w - 36, h - 36
    _gradient(d, [ix, iy, ix + iw, iy + ih], (168, 216, 240),
              (255, 232, 190), steps=28)
    d.ellipse([ix + iw - 62, iy + 24, ix + iw - 18, iy + 68],
              fill=(255, 205, 92))
    d.polygon([(ix, iy + ih), (ix, iy + ih * 0.58),
               (ix + iw * 0.42, iy + ih * 0.34),
               (ix + iw * 0.72, iy + ih * 0.62),
               (ix + iw, iy + ih * 0.46), (ix + iw, iy + ih)],
              fill=(92, 148, 102))
    # tree with layered canopy
    tx = ix + iw // 2
    d.rectangle([tx - 10, iy + ih * 0.52, tx + 10, iy + ih * 0.86],
                fill=WOOD)
    for dx, dy, r in ((-34, 0, 38), (34, 0, 38), (0, -34, 46),
                      (-18, 28, 34), (20, 28, 34)):
        d.ellipse([tx + dx - r, iy + ih * 0.34 + dy - r,
                   tx + dx + r, iy + ih * 0.34 + dy + r],
                  fill=(70, 132, 86), outline=(52, 104, 66), width=2)


def _pendant(d, cx, tod):
    if tod in ("evening", "night"):
        _glow(d, cx, 190, 190, (255, 214, 150))
    d.line([cx, 0, cx, 96], fill=INK, width=6)
    d.ellipse([cx - 18, 88, cx + 18, 112], fill=WOOD_D, outline=INK)
    d.pieslice([cx - 76, 66, cx + 76, 218], start=180, end=360,
               fill=(205, 110, 72), outline=INK, width=3)
    d.arc([cx - 62, 82, cx + 62, 202], start=190, end=320,
          fill=(238, 164, 116), width=8)
    glow = (255, 236, 176) if tod in ("evening", "night") else (242, 238, 222)
    d.ellipse([cx - 26, 152, cx + 26, 204], fill=glow,
              outline=(220, 180, 110), width=2)


def _rug(d, x0=430, x1=1550):
    # Layered patterned rug with soft edge (not one flat ellipse).
    d.ellipse([x0, 914, x1, 1048], fill=_mix(RUG, (40, 70, 64), 0.28))
    d.ellipse([x0 + 18, 922, x1 - 18, 1040], fill=RUG,
              outline=(70, 118, 106), width=3)
    d.ellipse([x0 + 64, 934, x1 - 64, 1028], outline=(214, 232, 220),
              width=3)
    d.ellipse([x0 + 150, 946, x1 - 150, 1016],
              outline=(160, 204, 190), width=2)
    cx = (x0 + x1) / 2
    for dx in range(-420, 421, 105):
        if x0 + 90 < cx + dx < x1 - 90:
            d.polygon([(cx + dx, 966), (cx + dx + 24, 982),
                       (cx + dx, 998), (cx + dx - 24, 982)],
                      outline=(226, 240, 232), width=2)


def _plant(d, cx, base_y, scale=1.0):
    """Potted plant prop."""
    w = 76 * scale
    d.polygon([(cx - w / 2, base_y - 74 * scale),
               (cx + w / 2, base_y - 74 * scale),
               (cx + w * 0.36, base_y), (cx - w * 0.36, base_y)],
              fill=(190, 96, 66), outline=INK, width=3)
    d.rectangle([cx - w / 2 - 5, base_y - 88 * scale,
                 cx + w / 2 + 5, base_y - 68 * scale],
                fill=(214, 120, 82), outline=INK, width=2)
    for dx, dy, r in ((-42, -132, 34), (0, -162, 42), (44, -130, 34),
                      (-22, -104, 30), (26, -102, 30)):
        d.ellipse([cx + (dx - r) * scale, base_y + (dy - r) * scale,
                   cx + (dx + r) * scale, base_y + (dy + r) * scale],
                  fill=(78, 142, 92), outline=(54, 106, 68), width=2)
    for dx in (-26, 0, 28):
        d.line([cx, base_y - 82 * scale, cx + dx * scale,
                base_y - 132 * scale], fill=(54, 106, 68), width=4)


def _books(d, x, y, n=5, scale=1.0):
    cols = [(196, 92, 84), (74, 122, 164), (92, 156, 104),
            (232, 178, 84), (140, 104, 172), (220, 132, 92)]
    for i in range(n):
        bw, bh = (30 + (i % 3) * 5) * scale, (104 + (i % 4) * 12) * scale
        d.rounded_rectangle([x, y - bh, x + bw, y], radius=int(4 * scale),
                            fill=cols[i % len(cols)], outline=INK, width=2)
        d.line([x + 6 * scale, y - bh + 16 * scale,
                x + bw - 6 * scale, y - bh + 16 * scale],
               fill=(255, 248, 230), width=max(2, int(3 * scale)))
        x += bw + 5 * scale
    return x


def _hands_on_counter(d, placed):
    for p in placed:
        if p["pose"] == "standing-counter":
            hand(d, (p["cx"] - 72, p["base_y"] - 300), 16)
            hand(d, (p["cx"] + 72, p["base_y"] - 300), 16)


def _hands_on_table(d, placed, seat_offset=-92):
    for p in placed:
        if p["pose"] in ("seated-table", "seated-desk"):
            # `child` is stamped by resolve_cast from the pack's cast
            child = p.get("child", rig.character(p["name"])["child"])
            sh_dx = 50 if child else 64
            hr = 14 if child else 16
            hy = p["base_y"] + seat_offset
            hand(d, (p["cx"] - sh_dx - 2, hy), hr)
            hand(d, (p["cx"] + sh_dx + 2, hy), hr)


class Template:
    label = ""
    description = ""
    slots = {}
    default_cast = {}
    outfit = {}

    def back(self, d, tod):
        _room(d, tod)

    def front(self, d, placed, tod):
        pass


class Dining(Template):
    label = "Dining room"
    description = "Table, chairs, pendant lamp, picture, rug"
    slots = {
        "left":   dict(cx=700, base_y=792, pose="seated-table", gaze=0.8),
        "center": dict(cx=1050, base_y=782, pose="seated-table", gaze=0.75),
        "right":  dict(cx=1620, base_y=946, pose="standing", gaze=-0.8),
    }
    default_cast = {"mia": "left", "sarah": "center", "daniel": "right"}

    def back(self, d, tod):
        _room(d, tod, wall=(246, 214, 192), accent=(128, 74, 66))
        _picture(d, 235, 145)
        _clock(d, 1420, 215)
        _pendant(d, 820, tod)
        _rug(d)
        # sideboard with books + vase, wall sconces
        d.rounded_rectangle([1500, 560, 1840, 800], radius=14,
                            fill=WOOD, outline=INK, width=3)
        for dx in (1540, 1680):
            d.rounded_rectangle([dx, 596, dx + 120, 760], radius=10,
                                outline=WOOD_D, width=3)
            d.ellipse([dx + 96, 668, dx + 112, 684], fill=(220, 180, 90))
        _books(d, 1532, 560, 4, 0.72)
        _plant(d, 1760, 560, 0.72)
        for sx in (560, 1240):
            _glow(d, sx, 250, 76, (255, 220, 160))
            d.pieslice([sx - 42, 196, sx + 42, 280], 180, 360,
                       fill=(250, 226, 160), outline=INK, width=2)
        chair(d, 700, 555, 792, half_w=88)
        chair(d, 1050, 468, 782, half_w=98)

    def front(self, d, placed, tod):
        d.rectangle([540, 688, 1440, 726], fill=WOOD, outline=INK, width=3)
        d.rectangle([540, 688, 1440, 700], fill=(146, 98, 58))
        for lx in (578, 1360):
            d.rectangle([lx, 726, lx + 42, 962], fill=WOOD_D, outline=INK, width=2)
        _hands_on_table(d, placed)
        for px in (700, 1050, 1300):
            d.ellipse([px - 62, 662, px + 62, 690],
                      fill=(240, 244, 248), outline=INK, width=2)
            d.ellipse([px - 40, 640, px + 40, 672],
                      fill=(205, 220, 232), outline=INK, width=2)
        # table runner + candle + small flower vase
        d.rectangle([760, 688, 1220, 726], fill=(196, 104, 92))
        d.rectangle([760, 700, 1220, 708], fill=(238, 196, 170))
        d.rectangle([862, 632, 878, 686], fill=(245, 240, 225),
                    outline=INK, width=2)
        d.ellipse([861, 612, 879, 638], fill=(255, 190, 70))
        d.polygon([(1168, 688), (1212, 688), (1200, 640), (1180, 640)],
                  fill=(120, 170, 200), outline=INK, width=2)
        for dx, dy, col in ((-18, -34, (232, 120, 155)),
                            (4, -48, (240, 90, 90)),
                            (24, -32, (255, 197, 61))):
            d.line([1190, 642, 1190 + dx, 642 + dy + 14],
                   fill=(86, 140, 96), width=4)
            d.ellipse([1190 + dx - 14, 642 + dy - 14,
                       1190 + dx + 14, 642 + dy + 14],
                      fill=col, outline=INK, width=2)


class Kitchen(Template):
    label = "Kitchen"
    description = "Counter with coffee machine, fridge, window, cabinets"
    slots = {
        "left":   dict(cx=480, base_y=946, pose="standing", gaze=0.8),
        "center": dict(cx=920, base_y=946, pose="standing", gaze=0.3),
        "right":  dict(cx=1500, base_y=946, pose="standing-counter", gaze=-0.8),
    }
    default_cast = {"sarah": "right", "daniel": "left"}

    def back(self, d, tod):
        _room(d, tod, wall=(247, 214, 166), accent=(40, 98, 92))
        _window(d, 150, 130, 330, 330, tod)
        _clock(d, 560, 190, 54)
        # fridge
        d.rounded_rectangle([640, 300, 850, 800], radius=18,
                            fill=(214, 224, 232), outline=INK, width=3)
        d.line([640, 500, 850, 500], fill=INK, width=3)
        d.rectangle([812, 420, 826, 480], fill=(120, 132, 144))
        d.rectangle([812, 540, 826, 620], fill=(120, 132, 144))
        # wall cabinets
        for cx0, cab in ((1180, (74, 138, 128)), (1440, (96, 156, 140)),
                         (1700, (64, 122, 118))):
            d.rectangle([cx0, 120, cx0 + 220, 320], fill=cab,
                        outline=INK, width=3)
            d.rounded_rectangle([cx0 + 18, 140, cx0 + 202, 300],
                                radius=10,
                                outline=_mix(cab, (240, 248, 240), 0.45),
                                width=3)
            d.ellipse([cx0 + 98, 282, cx0 + 122, 306],
                      fill=(232, 196, 120), outline=INK, width=2)
        # tiled backsplash + open shelf with jars + hanging plant
        for tx in range(1160, W, 92):
            for ty in range(360, 646, 72):
                d.rectangle([tx, ty, tx + 88, ty + 68],
                            fill=(168, 216, 204) if (tx // 92 + ty // 72) % 2
                            else (120, 188, 176), outline=(88, 148, 138),
                            width=2)
        d.rectangle([900, 300, 1130, 322], fill=WOOD, outline=INK, width=2)
        for jx, col in ((930, (232, 178, 84)), (990, (196, 92, 84)),
                        (1050, (92, 156, 104))):
            d.rounded_rectangle([jx, 238, jx + 48, 300], radius=8,
                                fill=col, outline=INK, width=2)
            d.rectangle([jx + 6, 226, jx + 42, 242], fill=WOOD_D)
        _plant(d, 1015, 238, 0.58)
        # hanging rail with pans + utensils (colour + detail)
        d.line([880, 380, 1140, 380], fill=WOOD_D, width=6)
        for px, pr, col in ((920, 44, (84, 92, 108)),
                            (1010, 54, (196, 96, 66)),
                            (1104, 40, (120, 132, 144))):
            d.line([px, 380, px, 404], fill=INK, width=4)
            d.ellipse([px - pr, 404, px + pr, 404 + pr * 2], fill=col,
                      outline=INK, width=3)
            d.ellipse([px - pr + 14, 418, px + pr - 14, 404 + pr * 2 - 14],
                      outline=_mix(col, (255, 246, 230), 0.5), width=3)
        for mx, my, col in ((690, 380, (240, 90, 90)),
                            (740, 430, (255, 197, 61)),
                            (700, 560, (92, 156, 104))):
            d.ellipse([mx - 13, my - 13, mx + 13, my + 13], fill=col,
                      outline=INK, width=2)
        d.rectangle([760, 360, 820, 440], fill=(255, 252, 240),
                    outline=INK, width=2)
        _rug(d, 300, 1300)

    def front(self, d, placed, tod):
        # counter block (top at 646 = counter-hand height)
        d.rectangle([1160, 646, W, 962], fill=(122, 102, 88),
                    outline=INK, width=3)
        d.rectangle([1160, 646, W, 678], fill=(176, 150, 122))
        for dx in (1210, 1470, 1730):
            d.rounded_rectangle([dx, 716, dx + 210, 918], radius=12,
                                outline=(84, 66, 52), width=3)
            d.rounded_rectangle([dx + 78, 736, dx + 132, 750],
                                radius=6, fill=(220, 190, 140))
        _hands_on_counter(d, placed)
        # coffee machine
        d.rounded_rectangle([1300, 520, 1460, 646], radius=14,
                            fill=(52, 58, 72), outline=INK, width=3)
        d.rectangle([1330, 556, 1430, 606], fill=(96, 60, 34))
        d.rectangle([1352, 612, 1408, 646], fill=(245, 240, 225),
                    outline=INK, width=2)
        d.ellipse([1322, 532, 1342, 552], fill=(220, 70, 60))
        # mug + fruit bowl
        d.rounded_rectangle([1620, 606, 1670, 646], radius=8,
                            fill=(205, 110, 72), outline=INK, width=2)
        d.pieslice([1740, 596, 1880, 676], start=0, end=180,
                   fill=(191, 224, 238), outline=INK, width=2)
        for fx, col in ((1772, (240, 90, 90)), (1812, (255, 197, 61)),
                        (1850, (232, 120, 155))):
            d.ellipse([fx - 20, 586, fx + 20, 626], fill=col, outline=INK, width=2)


class Living(Template):
    label = "Living room"
    description = "Sofa, TV, floor lamp, window, rug"
    slots = {
        "sofa-left":  dict(cx=820, base_y=800, pose="seated-sofa", gaze=0.5),
        "sofa-right": dict(cx=1240, base_y=800, pose="seated-sofa", gaze=-0.5),
        "left":       dict(cx=360, base_y=946, pose="standing", gaze=0.8),
        "right":      dict(cx=1660, base_y=946, pose="standing", gaze=-0.8),
    }
    default_cast = {"sarah": "sofa-left", "daniel": "sofa-right"}

    def back(self, d, tod):
        _room(d, tod, wall=(245, 211, 162), accent=(82, 80, 138))
        _frames(d, 760, 120)
        _clock(d, 1330, 215, 56)
        # TV on left wall
        d.rounded_rectangle([110, 270, 530, 540], radius=12,
                            fill=(36, 42, 56), outline=INK, width=3)
        d.rectangle([130, 290, 510, 520],
                    fill=(120, 170, 205) if tod != "night" else (70, 100, 140))
        d.ellipse([210, 340, 330, 440], fill=(255, 220, 130))
        d.rectangle([290, 540, 350, 580], fill=INK)
        # sofa (back + arms; seat under sitters)
        d.rounded_rectangle([600, 540, 1460, 830], radius=36,
                            fill=(122, 112, 168), outline=INK, width=3)
        d.rounded_rectangle([640, 580, 1000, 730], radius=28,
                            fill=(140, 130, 186), outline=INK, width=2)
        d.rounded_rectangle([1060, 580, 1420, 730], radius=28,
                            fill=(140, 130, 186), outline=INK, width=2)
        d.rounded_rectangle([580, 640, 680, 850], radius=30,
                            fill=(110, 100, 156), outline=INK, width=3)
        d.rounded_rectangle([1380, 640, 1480, 850], radius=30,
                            fill=(110, 100, 156), outline=INK, width=3)
        # cushions + throw on the sofa
        for cx0, col in ((700, (238, 178, 84)), (1180, (232, 132, 150))):
            d.rounded_rectangle([cx0, 622, cx0 + 150, 736], radius=26,
                                fill=col, outline=INK, width=2)
            d.ellipse([cx0 + 62, 666, cx0 + 88, 692],
                      fill=_mix(col, (90, 50, 40), 0.25))
        d.polygon([(930, 700), (1110, 700), (1080, 842), (960, 842)],
                  fill=(196, 104, 92), outline=INK)
        for yy in (736, 772, 808):
            d.line([950, yy, 1090, yy], fill=(238, 196, 170), width=5)
        # bookshelf left of TV + plant right
        d.rounded_rectangle([70, 580, 250, 900], radius=10, fill=WOOD,
                            outline=INK, width=3)
        for sy in (690, 800):
            d.rectangle([86, sy, 234, sy + 14], fill=WOOD_D)
            _books(d, 96, sy, 4, 0.62)
        _books(d, 96, 900, 4, 0.62)
        _plant(d, 1540, 946, 1.0)
        _window(d, 1560, 130, 280, 300, tod)
        _rug(d, 520, 1560)
        # floor lamp + warm glow pool
        _glow(d, 1700, 520, 340, (255, 196, 110), strength=0.55)
        _glow(d, 1700, 940, 300, (255, 180, 100), strength=0.35)
        d.line([1700, 560, 1700, 946], fill=INK, width=7)
        d.pieslice([1628, 440, 1772, 584], start=180, end=360,
                   fill=(250, 226, 160), outline=INK, width=3)


    def front(self, d, placed, tod):
        # low coffee table with book + mug (below seated knees)
        d.rounded_rectangle([760, 902, 1300, 936], radius=12, fill=WOOD,
                            outline=INK, width=3)
        d.rectangle([760, 902, 1300, 914], fill=(158, 104, 62))
        for lx in (800, 1220):
            d.rectangle([lx, 936, lx + 34, 1006], fill=WOOD_D,
                        outline=INK, width=2)
        d.rounded_rectangle([900, 866, 1030, 902], radius=6,
                            fill=(74, 122, 164), outline=INK, width=2)
        d.rectangle([916, 878, 1014, 890], fill=(255, 248, 230))
        d.rounded_rectangle([1100, 862, 1152, 902], radius=8,
                            fill=(205, 110, 72), outline=INK, width=2)


class Bedroom(Template):
    label = "Bedroom"
    description = "Double bed, pillows, nightstand lamp, window"
    slots = {
        "bed-left":  dict(cx=620, base_y=470, pose="lying-bed", gaze=0.4),
        "bed-right": dict(cx=1180, base_y=470, pose="lying-bed", gaze=-0.4),
        "right":     dict(cx=1660, base_y=946, pose="standing", gaze=-0.8),
    }
    default_cast = {"sarah": "bed-left", "daniel": "bed-right"}

    def back(self, d, tod):
        _room(d, tod, wall=(216, 204, 232), accent=(74, 70, 128))
        _window(d, 130, 120, 300, 320, tod)
        _frames(d, 1520, 130)
        # string lights over the headboard
        import math
        for i in range(13):
            lx = 430 + i * 80
            ly = 252 + int(26 * math.sin(i * 0.9))
            if i:
                d.line([lx - 80, 252 + int(26 * math.sin((i - 1) * 0.9)),
                        lx, ly], fill=(60, 54, 80), width=3)
            _glow(d, lx, ly + 16, 34, (255, 214, 150),
                  base=(90, 88, 130), strength=0.5)
            d.ellipse([lx - 9, ly + 6, lx + 9, ly + 26],
                      fill=(255, 226, 160), outline=(220, 170, 90), width=2)
        # headboard + mattress + pillows
        d.rounded_rectangle([380, 290, 1440, 620], radius=26,
                            fill=WOOD, outline=INK, width=3)
        for hx in range(430, 1380, 190):
            d.rounded_rectangle([hx, 330, hx + 150, 560], radius=18,
                                outline=WOOD_D, width=3)
            d.rounded_rectangle([hx + 14, 346, hx + 136, 544], radius=14,
                                fill=(140, 92, 54))
        d.rectangle([380, 560, 1440, 800], fill=(240, 236, 226),
                    outline=INK, width=3)
        for px in (620, 1180):
            d.rounded_rectangle([px - 170, 400, px + 170, 560], radius=34,
                                fill=(252, 250, 244), outline=INK, width=3)
        # nightstand + lamp
        d.rectangle([1520, 640, 1700, 850], fill=WOOD_D, outline=INK, width=3)
        d.line([1610, 540, 1610, 640], fill=INK, width=6)
        d.pieslice([1548, 440, 1672, 564], start=180, end=360,
                   fill=(250, 226, 160), outline=INK, width=3)
        _rug(d, 420, 1500)

    def front(self, d, placed, tod):
        # blanket over lying bodies
        d.rounded_rectangle([380, 580, 1440, 830], radius=30,
                            fill=(92, 146, 168), outline=INK, width=3)
        d.rectangle([380, 580, 1440, 626], fill=(120, 172, 194))
        for yy in (668, 716, 764):
            d.line([410, yy, 1410, yy], fill=(126, 180, 200), width=5)
        for xx in range(520, 1400, 170):
            d.polygon([(xx, 690), (xx + 22, 706), (xx, 722),
                       (xx - 22, 706)], outline=(190, 222, 235), width=2)
        d.rectangle([380, 800, 1440, 850], fill=WOOD_D, outline=INK, width=3)


class ChildBedroom(Template):
    label = "Child's bedroom"
    description = "Small bed, night lamp, drawing, window"
    slots = {
        "bed":      dict(cx=760, base_y=500, pose="lying-bed", gaze=0.4),
        "bed-edge": dict(cx=1180, base_y=800, pose="seated-bed-edge", gaze=-0.8),
        "right":    dict(cx=1640, base_y=946, pose="standing", gaze=-0.8),
    }
    default_cast = {"mia": "bed", "daniel": "bed-edge"}

    def back(self, d, tod):
        _room(d, tod, wall=(250, 222, 226), accent=(196, 110, 140))
        _window(d, 120, 120, 290, 310, tod)
        # drawing on wall
        d.rectangle([1500, 180, 1720, 400], fill=(255, 252, 240),
                    outline=INK, width=3)
        d.ellipse([1600, 215, 1660, 275], fill=(255, 205, 70))
        for fx, col in ((1560, (40, 73, 85)), (1610, (232, 120, 155)),
                        (1660, (56, 107, 94))):
            d.ellipse([fx - 16, 300, fx + 16, 332], fill=col)
            d.rectangle([fx - 12, 332, fx + 12, 378], fill=col)
        # bed
        d.rounded_rectangle([460, 330, 1300, 640], radius=24,
                            fill=WOOD, outline=INK, width=3)
        d.rectangle([460, 580, 1300, 820], fill=(240, 236, 226),
                    outline=INK, width=3)
        d.rounded_rectangle([600, 430, 920, 580], radius=32,
                            fill=(252, 250, 244), outline=INK, width=3)
        # nightstand + lamp + drawing card
        d.rectangle([1340, 660, 1500, 850], fill=WOOD_D, outline=INK, width=3)
        d.line([1400, 570, 1400, 660], fill=INK, width=6)
        d.pieslice([1346, 478, 1454, 586], start=180, end=360,
                   fill=(250, 226, 160), outline=INK, width=3)
        d.rectangle([1436, 596, 1496, 660], fill=(255, 252, 240),
                    outline=INK, width=2)
        _rug(d, 420, 1400)

    def front(self, d, placed, tod):
        d.rounded_rectangle([460, 600, 1300, 845], radius=28,
                            fill=(232, 150, 175), outline=INK, width=3)
        d.rectangle([460, 600, 1300, 644], fill=(242, 178, 198))
        d.rectangle([460, 820, 1300, 866], fill=WOOD_D, outline=INK, width=3)


class Office(Template):
    label = "Office"
    description = "Desk with laptop, city window, clock (Daniel in white shirt)"
    slots = {
        "desk":  dict(cx=960, base_y=800, pose="seated-desk", gaze=0.0),
        "left":  dict(cx=420, base_y=946, pose="standing", gaze=0.8),
        "right": dict(cx=1560, base_y=946, pose="standing", gaze=-0.8),
    }
    default_cast = {"daniel": "desk"}
    outfit = {"daniel": WHITE_SHIRT}

    def back(self, d, tod):
        wall = (64, 78, 110) if tod == "night" else (226, 232, 238)
        floor = (74, 62, 66) if tod == "night" else (150, 140, 128)
        _room(d, tod, wall=wall, floor=floor)
        # big city window
        sky = (24, 34, 68) if tod == "night" else (191, 224, 238)
        d.rectangle([1180, 90, 1840, 560], fill=sky, outline=INK, width=6)
        d.line([1510, 90, 1510, 560], fill=INK, width=5)
        for bx, bh, bw_ in ((1210, 300, 110), (1340, 380, 120),
                            (1540, 330, 130), (1690, 420, 120)):
            d.rectangle([bx, 560 - bh, bx + bw_, 560], fill=(44, 54, 84))
            for wy in range(560 - bh + 26, 540, 44):
                for wx in range(bx + 16, bx + bw_ - 16, 36):
                    lit = (wx * 7 + wy * 13) % 3 != 0
                    d.rectangle([wx, wy, wx + 18, wy + 24],
                                fill=(255, 214, 110) if lit and tod == "night"
                                else (150, 180, 205))
        if tod == "night":
            d.ellipse([1260, 130, 1330, 200], fill=(245, 240, 214))
        # clock
        d.ellipse([250, 150, 430, 330], fill=(252, 250, 244),
                  outline=INK, width=5)
        d.line([340, 240, 340, 185], fill=INK, width=8)
        d.line([340, 240, 395, 240], fill=INK, width=8)
        # shelf with books + plant, venetian blind lines on window
        d.rectangle([120, 470, 520, 494], fill=WOOD, outline=INK, width=2)
        _books(d, 150, 470, 5, 0.8)
        _plant(d, 440, 470, 0.66)
        for yy in range(130, 550, 42):
            d.line([1188, yy, 1832, yy], fill=(255, 255, 255), width=3)
        chair(d, 960, 500, 800, half_w=98)

    def front(self, d, placed, tod):
        d.rectangle([560, 712, 1420, 752], fill=WOOD, outline=INK, width=3)
        d.rectangle([560, 712, 1420, 726], fill=(146, 98, 58))
        for lx in (600, 1330):
            d.rectangle([lx, 752, lx + 42, 962], fill=WOOD_D, outline=INK, width=2)
        _hands_on_table(d, placed)
        # laptop
        d.rounded_rectangle([880, 560, 1080, 712], radius=10,
                            fill=(52, 58, 72), outline=INK, width=3)
        d.rectangle([896, 576, 1064, 696], fill=(178, 216, 238))
        for i, lw in enumerate((130, 96, 118)):
            d.rectangle([912, 596 + i * 32, 912 + lw, 612 + i * 32],
                        fill=(110, 160, 195))
        # mug + papers
        d.rounded_rectangle([1180, 664, 1232, 712], radius=8,
                            fill=(205, 110, 72), outline=INK, width=2)
        d.rectangle([660, 686, 790, 712], fill=(252, 250, 244),
                    outline=INK, width=2)


class Street(Template):
    label = "Street"
    description = "Houses, sidewalk, road, tree, sky"
    slots = {
        "left":   dict(cx=480, base_y=946, pose="standing", gaze=0.8),
        "center": dict(cx=960, base_y=946, pose="standing", gaze=0.3),
        "right":  dict(cx=1440, base_y=946, pose="standing", gaze=-0.8),
    }
    default_cast = {"daniel": "center", "mia": "right"}

    def back(self, d, tod):
        sky = (30, 42, 78) if tod == "night" else \
              (250, 196, 150) if tod == "evening" else (168, 214, 240)
        _gradient(d, [0, 0, W, 780], sky,
                  _mix(sky, (255, 238, 210), 0.38), steps=42)
        if tod == "night":
            d.ellipse([1620, 80, 1720, 180], fill=(245, 240, 214))
        else:
            d.ellipse([1600, 70, 1730, 200], fill=(255, 205, 70))
            for cx0, cy0 in ((300, 120), (900, 90)):
                d.rounded_rectangle([cx0, cy0, cx0 + 260, cy0 + 64],
                                    radius=32, fill=(255, 255, 255))
        # houses
        for hx, hw_, col in ((60, 420, (240, 214, 180)), (540, 460, (222, 232, 240)),
                             (1060, 420, (240, 222, 200)), (1520, 380, (226, 238, 222))):
            d.rectangle([hx, 380, hx + hw_, 760], fill=col, outline=INK, width=3)
            d.polygon([(hx - 24, 380), (hx + hw_ / 2, 250), (hx + hw_ + 24, 380)],
                      fill=(160, 84, 64), outline=INK)
            d.rectangle([hx + hw_ / 2 - 42, 580, hx + hw_ / 2 + 42, 760],
                        fill=WOOD_D, outline=INK, width=3)
            for wx in (hx + 50, hx + hw_ - 130):
                d.rectangle([wx, 460, wx + 80, 560],
                            fill=(255, 226, 150) if tod in ("evening", "night")
                            else (191, 224, 238), outline=INK, width=3)
        # tree
        d.rectangle([1760, 560, 1800, 800], fill=WOOD_D)
        d.ellipse([1640, 330, 1920, 600], fill=(86, 150, 96), outline=INK, width=3)
        # bushes + street lamp
        for bx in (120, 620, 1120, 1560):
            for dx, dy, r in ((-52, 0, 48), (0, -28, 58), (54, 0, 48)):
                d.ellipse([bx + dx - r, 716 + dy - r, bx + dx + r,
                           716 + dy + r], fill=(82, 146, 94),
                          outline=(54, 106, 68), width=2)
            for fx, fy in ((-34, -34), (18, -52), (48, -18)):
                d.ellipse([bx + fx - 9, 716 + fy - 9, bx + fx + 9,
                           716 + fy + 9], fill=(245, 150, 175),
                          outline=INK, width=1)
        d.line([240, 430, 240, 800], fill=INK, width=8)
        d.line([240, 430, 330, 430], fill=INK, width=8)
        _glow(d, 348, 462, 86, (255, 220, 150))
        d.ellipse([322, 436, 374, 488], fill=(255, 236, 176),
                  outline=INK, width=3)
        # sidewalk + road
        d.rectangle([0, 760, W, 980], fill=(196, 190, 178))
        d.rectangle([0, 980, W, H], fill=(92, 96, 104))
        for x in range(60, W, 260):
            d.rectangle([x, 1022, x + 130, 1038], fill=(245, 240, 214))


class CoffeeShop(Template):
    label = "Coffee shop"
    description = "Counter, menu board, window, small table"
    slots = {
        "queue-left":   dict(cx=560, base_y=946, pose="standing", gaze=0.8),
        "queue-center": dict(cx=940, base_y=946, pose="standing", gaze=0.4),
        "counter":      dict(cx=1520, base_y=946, pose="standing-counter",
                             gaze=-0.8),
    }
    default_cast = {"daniel": "queue-center"}

    def back(self, d, tod):
        _room(d, tod, wall=(244, 222, 192), accent=(120, 84, 56))
        _window(d, 130, 130, 340, 340, tod)
        # menu board
        d.rounded_rectangle([1240, 110, 1820, 380], radius=14,
                            fill=(52, 58, 64), outline=INK, width=3)
        d.text((1530, 160), "COFFEE", fill=(255, 226, 160), anchor="mm",
               font=fonts.load_font(54))
        for i, lw in enumerate((420, 340, 460, 300)):
            d.rectangle([1300, 215 + i * 42, 1300 + lw, 233 + i * 42],
                        fill=(220, 226, 232))
        # cup shelves + pendants + plant
        for sy in (470, 560):
            d.rectangle([1240, sy, 1820, sy + 18], fill=WOOD,
                        outline=INK, width=2)
            for cx0 in range(1280, 1780, 92):
                d.rounded_rectangle([cx0, sy - 52, cx0 + 54, sy],
                                    radius=7, fill=(245, 240, 225),
                                    outline=INK, width=2)
                d.arc([cx0 + 44, sy - 42, cx0 + 72, sy - 12], -80, 80,
                      fill=INK, width=4)
        _pendant(d, 760, tod)
        _pendant(d, 1020, tod)
        _plant(d, 1120, 946, 0.9)
        # small table + chairs left
        chair(d, 330, 620, 830, half_w=80)
        _rug(d, 260, 1200)

    def front(self, d, placed, tod):
        d.rectangle([330, 742, 560, 776], fill=WOOD, outline=INK, width=3)
        d.rectangle([428, 776, 462, 962], fill=WOOD_D, outline=INK, width=2)
        d.rounded_rectangle([400, 700, 448, 742], radius=8,
                            fill=(205, 110, 72), outline=INK, width=2)
        # counter
        d.rectangle([1180, 646, W, 962], fill=(122, 102, 88),
                    outline=INK, width=3)
        d.rectangle([1180, 646, W, 678], fill=(150, 128, 108))
        _hands_on_counter(d, placed)
        d.rounded_rectangle([1660, 510, 1840, 646], radius=14,
                            fill=(52, 58, 72), outline=INK, width=3)
        d.rectangle([1690, 548, 1810, 600], fill=(96, 60, 34))
        for i in range(3):
            d.rounded_rectangle([1240 + i * 62, 596, 1286 + i * 62, 646],
                                radius=6, fill=(245, 240, 225),
                                outline=INK, width=2)


class Hallway(Template):
    label = "Hallway / door"
    description = "Doorway with occluding panel, runner rug, picture"
    slots = {
        "left":  dict(cx=480, base_y=946, pose="standing", gaze=0.8),
        "door":  dict(cx=1180, base_y=946, pose="standing-door", gaze=0.8),
        "right": dict(cx=1580, base_y=946, pose="standing", gaze=-0.8),
    }
    default_cast = {"daniel": "door", "sarah": "right"}

    def back(self, d, tod):
        _room(d, tod, wall=(224, 234, 222), accent=(84, 116, 96))
        _picture(d, 240, 170, 200, 260)
        _clock(d, 1620, 220)
        _picture(d, 540, 220, 170, 220)
        _plant(d, 300, 946, 1.0)
        d.rounded_rectangle([1500, 430, 1780, 800], radius=14, fill=WOOD,
                            outline=INK, width=3)
        _books(d, 1530, 610, 4, 0.72)
        d.rectangle([1524, 610, 1756, 626], fill=WOOD_D)
        _plant(d, 1640, 800, 0.72)
        # door frame + dark room beyond
        d.rectangle([1000, 150, 1380, 962], fill=(70, 62, 78),
                     outline=WOOD_D, width=8)
        d.rectangle([1040, 190, 1340, 962], fill=(88, 78, 96))
        # runner rug
        d.polygon([(560, 962), (1500, 962), (1620, 1060), (440, 1060)],
                  fill=(168, 84, 84), outline=INK, width=3)
        d.polygon([(360, 1700), (840, 1700), (930, 1820), (270, 1820)],
                  outline=(238, 196, 170), width=4)
        # wall lamp
        d.pieslice([1720, 200, 1844, 324], start=180, end=360,
                   fill=(250, 226, 160), outline=INK, width=3)

    def front(self, d, placed, tod):
        # half-open door panel occludes the door-slot character's left half
        for p in placed:
            if p["slot"] == "door":
                d.rectangle([1000, 150, 1186, 962], fill=(146, 98, 58),
                            outline=INK, width=4)
                d.rectangle([1030, 220, 1156, 520], fill=(132, 86, 50),
                            outline=INK, width=3)
                d.rectangle([1030, 580, 1156, 880], fill=(132, 86, 50),
                            outline=INK, width=3)
                d.ellipse([1140, 560, 1172, 592], fill=(220, 180, 90),
                          outline=INK, width=2)


class EndCard(Template):
    label = "End card"
    description = "Dark card with big text (To be continued.)"
    slots = {}
    default_cast = {}

    def back(self, d, tod):
        d.rectangle([0, 0, W, H], fill=(24, 28, 40))


TEMPLATES = {
    "kitchen": Kitchen(), "dining": Dining(), "living": Living(),
    "bedroom": Bedroom(), "child_bedroom": ChildBedroom(),
    "office": Office(), "street": Street(), "coffee_shop": CoffeeShop(),
    "hallway": Hallway(), "endcard": EndCard(),
}


def resolve_cast(template_name, cast_spec, templates=None,
                 characters=None):
    """cast_spec: None (template default) or list of {name, slot, pose}.

    Returns placed list: dicts name/slot/pose/cx/base_y/gaze/child.
    `templates`/`characters` come from the selected template pack
    (built-in family-drama sets by default).
    """
    tpl = (TEMPLATES if templates is None else templates)[template_name]
    if cast_spec is None:
        cast_spec = [dict(name=n, slot=s, pose=None)
                     for n, s in tpl.default_cast.items()]
    placed, used = [], set()
    slot_order = list(tpl.slots)
    for c in cast_spec:
        name = c["name"]
        slot = c.get("slot") or tpl.default_cast.get(name)
        if slot is None or slot not in tpl.slots or slot in used:
            slot = next((s for s in slot_order if s not in used), None)
        if slot is None:
            continue
        used.add(slot)
        spec = tpl.slots[slot]
        placed.append(dict(name=name, slot=slot,
                           pose=c.get("pose") or spec["pose"],
                           cx=spec["cx"], base_y=spec["base_y"],
                           gaze=spec["gaze"],
                           child=rig.character(name, characters)["child"]))
    return placed


def _front_shadow(front):
    """Soft drop shadow from a front-furniture alpha layer."""
    alpha = front.getchannel("A").point(lambda a: int(a * 0.34))
    shadow = Image.new("RGBA", front.size, (52, 38, 26, 0))
    shadow.putalpha(alpha.filter(ImageFilter.GaussianBlur(10)))
    return shadow


_vignette_cache = {}


def _vignette(im, strength=0.30):
    """Darken frame edges on the background only (depth, focus)."""
    key = (im.width, im.height, strength)
    mask = _vignette_cache.get(key)
    if mask is None:
        small = Image.new("L", (240, 240), 0)
        sd = ImageDraw.Draw(small)
        for i in range(120, 0, -1):
            v = int(255 * strength * (1 - i / 120) ** 1.7)
            sd.ellipse([120 - i, 120 - i, 120 + i, 120 + i], fill=v)
        mask = small.resize(im.size, Image.BILINEAR)
        _vignette_cache[key] = mask
    dark = Image.new("RGB", im.size, (38, 28, 24))
    im.paste(dark, (0, 0), mask)
    return im


def make_layers(template_name, tod, placed, templates=None,
                characters=None, canvas=(W, H)):
    """Layered shot for slide animation.

    Returns dict(background, bodies, front, front_shadow, anchors,
    canvas).  ``bodies`` is a list of dicts {name, layer, offset,
    anchor, placed}; render.py offsets body+head together at
    narration beats while background/front furniture stay put.
    """
    if canvas[1] > canvas[0]:
        return make_layers_vertical(template_name, tod, placed,
                                    templates=templates,
                                    characters=characters)
    tpl = (TEMPLATES if templates is None else templates)[template_name]
    background = Image.new("RGB", (W, H), WALL)
    tpl.back(ImageDraw.Draw(background), tod)
    # cinematic warm grade: orange wash from the light side,
    # purple shade opposite, then vignette (reference Ep6)
    _ov = Image.new("RGBA", background.size, (0, 0, 0, 0))
    _od = ImageDraw.Draw(_ov)
    _od.rectangle([0, 0, W, H], fill=(255, 150, 70, 26))
    _od.polygon([(0, 0), (W * 0.42, 0), (W * 0.18, H), (0, H)],
                fill=(70, 50, 130, 34))
    _ov = _ov.filter(ImageFilter.GaussianBlur(60))
    background.paste(_ov, (0, 0), _ov)
    _f = {"evening": 0.84, "night": 0.90, "morning": 0.94}.get(tod, 0.97)
    background = background.point(lambda v: int(v * _f))
    _vignette(background, strength=0.40)
    bodies, anchors = [], {}
    for p in placed:
        outfit = tpl.outfit.get(p["name"])
        layer, anchor, layer_base = rig.draw_body_layer(
            p["name"], p["pose"], top_override=outfit,
            characters=characters)
        offset = (int(p["cx"] - 450), int(p["base_y"] - layer_base))
        head = (offset[0] + anchor["head"][0],
                offset[1] + anchor["head"][1])
        anchors[p["name"]] = dict(head=head, head_rot=0,
                                  gaze=p["gaze"], scale=1.0)
        bodies.append(dict(name=p["name"], layer=layer, offset=offset,
                           anchor=anchors[p["name"]], placed=p))
    front = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    tpl.front(ImageDraw.Draw(front), placed, tod)
    return dict(background=background, bodies=bodies, front=front,
                front_shadow=_front_shadow(front), anchors=anchors,
                canvas=(W, H))


def make_base(template_name, tod, placed, templates=None,
              characters=None, canvas=(W, H)):
    """Static shot background: back layer + bodies + front layer (no heads).

    Kept for template contact sheets / older callers; the video
    renderer uses make_layers so characters can slide by narration.
    Returns (image, head_anchors).
    """
    layers = make_layers(template_name, tod, placed,
                         templates=templates, characters=characters,
                         canvas=canvas)
    im = layers["background"].copy()
    for body in layers["bodies"]:
        im.paste(body["layer"], body["offset"], body["layer"])
    im.paste(layers["front_shadow"], (0, 10), layers["front_shadow"])
    im.paste(layers["front"], (0, 0), layers["front"])
    return im, layers["anchors"]


# ------------------------------------------------------- 9:16 vertical
# True vertical composition for Shorts/Reels (1080x1920): portrait sets
# drawn for the tall frame, characters re-staged in columns/rows at
# portrait scale, furniture placed for vertical. NOT a crop or shrink
# of the 16:9 frame. Bodies/heads are the same approved test rig,
# drawn as layers and scaled uniformly (never stretched).
VW, VH = 1080, 1920


def _v_room(d, tod, wall=WALL, floor=FLOOR, floor_y=1420, accent=None):
    if tod == "night":
        wall = _mix(wall, NIGHT_WALL, 0.78)
        floor = _mix(floor, NIGHT_FLOOR, 0.72)
    elif tod == "evening":
        wall = _mix(wall, EVENING_WALL, 0.42)
    accent = accent or _mix(_saturate(wall, 1.9), (70, 48, 40), 0.42)
    if tod == "night":
        accent = _mix(accent, (30, 36, 64), 0.45)
    _gradient(d, [0, 0, VW, floor_y],
              _mix(wall, (255, 252, 240), 0.34),
              _mix(_saturate(wall, 1.55), (110, 76, 52), 0.20), steps=56)
    stripe = _mix(_saturate(wall, 1.85), (255, 250, 238), 0.16)
    for x in range(0, VW, 168):
        d.rectangle([x, 0, x + 84, floor_y], fill=stripe)
    _glow(d, 280, 420, 460, (255, 226, 170),
          base=_mix(wall, (255, 252, 240), 0.22), strength=0.30)
    _glow(d, VW - 280, 620, 480, _mix(accent, (255, 220, 180), 0.55),
          base=_mix(wall, (255, 252, 240), 0.18), strength=0.26)
    d.rectangle([0, 760, VW, floor_y], fill=accent)
    d.rectangle([0, 752, VW, 768],
                fill=_mix(accent, (255, 244, 220), 0.55))
    for i, x in enumerate((70, 410, 750)):
        fill = _mix(accent, (255, 240, 214), 0.16 if i % 2 else 0.30)
        d.rounded_rectangle([x, 830, x + 260, floor_y - 60], radius=14,
                            fill=fill,
                            outline=_mix(accent, (24, 18, 14), 0.30),
                            width=3)
        d.rounded_rectangle([x + 18, 852, x + 242, floor_y - 82],
                            radius=10,
                            outline=_mix(accent, (255, 244, 220), 0.45),
                            width=2)
    _gradient(d, [0, floor_y, VW, VH],
              _mix(_saturate(floor, 1.35), (255, 232, 196), 0.14),
              _mix(floor, (66, 40, 24), 0.38), steps=36)
    plank = _mix(floor, (58, 36, 22), 0.42)
    for i, y in enumerate(range(floor_y + 44, VH, 52)):
        d.line([0, y, VW, y], fill=plank, width=2)
        for x in range((i % 3) * 180, VW, 360):
            d.line([x, y, x - 28, min(VH, y + 52)], fill=plank, width=2)
    d.rectangle([0, floor_y - 8, VW, floor_y + 8], fill=BASEBOARD)
    d.ellipse([70, 1540, 1010, 1780], fill=_mix(RUG, (40, 70, 64), 0.28))
    d.ellipse([92, 1554, 988, 1766], fill=RUG,
              outline=(70, 118, 106), width=3)
    d.ellipse([170, 1590, 910, 1730], outline=(214, 232, 220), width=3)
    if tod in ("evening", "night"):
        _glow(d, VW // 2, 360, 430,
              (255, 214, 150) if tod == "evening" else (150, 170, 220),
              base=_mix(wall, (255, 252, 240), 0.16),
              strength=0.20 if tod == "evening" else 0.13)


def _v_backdrop(d, template_name, tod):
    """Portrait set dressing per template (upper frame; characters
    occupy the lower two-thirds)."""
    if template_name == "street":
        sky = (30, 42, 78) if tod == "night" else \
              (250, 196, 150) if tod == "evening" else (168, 214, 240)
        d.rectangle([0, 0, VW, VH], fill=sky)
        d.ellipse([830, 90, 960, 220],
                  fill=(245, 240, 214) if tod == "night" else (255, 205, 70))
        for hx, col in ((30, (240, 214, 180)), (390, (222, 232, 240)),
                        (750, (240, 222, 200))):
            d.rectangle([hx, 470, hx + 300, 900], fill=col, outline=INK,
                        width=3)
            d.polygon([(hx - 18, 470), (hx + 150, 350), (hx + 318, 470)],
                      fill=(160, 84, 64), outline=INK)
            d.rectangle([hx + 108, 720, hx + 192, 900], fill=WOOD_D,
                        outline=INK, width=3)
            for wx in (hx + 36, hx + 200):
                d.rectangle([wx, 560, wx + 64, 650],
                            fill=(255, 226, 150) if tod in ("evening", "night")
                            else (191, 224, 238), outline=INK, width=3)
        d.rectangle([0, 900, VW, 1720], fill=(196, 190, 178))
        d.rectangle([0, 1720, VW, VH], fill=(92, 96, 104))
        for x in range(40, VW, 260):
            d.rectangle([x, 1790, x + 130, 1806], fill=(245, 240, 214))
        return
    if template_name == "endcard":
        d.rectangle([0, 0, VW, VH], fill=(24, 28, 40))
        return
    wall = {"child_bedroom": (250, 222, 226), "kitchen": (247, 214, 166),
            "living": (245, 211, 162), "bedroom": (216, 204, 232),
            "dining": (246, 214, 192)}.get(template_name, WALL)
    if template_name == "office":
        wall = (64, 78, 110) if tod == "night" else (226, 232, 238)
    if template_name == "coffee_shop":
        wall = (244, 222, 192)
    _v_room(d, tod, wall=wall)
    if template_name == "kitchen":
        _window(d, 70, 110, 330, 330, tod)
        # wall cabinets with panel + handle, shelf with jars/plant
        for cx0 in (470, 710):
            _gradient(d, [cx0, 110, cx0 + 220, 310], (164, 188, 178),
                      (128, 156, 146), steps=24)
            d.rectangle([cx0, 110, cx0 + 220, 310], outline=INK, width=3)
            d.rounded_rectangle([cx0 + 18, 128, cx0 + 202, 292],
                                radius=8, outline=(104, 132, 122), width=3)
            d.rounded_rectangle([cx0 + 92, 276, cx0 + 128, 290],
                                radius=5, fill=(70, 58, 44))
        d.rectangle([80, 520, 430, 538], fill=WOOD_D)
        for jx, col in ((110, (232, 176, 92)), (190, (196, 96, 84)),
                        (270, (104, 164, 128))):
            d.rounded_rectangle([jx, 452, jx + 58, 520], radius=9,
                                fill=col, outline=INK, width=2)
            d.rectangle([jx + 8, 438, jx + 50, 454], fill=(92, 64, 42))
        _plant(d, 392, 520, 0.72)
        # tiled backsplash behind the counter zone
        for ty in range(560, 930, 62):
            for tx in range(450, 1080, 86):
                d.rectangle([tx, ty, tx + 80, ty + 56],
                            fill=(196, 226, 220) if ((tx + ty) // 62) % 2
                            else (178, 214, 208),
                            outline=(150, 186, 180), width=2)
        # fridge: shadow, gradient doors, handles, magnets + note
        d.rounded_rectangle([772, 436, 982, 936], radius=18,
                            fill=(150, 140, 128))
        _gradient(d, [760, 420, 970, 920], (226, 234, 240),
                  (196, 210, 222), steps=32)
        d.rounded_rectangle([760, 420, 970, 920], radius=18,
                            outline=INK, width=3)
        d.line([760, 620, 970, 620], fill=INK, width=3)
        d.rectangle([936, 500, 948, 580], fill=(120, 134, 146))
        d.rectangle([936, 650, 948, 760], fill=(120, 134, 146))
        d.rectangle([846, 470, 912, 556], fill=(255, 252, 240),
                    outline=(170, 160, 140), width=2)
        for mx, my, col in ((800, 490, (232, 90, 80)),
                            (824, 560, (244, 196, 72)),
                            (798, 720, (92, 176, 120))):
            d.ellipse([mx - 11, my - 11, mx + 11, my + 11], fill=col,
                      outline=INK, width=2)
        # pendant lamp over the room centre
        d.line([540, 0, 540, 150], fill=INK, width=5)
        d.pieslice([462, 120, 618, 276], start=180, end=360,
                   fill=(205, 110, 72), outline=INK, width=3)
        d.ellipse([518, 196, 562, 240],
                  fill=(255, 232, 160) if tod in ("evening", "night")
                  else (240, 236, 220))
    elif template_name == "dining":
        _picture(d, 90, 250, 250, 330)
        _picture(d, 740, 300, 220, 280)
        d.line([540, 0, 540, 300], fill=INK, width=6)
        d.pieslice([458, 270, 622, 434], start=180, end=360,
                   fill=(205, 110, 72), outline=INK, width=3)
        glow = (255, 232, 160) if tod in ("evening", "night") \
            else (240, 236, 220)
        d.ellipse([512, 392, 568, 448], fill=glow)
    elif template_name == "living":
        d.rounded_rectangle([240, 120, 840, 470], radius=12,
                            fill=(36, 42, 56), outline=INK, width=3)
        d.rectangle([262, 142, 818, 448],
                    fill=(120, 170, 205) if tod != "night" else (70, 100, 140))
        d.ellipse([420, 220, 580, 360], fill=(255, 220, 130))
        _window(d, 60, 560, 250, 280, tod)
    elif template_name in ("bedroom", "child_bedroom"):
        _window(d, 70, 110, 290, 310, tod)
        if template_name == "child_bedroom":
            d.rectangle([700, 150, 920, 370], fill=(255, 252, 240),
                        outline=INK, width=3)
            d.ellipse([790, 185, 850, 245], fill=(255, 205, 70))
            for fx, col in ((750, (40, 73, 85)), (810, (232, 120, 155)),
                            (870, (56, 107, 94))):
                d.ellipse([fx - 16, 275, fx + 16, 307], fill=col)
                d.rectangle([fx - 12, 307, fx + 12, 353], fill=col)
        # headboard + pillows (bedding front layer drawn after bodies)
        d.rounded_rectangle([90, 760, 990, 1120], radius=26,
                            fill=WOOD, outline=INK, width=3)
        for px in (320, 760):
            d.rounded_rectangle([px - 170, 860, px + 170, 1040], radius=34,
                                fill=(252, 250, 244), outline=INK, width=3)
    elif template_name == "office":
        sky = (24, 34, 68) if tod == "night" else (191, 224, 238)
        d.rectangle([330, 90, 1010, 620], fill=sky, outline=INK, width=6)
        d.line([670, 90, 670, 620], fill=INK, width=5)
        for bx, bh, bw_ in ((360, 320, 120), (510, 420, 120),
                            (700, 350, 130), (860, 460, 120)):
            d.rectangle([bx, 620 - bh, bx + bw_, 620], fill=(44, 54, 84))
            for wy in range(620 - bh + 26, 600, 44):
                for wx in range(bx + 16, bx + bw_ - 16, 36):
                    lit = (wx * 7 + wy * 13) % 3 != 0
                    d.rectangle([wx, wy, wx + 18, wy + 24],
                                fill=(255, 214, 110)
                                if lit and tod == "night"
                                else (150, 180, 205))
        d.ellipse([80, 140, 260, 320], fill=(252, 250, 244),
                  outline=INK, width=5)
        d.line([170, 230, 170, 175], fill=INK, width=8)
        d.line([170, 230, 225, 230], fill=INK, width=8)
    elif template_name == "coffee_shop":
        _window(d, 60, 110, 300, 320, tod)
        d.rounded_rectangle([430, 100, 1010, 400], radius=14,
                            fill=(52, 58, 64), outline=INK, width=3)
        d.text((720, 165), "COFFEE", fill=(255, 226, 160), anchor="mm",
               font=fonts.load_font(54))
        for i, lw in enumerate((420, 340, 460, 300)):
            d.rectangle([480, 225 + i * 42, 480 + lw, 243 + i * 42],
                        fill=(220, 226, 232))
    elif template_name == "hallway":
        _picture(d, 90, 170, 200, 260)
        d.rectangle([430, 180, 900, 1700], fill=(70, 62, 78),
                    outline=WOOD_D, width=8)
        d.rectangle([470, 220, 860, 1700], fill=(88, 78, 96))
        d.polygon([(300, 1700), (900, 1700), (1010, 1840), (190, 1840)],
                  fill=(168, 84, 84), outline=INK, width=3)
        d.polygon([(360, 1700), (840, 1700), (930, 1820), (270, 1820)],
                  outline=(238, 196, 170), width=4)
        d.pieslice([920, 220, 1044, 344], start=180, end=360,
                   fill=(250, 226, 160), outline=INK, width=3)
    else:
        _window(d, 70, 110, 320, 320, tod)
        _picture(d, 700, 140)


def _v_columns(n):
    """(cx list, body scale) for n characters across the portrait frame."""
    return {0: ([], 1.0), 1: ([540], 1.32), 2: ([300, 780], 1.16),
            3: ([235, 540, 845], 1.10),
            4: ([230, 470, 710, 920], 0.82)}.get(
                n, ([540] * n, 0.82))


def make_layers_vertical(template_name, tod, placed, templates=None,
                       characters=None):
    """9:16 layered shot: portrait set + re-staged body layers.

    Characters keep their poses and slot order; columns/scale adapt to
    cast size so nobody is cut off. Returns the same layer dict as
    make_layers, with per-character head `scale`."""
    tpl = (TEMPLATES if templates is None else templates)[template_name]
    background = Image.new("RGB", (VW, VH), WALL)
    d = ImageDraw.Draw(background)
    _v_backdrop(d, template_name, tod)
    _vignette(background, strength=0.26)

    ordered = sorted(placed, key=lambda p: p["cx"])
    columns, scale = _v_columns(len(ordered))
    anchors = {}
    staged = []
    for p, cx in zip(ordered, columns):
        ch = rig.character(p["name"], characters)
        pose = p["pose"]
        sc = min(scale, 1.0) if pose == "lying-bed" else scale
        if pose == "lying-bed":
            base_y = 950
        elif pose.startswith("seated"):
            base_y = 1700 - 164 * sc     # shoes land on the floor line
        else:
            base_y = 1700
        staged.append(dict(p, v_cx=cx, v_base_y=base_y, v_scale=sc,
                           child=ch["child"]))

    # furniture behind bodies: sofa back / chairs
    for p in staged:
        cx, base_y, sc = p["v_cx"], p["v_base_y"], p["v_scale"]
        if p["pose"] == "seated-sofa":
            d.rounded_rectangle([cx - 250 * sc, base_y - 330 * sc,
                                 cx + 250 * sc, base_y + 90 * sc],
                                radius=36, fill=(122, 112, 168),
                                outline=INK, width=3)
        elif p["pose"].startswith("seated") and \
                p["pose"] != "seated-bed-edge":
            half = (88 if p["child"] else 98) * sc
            d.rounded_rectangle([cx - half, base_y - 240 * sc,
                                 cx + half, base_y + 10 * sc],
                                radius=16, fill=WOOD, outline=INK, width=3)
            d.rounded_rectangle([cx - half + 22 * sc, base_y - 214 * sc,
                                 cx + half - 22 * sc, base_y - 30 * sc],
                                radius=12, fill=(146, 98, 58),
                                outline=INK, width=2)

    # bodies (uniform scale only — proportions untouched)
    bodies = []
    for p in staged:
        outfit = tpl.outfit.get(p["name"])
        layer, anchor, layer_base = rig.draw_body_layer(
            p["name"], p["pose"], top_override=outfit,
            characters=characters)
        sc = p["v_scale"]
        scaled = layer.resize((int(layer.width * sc),
                               int(layer.height * sc)), Image.LANCZOS)
        ox = int(p["v_cx"] - 450 * sc)
        oy = int(p["v_base_y"] - layer_base * sc)
        hx = ox + anchor["head"][0] * sc
        hy = oy + anchor["head"][1] * sc
        anchors[p["name"]] = dict(head=(hx, hy), head_rot=0,
                                  gaze=p["gaze"], scale=sc)
        bodies.append(dict(name=p["name"], layer=scaled,
                           offset=(ox, oy), anchor=anchors[p["name"]],
                           placed=p))

    # furniture in front: table/desk slab, counter, blanket, door panel
    front = Image.new("RGBA", (VW, VH), (0, 0, 0, 0))
    d = ImageDraw.Draw(front)
    seated_table = [p for p in staged
                    if p["pose"] in ("seated-table", "seated-desk")]
    if seated_table:
        top_y = min(p["v_base_y"] - 92 * p["v_scale"] for p in seated_table)
        d.rectangle([70, top_y, 1010, top_y + 38], fill=WOOD,
                    outline=INK, width=3)
        d.rectangle([70, top_y, 1010, top_y + 14], fill=(146, 98, 58))
        for lx in (110, 930):
            d.rectangle([lx, top_y + 38, lx + 42, 1700], fill=WOOD_D,
                        outline=INK, width=2)
        for p in seated_table:
            sc = p["v_scale"]
            sh_dx = (50 if p["child"] else 64) * sc
            hr = (14 if p["child"] else 16) * sc
            hand(d, (p["v_cx"] - sh_dx - 2 * sc, top_y + 6), hr)
            hand(d, (p["v_cx"] + sh_dx + 2 * sc, top_y + 6), hr)
            px = p["v_cx"]
            d.ellipse([px - 62, top_y - 26, px + 62, top_y + 2],
                      fill=(240, 244, 248), outline=INK, width=2)
            d.ellipse([px - 40, top_y - 48, px + 40, top_y - 16],
                      fill=(205, 220, 232), outline=INK, width=2)
        if template_name == "office":
            cx = seated_table[0]["v_cx"]
            d.rounded_rectangle([cx - 100, top_y - 152, cx + 100, top_y],
                                radius=10, fill=(52, 58, 72),
                                outline=INK, width=3)
            d.rectangle([cx - 84, top_y - 136, cx + 84, top_y - 16],
                        fill=(178, 216, 238))
    for p in staged:
        if p["pose"] == "standing-counter":
            sc = p["v_scale"]
            top_y = p["v_base_y"] - 300 * sc
            x0 = max(0, p["v_cx"] - 300)
            d.rectangle([x0, top_y, VW, 1700], fill=(122, 102, 88),
                        outline=INK, width=3)
            d.rectangle([x0, top_y, VW, top_y + 32],
                        fill=(168, 146, 122))
            # cabinet doors + handles on the counter front
            door_w = max(150, (VW - x0 - 60) // 2)
            for i in range(2):
                dx0 = x0 + 30 + i * (door_w + 24)
                if dx0 + door_w > VW - 16:
                    break
                d.rounded_rectangle([dx0, top_y + 64, dx0 + door_w, 1640],
                                    radius=14, fill=(110, 90, 76),
                                    outline=(84, 68, 56), width=3)
                d.rounded_rectangle(
                    [dx0 + door_w // 2 - 34, top_y + 92,
                     dx0 + door_w // 2 + 34, top_y + 108],
                    radius=7, fill=(222, 196, 150))
            hand(d, (p["v_cx"] - 72 * sc, top_y + 4), 16 * sc)
            hand(d, (p["v_cx"] + 72 * sc, top_y + 4), 16 * sc)
            if template_name == "kitchen":
                d.rounded_rectangle([x0 + 60, top_y - 126, x0 + 220, top_y],
                                    radius=14, fill=(52, 58, 72),
                                    outline=INK, width=3)
                d.rectangle([x0 + 90, top_y - 90, x0 + 190, top_y - 40],
                            fill=(96, 60, 34))
    if any(p["pose"] == "lying-bed" for p in staged):
        col = (232, 150, 175) if template_name == "child_bedroom" \
            else (92, 146, 168)
        d.rounded_rectangle([90, 1060, 990, 1480], radius=30, fill=col,
                            outline=INK, width=3)
        d.rectangle([90, 1060, 990, 1106],
                    fill=tuple(min(255, c + 28) for c in col))
        d.rectangle([90, 1440, 990, 1500], fill=WOOD_D, outline=INK,
                    width=3)
    for p in staged:
        if p["slot"] == "door":
            cx = p["v_cx"]
            d.rectangle([cx - 235, 180, cx + 6, 1700],
                        fill=(146, 98, 58), outline=INK, width=4)
            d.rectangle([cx - 205, 260, cx - 24, 760],
                        fill=(132, 86, 50), outline=INK, width=3)
            d.rectangle([cx - 205, 840, cx - 24, 1620],
                        fill=(132, 86, 50), outline=INK, width=3)
            d.ellipse([cx - 42, 900, cx - 10, 932],
                      fill=(220, 180, 90), outline=INK, width=2)
    return dict(background=background, bodies=bodies, front=front,
                front_shadow=_front_shadow(front), anchors=anchors,
                canvas=(VW, VH))


def make_base_vertical(template_name, tod, placed, templates=None,
                       characters=None):
    """Static 9:16 composite (compat wrapper over make_layers_vertical)."""
    layers = make_layers_vertical(template_name, tod, placed,
                                  templates=templates,
                                  characters=characters)
    im = layers["background"].copy()
    for body in layers["bodies"]:
        im.paste(body["layer"], body["offset"], body["layer"])
    im.paste(layers["front_shadow"], (0, 10), layers["front_shadow"])
    im.paste(layers["front"], (0, 0), layers["front"])
    return im, layers["anchors"]
