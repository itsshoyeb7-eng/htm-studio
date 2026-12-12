"""Character rig: palette, body primitives, expressive head layer, poses.

Bodies are the approved test-1min rig (expr_render_v2.py): sleeved upper
arms + skin forearms + circle hands, STRAIGHT legs, tapered torsos with
collar patch. No IK limbs (those made the crooked bowed legs Shoyeb
rejected). Heads are a separate layer pasted per frame so expressions,
blinking and mouth movement animate while bodies stay still and straight.
"""
from PIL import Image, ImageDraw

W, H = 1920, 1080

# palette (sampled from the approved test stills)
WALL = (246, 238, 223); FLOOR = (201, 168, 124); BASEBOARD = (110, 90, 74)
SKIN = (239, 195, 154); BLUSH = (240, 178, 158)
HAIR_D = (58, 44, 28); HAIR_S = (74, 46, 28); HAIR_MIA = (122, 79, 45)
SHIRT_D = (34, 44, 78); PANTS_D = (40, 48, 78); DRESS_S = (196, 132, 128)
DRESS_MIA = (232, 120, 155); INK = (58, 44, 28); SHADOW = (170, 135, 95)
WOOD = (122, 79, 45); WOOD_D = (96, 60, 34); RUG = (92, 146, 132)
WHITE_SHIRT = (240, 242, 245); SUIT = (84, 92, 110); DRESS_EMMA = (128, 92, 160)

CHARACTERS = {
    "daniel": dict(female=False, hair=HAIR_D, top=SHIRT_D, pants=PANTS_D,
                   rx=71, ry=103, head_scale=300, child=False, bow=False,
                   shoe=(20, 20, 20)),
    "sarah":  dict(female=True, hair=HAIR_S, top=DRESS_S, pants=PANTS_D,
                   rx=71, ry=103, head_scale=300, child=False, bow=False,
                   shoe=(96, 60, 34)),
    "mia":    dict(female=True, hair=HAIR_MIA, top=DRESS_MIA, pants=None,
                   rx=68, ry=92, head_scale=252, child=True, bow=True,
                   shoe=(200, 60, 110)),
    "boss":   dict(female=False, hair=(90, 90, 90), top=SUIT, pants=(52, 56, 66),
                   rx=71, ry=103, head_scale=300, child=False, bow=False,
                   shoe=(20, 20, 20)),
    "emma":   dict(female=True, hair=(44, 32, 24), top=DRESS_EMMA, pants=PANTS_D,
                   rx=71, ry=103, head_scale=300, child=False, bow=False,
                   shoe=(96, 60, 34)),
}
_FEMALE_NAMES = {"sarah", "mia", "emma", "wife", "mother", "mom", "sister",
                 "girl", "woman", "lady", "aunt", "grandma"}


def character(name, characters=None):
    """Character dict by name; `characters` is a template pack's cast
    (defaults to the built-in family-drama cast). Unknown names get a
    generic adult."""
    pool = CHARACTERS if characters is None else characters
    name = (name or "").strip().lower()
    if name in pool:
        return pool[name]
    female = name in _FEMALE_NAMES
    return dict(female=female, hair=HAIR_S if female else HAIR_D,
                top=DRESS_EMMA if female else SHIRT_D, pants=PANTS_D,
                rx=71, ry=103, head_scale=300, child=False, bow=False,
                shoe=(20, 20, 20))


# ---------------------------------------------------------------- primitives
def seg(d, p1, p2, w, fill):
    """Outlined capsule segment (test-rig arm/leg piece)."""
    for ww, col in ((w + 6, INK), (w, fill)):
        d.line([p1, p2], fill=col, width=ww)
        r = ww / 2
        for p in (p1, p2):
            d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=col)


def _shade(color, amount):
    return tuple(max(0, min(255, c + amount)) for c in color)


def hand(d, c, r=16):
    """Rounded hand with a thumb/finger suggestion (not a plain dot)."""
    x, y = c
    d.ellipse([x - r, y - r, x + r, y + r], fill=SKIN,
              outline=INK, width=3)
    # thumb + two soft finger separations; kept subtle at video size
    d.arc([x - r * 0.72, y - r * 0.25, x + r * 0.05, y + r * 0.72],
          95, 245, fill=(196, 143, 105), width=max(2, int(r * 0.14)))
    for dx in (-0.28, 0.08, 0.42):
        d.line([(x + dx * r, y + r * 0.38),
                (x + dx * r, y + r * 0.78)],
               fill=(205, 155, 115), width=max(2, int(r * 0.12)))


def arm(d, shoulder, elbow, hand_c, sleeve, upper_w=31, fore_w=26, hand_r=14):
    """Sleeved upper arm with cuff shading + skin forearm + hand.

    The elbow is only a gentle clothing joint; the arm line itself is
    kept clean and near-straight so bodies never read crooked.
    """
    seg(d, shoulder, elbow, upper_w, sleeve)
    # soft sleeve shading along the lower edge
    d.line([(shoulder[0], shoulder[1] + upper_w * 0.22),
            (elbow[0], elbow[1] + upper_w * 0.22)],
           fill=_shade(sleeve, -24), width=max(3, int(upper_w * 0.18)))
    seg(d, elbow, hand_c, fore_w, SKIN)
    # cuff band where sleeve meets forearm (a band, not a joint dot)
    d.line([(elbow[0] - upper_w * 0.42, elbow[1] - 4),
            (elbow[0] + upper_w * 0.42, elbow[1] - 4)],
           fill=_shade(sleeve, 26), width=7)
    hand(d, hand_c, hand_r)


def torso(d, cx, top_y, bot_y, top_w, bot_w, fill, female=False,
          child=False):
    """Tapered, rounded-shoulder torso/dress with soft shading.

    Straight centre line, symmetric shoulders and hem — pretty, never
    bent.  Female/child tops flare into a dress with sash + hem;
    adult male tops get collar, placket, buttons and a pocket.
    """
    shoulder_r = 24 if not child else 18
    pts = [(cx - top_w / 2 + shoulder_r, top_y),
           (cx + top_w / 2 - shoulder_r, top_y),
           (cx + top_w / 2, top_y + shoulder_r),
           (cx + bot_w / 2, bot_y - 16),
           (cx + bot_w / 2 - 16, bot_y),
           (cx - bot_w / 2 + 16, bot_y),
           (cx - bot_w / 2, bot_y - 16),
           (cx - top_w / 2, top_y + shoulder_r)]
    d.polygon(pts, fill=fill)
    # side shading + centre light (soft, flat-cartoon modelling)
    d.polygon([(cx + top_w * 0.18, top_y + 4),
               (cx + top_w / 2, top_y + shoulder_r),
               (cx + bot_w / 2, bot_y - 16),
               (cx + bot_w / 2 - 16, bot_y),
               (cx + bot_w * 0.20, bot_y)],
              fill=_shade(fill, -20))
    d.polygon([(cx - top_w * 0.30, top_y + 8),
               (cx - top_w * 0.05, top_y + 8),
               (cx - bot_w * 0.02, bot_y),
               (cx - bot_w * 0.34, bot_y)],
              fill=_shade(fill, 13))
    d.line(pts + [pts[0]], fill=INK, width=3, joint="curve")
    # gentle cloth folds (vertical, symmetric — no crooked lines)
    fold = _shade(fill, -30)
    for fx in (-0.28, 0.28):
        d.line([(cx + top_w * fx, top_y + 74),
                (cx + bot_w * fx, bot_y - 24)], fill=fold, width=3)
    if female or child:
        # neckline, sash and hem band
        d.pieslice([cx - 34, top_y - 24, cx + 34, top_y + 42],
                   0, 180, fill=SKIN, outline=INK, width=2)
        # cream V inset (reference sweater grammar)
        d.polygon([(cx - 36, top_y + 6), (cx + 36, top_y + 6),
                   (cx, top_y + (bot_y - top_y) * 0.52)],
                  fill=(246, 234, 214), outline=INK)
        sash_y = top_y + (bot_y - top_y) * 0.48
        d.rectangle([cx - bot_w * 0.40, sash_y, cx + bot_w * 0.40,
                     sash_y + 18], fill=_shade(fill, -34))
        d.rectangle([cx - bot_w / 2 + 8, bot_y - 22,
                     cx + bot_w / 2 - 8, bot_y - 6],
                    fill=_shade(fill, 24))
        # small collar points
        d.polygon([(cx - 34, top_y + 4), (cx, top_y + 34),
                   (cx - 8, top_y + 4)], fill=_shade(fill, 28),
                  outline=INK)
        d.polygon([(cx + 34, top_y + 4), (cx, top_y + 34),
                   (cx + 8, top_y + 4)], fill=_shade(fill, 28),
                  outline=INK)
    else:
        # shirt collar, placket, buttons, pocket
        d.polygon([(cx - 42, top_y + 2), (cx, top_y + 48),
                   (cx - 10, top_y + 2)], fill=_shade(fill, 30),
                  outline=INK)
        d.polygon([(cx + 42, top_y + 2), (cx, top_y + 48),
                   (cx + 10, top_y + 2)], fill=_shade(fill, 30),
                  outline=INK)
        d.line([(cx, top_y + 48), (cx, bot_y - 14)],
               fill=_shade(fill, -38), width=4)
        for by in range(int(top_y + 82), int(bot_y - 34), 54):
            d.ellipse([cx - 5, by - 5, cx + 5, by + 5],
                      fill=_shade(fill, 48), outline=INK, width=1)
        d.rounded_rectangle([cx + 28, top_y + 92, cx + 66, top_y + 138],
                            radius=6, outline=_shade(fill, -42), width=3)


def neck(d, cx, top_y, bot_y, w=34):
    d.rectangle([cx - w / 2, top_y, cx + w / 2, bot_y], fill=SKIN)
    # soft jaw shadow so the head sits on the body, not floating
    d.rectangle([cx - w / 2, top_y, cx + w / 2, top_y + 16],
                fill=(214, 164, 126))


def straight_leg(d, cx, top_y, ankle_y, w=38, fill=PANTS_D):
    """Perfectly vertical trouser leg with crease + cuff."""
    d.rectangle([cx - w / 2, top_y, cx + w / 2, ankle_y],
                fill=fill, outline=INK, width=3)
    d.rectangle([cx + w * 0.12, top_y, cx + w / 2, ankle_y],
                fill=_shade(fill, -16))
    d.line([(cx, top_y + 8), (cx, ankle_y - 22)],
           fill=_shade(fill, 26), width=3)
    d.rectangle([cx - w / 2, ankle_y - 18, cx + w / 2, ankle_y],
                fill=_shade(fill, 18), outline=INK, width=2)


def shoe(d, cx, cy, fill, w=58):
    """Shoe with sole + highlight, toe pointing outward-neutral."""
    d.rounded_rectangle([cx - w / 2, cy - 13, cx + w / 2, cy + 7],
                        radius=10, fill=fill, outline=INK, width=2)
    d.rectangle([cx - w / 2 + 3, cy + 3, cx + w / 2 - 3, cy + 10],
                fill=(245, 240, 230), outline=INK, width=1)
    d.ellipse([cx - w * 0.28, cy - 10, cx + w * 0.08, cy - 2],
              fill=_shade(fill, 42))


def shadow(d, cx, cy, rx):
    """Soft layered contact shadow (no hard flat ellipse)."""
    for scale, col in ((1.0, (188, 154, 112)), (0.78, (172, 136, 94)),
                       (0.52, (156, 120, 80))):
        d.ellipse([cx - rx * scale, cy - 12 * scale,
                   cx + rx * scale, cy + 12 * scale], fill=col)


def chair(d, cx, back_top, seat_y, half_w=96, floor_y=962):
    """Wooden chair with cushion, rails and soft shading."""
    d.rounded_rectangle([cx - half_w, back_top, cx + half_w, seat_y + 6],
                        radius=20, fill=WOOD, outline=INK, width=3)
    d.rounded_rectangle([cx - half_w + 20, back_top + 24,
                         cx + half_w - 20, seat_y - 28],
                        radius=16, fill=(158, 104, 62), outline=INK,
                        width=2)
    d.rounded_rectangle([cx - half_w + 34, back_top + 42,
                         cx + half_w - 34, seat_y - 48],
                        radius=14, fill=(176, 122, 76))
    d.rectangle([cx - half_w - 8, seat_y, cx + half_w + 8, seat_y + 22],
                fill=WOOD_D, outline=INK, width=3)
    d.rounded_rectangle([cx - half_w - 2, seat_y - 8,
                         cx + half_w + 2, seat_y + 12], radius=8,
                        fill=(196, 128, 96), outline=INK, width=2)
    for lx in (cx - half_w + 8, cx + half_w - 32):
        d.rectangle([lx, seat_y + 22, lx + 24, floor_y],
                    fill=WOOD_D, outline=INK, width=2)
        d.rectangle([lx + 14, seat_y + 22, lx + 24, floor_y],
                    fill=_shade(WOOD_D, -18))


# ---------------------------------------------------------------- head layer
def draw_head_layer(rx, ry, hair, female, p, mouth_open, blink, bow=False):
    """Expressive, polished head on a 340x340 transparent layer.

    Soft face shading, ears, shaped hair with shine/strands (female
    hair falls in smooth waves, not two flat panels), lashes, iris
    highlights and lips.  Expression parameters are unchanged, so
    blinking / envelope mouth / per-beat emotions keep working.
    """
    import math
    S_ = 340
    im = Image.new("RGBA", (S_, S_), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = cy = S_ // 2
    hair_dark = _shade(hair, -22)
    hair_light = _shade(hair, 34)
    if female:
        # Long hair mass behind the face: one smooth rounded shape
        # with wavy lower edge, wider than the face, ending below chin.
        pts = []
        for i in range(41):
            a = math.radians(180 + i * (180 / 40))
            pts.append((cx + (rx + 13) * math.cos(a),
                        cy - 6 + (ry + 10) * math.sin(a)))
        # right side down with gentle wave
        for i in range(1, 13):
            u = i / 12
            pts.append((cx + rx + 13 - 10 * math.sin(u * math.pi),
                        cy - 6 + u * (ry + 42)))
        # wavy hem right -> left
        for i in range(1, 17):
            u = i / 16
            x = cx + (rx + 3) - u * 2 * (rx + 3)
            y = cy + ry + 36 + 9 * math.sin(u * math.pi * 5)
            pts.append((x, y))
        for i in range(11, 0, -1):
            u = i / 12
            pts.append((cx - rx - 13 + 10 * math.sin(u * math.pi),
                        cy - 6 + u * (ry + 42)))
        d.polygon(pts, fill=hair + (255,))
        d.line(pts + [pts[0]], fill=hair_dark + (255,), width=3,
               joint="curve")
        # strand shine lines
        for off in (-58, -34, 34, 58):
            strand = [(cx + off + 7 * math.sin((yy - cy) / 34.0), yy)
                      for yy in range(cy - ry + 26, cy + ry + 22, 12)]
            d.line(strand, fill=_shade(hair, 18) + (255,), width=3,
                   joint="curve")
    # ears
    for sgn in (-1, 1):
        ex = cx + sgn * (rx - 2)
        d.ellipse([ex - 13, cy - 4, ex + 13, cy + 34],
                  fill=SKIN + (255,), outline=INK + (255,), width=3)
        d.arc([ex - 7, cy + 4, ex + 7, cy + 26], 90, 270,
              fill=(196, 143, 105, 255), width=3)
    # face with soft side shade + forehead light
    d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry],
              fill=SKIN + (255,), outline=INK + (255,), width=4)
    # Opaque, very subtle modelling (alpha fills would punch holes
    # in the RGBA head layer and show the set through the face).
    d.ellipse([cx + rx * 0.46, cy - ry * 0.58, cx + rx * 0.92,
               cy + ry * 0.66], fill=(236, 190, 149, 255))
    d.ellipse([cx - rx * 0.52, cy - ry * 0.78, cx + rx * 0.22,
               cy - ry * 0.34], fill=(244, 205, 168, 255))
    # hair cap / fringe with a soft centre sweep
    pts = []
    for i in range(25):
        a = math.radians(196 + i * (148 / 24))
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    for i in range(24, -1, -1):
        u = i / 24
        x = cx - (rx - 6) + 2 * (rx - 6) * u
        y = cy - ry * 0.70 + 15 * math.sin(math.pi * u) \
            - 7 * math.sin(2 * math.pi * u)
        pts.append((x, y))
    d.polygon(pts, fill=hair + (255,))
    # shine sweep on the hair cap
    shine = [(cx - rx * 0.62 + i * 7,
              cy - ry * 0.88 + 10 * math.sin(i / 5.0))
             for i in range(15)]
    d.line(shine, fill=_shade(hair, 20) + (255,), width=4, joint="curve")
    if not female:
        # neat side hair above ears
        for sgn in (-1, 1):
            d.rounded_rectangle(
                [cx + sgn * rx - (16 if sgn > 0 else 2), cy - ry * 0.52,
                 cx + sgn * rx + (2 if sgn > 0 else 16), cy + 8],
                radius=8, fill=hair + (255,))
    # blush (soft, grows with smile)
    bw = 16 + 11 * max(0.0, p["smile"])
    for sgn in (-1, 1):
        bx = cx + sgn * (rx - 31)
        d.ellipse([bx - bw, cy + 23, bx + bw, cy + 23 + bw * 0.72],
                  fill=(242, 186, 164, 255))
        d.ellipse([bx - bw * 0.55, cy + 27, bx + bw * 0.55,
                   cy + 27 + bw * 0.42], fill=(245, 194, 170, 255))
    lid = max(p["lid"], blink)
    for sgn in (-1, 1):
        ex = cx + sgn * 29
        ey = cy - 8
        ew, eh = 12.5, 16 * p["wide"]
        if p["happy"] > 0.5:
            d.arc([ex - ew, ey - 7, ex + ew, ey + 21], start=198,
                  end=342, fill=INK + (255,), width=7)
            # happy lash flicks
            d.line([(ex - ew, ey + 4), (ex - ew - 7, ey - 2)],
                   fill=INK + (255,), width=4)
            d.line([(ex + ew, ey + 4), (ex + ew + 7, ey - 2)],
                   fill=INK + (255,), width=4)
            continue
        d.ellipse([ex - ew, ey - eh, ex + ew, ey + eh],
                  fill=(255, 255, 255, 255), outline=INK + (255,),
                  width=3)
        px = ex + p["lookx"] * 5
        py = ey + p["looky"] * 5
        # iris + pupil + highlights
        d.ellipse([px - 7, py - 9, px + 7, py + 9],
                  fill=(92, 58, 38, 255))
        d.ellipse([px - 3.5, py - 5, px + 3.5, py + 5],
                  fill=INK + (255,))
        d.ellipse([px - 4, py - 8, px + 1, py - 3],
                  fill=(255, 255, 255, 255))
        d.ellipse([px + 2, py + 3, px + 5, py + 6],
                  fill=(255, 255, 255, 210))
        # upper lash line (thicker for female characters)
        d.arc([ex - ew - 1, ey - eh - 2, ex + ew + 1, ey + eh],
              start=185, end=355, fill=INK + (255,),
              width=6 if female else 4)
        if female:
            for lx, ly, dx, dy in ((-ew, -4, -8, -7), (ew, -4, 8, -7)):
                d.line([(ex + lx, ey + ly), (ex + lx + dx, ey + ly + dy)],
                       fill=INK + (255,), width=4)
        if lid > 0.03:
            ytop = ey - eh - 2
            yedge = ey - eh + 2 * eh * min(lid, 1.0)
            poly = [(ex - ew - 2, ytop), (ex + ew + 2, ytop)]
            for i in range(10, -1, -1):
                u = i / 10
                poly.append((ex - ew + 2 * ew * u,
                             yedge - 7 * math.sin(math.pi * u)
                             * (1 - lid * 0.5)))
            d.polygon(poly, fill=SKIN + (255,))
            edge = [(ex - ew + 2 * ew * (i / 10),
                     yedge - 7 * math.sin(math.pi * (i / 10))
                     * (1 - lid * 0.5)) for i in range(11)]
            d.line(edge, fill=INK + (255,), width=5, joint="curve")
    # brows: tapered strokes, expression angle preserved
    for sgn in (-1, 1):
        ex = cx + sgn * 29
        by = cy - 40 - p["raise_"] * 8
        inner_dy = -13 * p["sad"]
        outer_dy = 4 * p["sad"]
        x_in, x_out = ex - sgn * 17, ex + sgn * 17
        brow = [(x_out + (x_in - x_out) * (i / 8),
                 by + outer_dy + (inner_dy - outer_dy) * (i / 8)
                 - 4 * math.sin(math.pi * i / 8)) for i in range(9)]
        d.line(brow, fill=hair_dark + (255,), width=4, joint="curve")
        for bx, byy in (brow[0], brow[-1]):
            d.ellipse([bx - 4, byy - 4, bx + 4, byy + 4],
                      fill=hair_dark + (255,))
    # nose: soft bridge + tip
    d.line([(cx + 1, cy + 12), (cx - 2, cy + 26), (cx + 4, cy + 29)],
           fill=(196, 148, 112, 255), width=3, joint="curve")
    d.ellipse([cx - 5, cy + 24, cx + 7, cy + 30],
              fill=(232, 182, 146, 160))
    mx, my = cx, cy + 58
    mw = 17 + 6 * abs(p["smile"])
    if mouth_open > 0.10:
        mh = 5 + 18 * mouth_open
        d.ellipse([mx - mw * 0.62, my - mh / 2, mx + mw * 0.62,
                   my + mh / 2], fill=(122, 42, 32, 255),
                  outline=(140, 62, 48, 255), width=4)
        if mouth_open > 0.35:
            d.ellipse([mx - mw * 0.45, my + mh * 0.08,
                       mx + mw * 0.45, my + mh * 0.48],
                      fill=(205, 105, 105, 255))
            d.rectangle([mx - mw * 0.48, my - mh / 2 + 2,
                         mx + mw * 0.48, my - mh / 2 + 9],
                        fill=(255, 255, 255, 255))
    else:
        # lips: upper/lower curves around the expression line
        lip = (178, 82, 76, 255) if female else (140, 62, 48, 255)
        pts = []
        for i in range(21):
            u = i / 20
            x = mx - mw + 2 * mw * u
            y = my + p["smile"] * 11 * (1 - (2 * u - 1) ** 2) \
                - p["smile"] * 3
            pts.append((x, y))
        lower = [(x, y + 6 + 3 * math.sin(math.pi * i / 20))
                 for i, (x, y) in enumerate(pts)]
        d.polygon(pts + lower[::-1], fill=lip)
        d.line(pts, fill=(120, 48, 42, 255), width=4, joint="curve")
        d.line(lower[5:16], fill=(226, 140, 130, 200), width=3,
               joint="curve")
    if p["tear"] > 0.02:
        tx = cx - 35
        ty = cy + 16 + 34 * p["tear"]
        r = 4 + 6 * p["tear"]
        d.polygon([(tx, ty - r * 1.7), (tx - r * 0.75, ty + r * 0.5),
                   (tx + r * 0.75, ty + r * 0.5)],
                  fill=(110, 175, 225, 235))
        d.ellipse([tx - r * 0.75, ty - r * 0.3, tx + r * 0.75,
                   ty + r * 1.1], fill=(110, 175, 225, 235))
        d.ellipse([tx - r * 0.3, ty, tx, ty + r * 0.45],
                  fill=(225, 245, 255, 235))
    if bow:
        bx, by = cx + 34, cy - ry + 4
        d.polygon([(bx - 40, by - 10), (bx - 7, by - 23),
                   (bx - 7, by + 10)], fill=(232, 96, 138, 255),
                  outline=INK + (255,))
        d.polygon([(bx + 40, by - 10), (bx + 7, by - 23),
                   (bx + 7, by + 10)], fill=(232, 96, 138, 255),
                  outline=INK + (255,))
        d.ellipse([bx - 11, by - 15, bx + 11, by + 8],
                  fill=(202, 62, 112, 255), outline=INK + (255,),
                  width=2)
        d.ellipse([bx - 5, by - 9, bx + 2, by - 3],
                  fill=(255, 190, 210, 255))
    if abs(p["tilt"]) > 0.05:
        im = im.rotate(p["tilt"], resample=Image.BICUBIC, center=(cx, cy))
    return im


# ---------------------------------------------------------------- poses
# Each pose draws the BODY (no head) and returns the head anchor:
#   dict(head=(x, y), head_rot=deg, gaze=lookx default)
# Metrics are lifted from expr_render_v2's approved composition.

def _standing(d, ch, cx, floor_y, variant="plain", top=None):
    top = top or ch["top"]
    if ch["child"]:
        return _standing_child(d, ch, cx, floor_y, variant, top)
    shadow(d, cx, floor_y + 12, 120)
    neck(d, cx, floor_y - 544, floor_y - 494)
    if not ch["female"]:
        straight_leg(d, cx - 40, floor_y - 208, floor_y - 8, w=38,
                     fill=ch["pants"] or SKIN)
        straight_leg(d, cx + 40, floor_y - 208, floor_y - 8, w=38,
                     fill=ch["pants"] or SKIN)
        shoe(d, cx - 40, floor_y, ch["shoe"])
        shoe(d, cx + 40, floor_y, ch["shoe"])
    if ch["female"]:
        # dress hem below the knee line; bare straight shins + shoes
        for kx in (cx - 40, cx + 40):
            straight_leg(d, kx, floor_y - 176, floor_y - 8, w=34,
                         fill=SKIN)
            shoe(d, kx, floor_y, ch["shoe"])
        torso(d, cx, floor_y - 502, floor_y - 150, 120, 158, top,
              female=True)
    else:
        torso(d, cx, floor_y - 502, floor_y - 196, 122, 136, top)
    sh_y = floor_y - 482
    if variant == "phone":
        arm(d, (cx - 58, sh_y), (cx - 88, floor_y - 378),
            (cx - 96, floor_y - 278), top)
        seg(d, (cx + 64, sh_y), (cx + 138, floor_y - 398), 40, top)
        seg(d, (cx + 138, floor_y - 398), (cx + 88, floor_y - 554), 33, SKIN)
        d.rounded_rectangle([cx + 70, floor_y - 634, cx + 108, floor_y - 554],
                            radius=9, fill=(40, 46, 60), outline=INK, width=2)
        hand(d, (cx + 88, floor_y - 554), 16)
    elif variant == "mug":
        arm(d, (cx - 58, sh_y), (cx - 88, floor_y - 378),
            (cx - 96, floor_y - 278), top)
        arm(d, (cx + 64, sh_y), (cx + 104, floor_y - 372),
            (cx + 62, floor_y - 452), top)
        d.rounded_rectangle([cx + 44, floor_y - 492, cx + 84, floor_y - 446],
                            radius=8, fill=(205, 110, 72), outline=INK, width=2)
        hand(d, (cx + 62, floor_y - 452), 15)
    elif variant == "flowers":
        arm(d, (cx - 58, sh_y), (cx - 88, floor_y - 378),
            (cx - 96, floor_y - 278), top)
        arm(d, (cx + 64, sh_y), (cx + 104, floor_y - 372),
            (cx + 58, floor_y - 440), top)
        for dx, dy, col in ((-16, -64, (232, 120, 155)), (4, -78, (240, 90, 90)),
                            (24, -62, (255, 197, 61)), (-4, -52, (255, 150, 180))):
            d.line([(cx + 58, floor_y - 440), (cx + 58 + dx, floor_y - 440 + dy + 18)],
                   fill=(86, 140, 96), width=5)
            d.ellipse([cx + 58 + dx - 15, floor_y - 440 + dy - 15,
                       cx + 58 + dx + 15, floor_y - 440 + dy + 15],
                      fill=col, outline=INK, width=2)
        hand(d, (cx + 58, floor_y - 440), 15)
    elif variant == "bag":
        arm(d, (cx - 64, sh_y), (cx - 100, floor_y - 378),
            (cx - 104, floor_y - 292), top)
        arm(d, (cx + 58, sh_y), (cx + 88, floor_y - 378),
            (cx + 96, floor_y - 278), top)
        d.rounded_rectangle([cx - 168, floor_y - 330, cx - 84, floor_y - 210],
                            radius=14, fill=(150, 96, 64), outline=INK, width=3)
        d.arc([cx - 148, floor_y - 372, cx - 104, floor_y - 300],
              start=180, end=360, fill=INK, width=6)
        hand(d, (cx - 104, floor_y - 292), 15)
    elif variant == "apron":
        arm(d, (cx - 58, sh_y), (cx - 88, floor_y - 378),
            (cx - 96, floor_y - 278), top)
        arm(d, (cx + 58, sh_y), (cx + 88, floor_y - 378),
            (cx + 96, floor_y - 278), top)
        d.polygon([(cx - 52, floor_y - 470), (cx + 52, floor_y - 470),
                   (cx + 62, floor_y - 220), (cx - 62, floor_y - 220)],
                  fill=(245, 240, 225))
        d.line([(cx - 52, floor_y - 470), (cx + 52, floor_y - 470),
                (cx + 62, floor_y - 220), (cx - 62, floor_y - 220),
                (cx - 52, floor_y - 470)], fill=INK, width=3, joint="curve")
        d.rectangle([cx - 34, floor_y - 330, cx + 34, floor_y - 262],
                    fill=(232, 224, 200), outline=INK, width=2)
    elif variant == "counter":
        # arms forward onto a counter top (template draws the counter front)
        arm(d, (cx - 64, sh_y), (cx - 108, floor_y - 372),
            (cx - 72, floor_y - 300), top)
        arm(d, (cx + 64, sh_y), (cx + 108, floor_y - 372),
            (cx + 72, floor_y - 300), top)
    else:  # plain, arms down
        arm(d, (cx - 58, sh_y), (cx - 88, floor_y - 378),
            (cx - 96, floor_y - 278), top)
        arm(d, (cx + 58, sh_y), (cx + 88, floor_y - 378),
            (cx + 96, floor_y - 278), top)
    return dict(head=(cx, floor_y - 594), head_rot=0)


def _standing_child(d, ch, cx, floor_y, variant="plain", top=None):
    """Child standing: adult metrics scaled to ~0.72, dress + straight legs."""
    top = top or ch["top"]
    shadow(d, cx, floor_y + 10, 88)
    neck(d, cx, floor_y - 392, floor_y - 352, w=28)
    for kx in (cx - 30, cx + 30):
        straight_leg(d, kx, floor_y - 150, floor_y - 8, w=30, fill=SKIN)
        shoe(d, kx, floor_y, ch["shoe"], w=48)
    torso(d, cx, floor_y - 362, floor_y - 132, 96, 138, top, female=True, child=True)
    sh_y = floor_y - 342
    arm(d, (cx - 50, sh_y), (cx - 80, floor_y - 262),
        (cx - 86, floor_y - 186), top, upper_w=34, fore_w=28, hand_r=14)
    arm(d, (cx + 50, sh_y), (cx + 80, floor_y - 262),
        (cx + 86, floor_y - 186), top, upper_w=34, fore_w=28, hand_r=14)
    return dict(head=(cx, floor_y - 430), head_rot=0)


def _seated(d, ch, cx, seat_y, variant="table", top=None, floor_y=962):
    top = top or ch["top"]
    child = ch["child"]
    if child:
        head_y, torso_top, torso_bot = seat_y - 238, seat_y - 152, seat_y + 10
        knee_dy, shin_bot, shoe_y = 22, seat_y + 130, seat_y + 138
        leg_fill, leg_w, knee_r = SKIN, 28, 21
        top_w, bot_w, sh_dx, sh_y = 96, 138, 46, seat_y - 132
        uw, fw, hr = 34, 28, 14
        neck(d, cx, seat_y - 194, seat_y - 144, w=30)
    else:
        head_y, torso_top, torso_bot = seat_y - 368, seat_y - 278, seat_y + 10
        knee_dy, shin_bot, shoe_y = 17, seat_y + 156, seat_y + 164
        leg_fill, leg_w, knee_r = (SKIN if ch["female"] else ch["pants"] or SKIN), 32, 24
        top_w, bot_w, sh_dx, sh_y = 122, 164, 58, seat_y - 258
        uw, fw, hr = 40, 33, 16
        neck(d, cx, seat_y - 320, seat_y - 270)
    torso(d, cx, torso_top, torso_bot, top_w, bot_w, top, female=ch["female"], child=child)
    for kx in (cx - (36 if child else 46), cx + (36 if child else 46)):
        d.ellipse([kx - knee_r, seat_y + knee_dy - knee_r,
                   kx + knee_r, seat_y + knee_dy + knee_r],
                  fill=leg_fill, outline=INK, width=3)
        straight_leg(d, kx, seat_y + knee_dy + 20, shin_bot, w=leg_w,
                     fill=leg_fill)
        shoe(d, kx, shoe_y, ch["shoe"], w=48 if child else 58)
    if variant in ("table", "desk"):
        hy = seat_y - 92
        arm(d, (cx - sh_dx, sh_y), (cx - sh_dx - 44, seat_y - 140),
            (cx - sh_dx - 2, hy), top, upper_w=uw, fore_w=fw, hand_r=hr)
        arm(d, (cx + sh_dx, sh_y), (cx + sh_dx + 44, seat_y - 140),
            (cx + sh_dx + 2, hy), top, upper_w=uw, fore_w=fw, hand_r=hr)
    else:  # sofa / bed-edge: hands on lap
        hy = seat_y - 28
        arm(d, (cx - sh_dx, sh_y), (cx - sh_dx - 40, seat_y - 120),
            (cx - 34, hy), top, upper_w=uw, fore_w=fw, hand_r=hr)
        arm(d, (cx + sh_dx, sh_y), (cx + sh_dx + 40, seat_y - 120),
            (cx + 34, hy), top, upper_w=uw, fore_w=fw, hand_r=hr)
    return dict(head=(cx, head_y), head_rot=0)


def draw_body(d, name, pose, cx, base_y, top_override=None,
              characters=None):
    """Draw a character body for `pose` at column cx.

    base_y meaning by pose family: floor_y (standing), seat_y (seated),
    pillow_y (lying-bed). Returns head anchor dict. `characters` is the
    selected template pack's cast (built-in cast by default).
    """
    ch = character(name, characters)
    top = top_override or ch["top"]
    if pose.startswith("standing"):
        variant = pose.split("-", 1)[1] if "-" in pose else "plain"
        if variant == "door":
            variant = "plain"
        return _standing(d, ch, cx, base_y, variant, top)
    if pose.startswith("seated"):
        variant = pose.split("-", 1)[1] if "-" in pose else "table"
        if variant == "bed":
            variant = "sofa"
        return _seated(d, ch, cx, base_y, variant, top)
    if pose == "lying-bed":
        # body is under the blanket (template front layer); just a shoulder
        # hint at the pillow. Head anchor sits on the pillow, upright.
        d.ellipse([cx - 60, base_y + 34, cx + 60, base_y + 104],
                  fill=top, outline=INK, width=3)
        return dict(head=(cx, base_y), head_rot=0)
    raise ValueError(f"unknown pose: {pose}")


def draw_body_layer(name, pose, top_override=None, characters=None):
    """Body drawn on a transparent layer (native metrics, origin known).

    Returns (layer, anchor, base_y) where base_y is the pose reference
    line inside the layer (floor/seat/pillow). Callers scale + paste
    the layer to compose a shot — e.g. the 9:16 vertical layout —
    while the body itself stays exactly the approved test rig.
    """
    layer = Image.new("RGBA", (900, 1150), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    base_y = 800
    anchor = draw_body(d, name, pose, 450, base_y,
                       top_override=top_override, characters=characters)
    return layer, anchor, base_y


POSES = ["standing", "standing-phone", "standing-mug", "standing-flowers",
         "standing-bag", "standing-apron", "standing-counter",
         "seated-table", "seated-sofa", "seated-desk", "seated-bed-edge",
         "lying-bed", "standing-door"]
