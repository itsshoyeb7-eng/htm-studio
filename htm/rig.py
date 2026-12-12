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
SHIRT_D = (40, 73, 85); PANTS_D = (38, 48, 64); DRESS_S = (56, 107, 94)
DRESS_MIA = (232, 120, 155); INK = (58, 44, 28); SHADOW = (170, 135, 95)
WOOD = (122, 79, 45); WOOD_D = (96, 60, 34); RUG = (92, 146, 132)
WHITE_SHIRT = (240, 242, 245); SUIT = (84, 92, 110); DRESS_EMMA = (128, 92, 160)

CHARACTERS = {
    "daniel": dict(female=False, hair=HAIR_D, top=SHIRT_D, pants=PANTS_D,
                   rx=84, ry=90, head_scale=300, child=False, bow=False,
                   shoe=(20, 20, 20)),
    "sarah":  dict(female=True, hair=HAIR_S, top=DRESS_S, pants=PANTS_D,
                   rx=84, ry=90, head_scale=300, child=False, bow=False,
                   shoe=(96, 60, 34)),
    "mia":    dict(female=True, hair=HAIR_MIA, top=DRESS_MIA, pants=None,
                   rx=80, ry=88, head_scale=252, child=True, bow=True,
                   shoe=(200, 60, 110)),
    "boss":   dict(female=False, hair=(90, 90, 90), top=SUIT, pants=(52, 56, 66),
                   rx=84, ry=90, head_scale=300, child=False, bow=False,
                   shoe=(20, 20, 20)),
    "emma":   dict(female=True, hair=(44, 32, 24), top=DRESS_EMMA, pants=PANTS_D,
                   rx=84, ry=90, head_scale=300, child=False, bow=False,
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
                rx=84, ry=90, head_scale=300, child=False, bow=False,
                shoe=(20, 20, 20))


# ---------------------------------------------------------------- primitives
def seg(d, p1, p2, w, fill):
    """Outlined capsule segment (test-rig arm/leg piece)."""
    for ww, col in ((w + 6, INK), (w, fill)):
        d.line([p1, p2], fill=col, width=ww)
        r = ww / 2
        for p in (p1, p2):
            d.ellipse([p[0] - r, p[1] - r, p[0] + r, p[1] + r], fill=col)


def hand(d, c, r=16):
    d.ellipse([c[0] - r, c[1] - r, c[0] + r, c[1] + r],
              fill=SKIN, outline=INK, width=3)


def arm(d, shoulder, elbow, hand_c, sleeve, upper_w=40, fore_w=33, hand_r=16):
    seg(d, shoulder, elbow, upper_w, sleeve)
    seg(d, elbow, hand_c, fore_w, SKIN)
    hand(d, hand_c, hand_r)


def torso(d, cx, top_y, bot_y, top_w, bot_w, fill):
    pts = [(cx - top_w / 2, top_y), (cx + top_w / 2, top_y),
           (cx + bot_w / 2, bot_y - 14), (cx + bot_w / 2 - 14, bot_y),
           (cx - bot_w / 2 + 14, bot_y), (cx - bot_w / 2, bot_y - 14)]
    d.polygon(pts, fill=fill)
    d.line(pts + [pts[0]], fill=INK, width=3, joint="curve")
    dark = tuple(max(0, c - 22) for c in fill)
    cw = top_w * 0.46
    d.rectangle([cx - cw / 2, top_y + 3, cx + cw / 2, top_y + 52],
                fill=dark, outline=INK, width=2)


def neck(d, cx, top_y, bot_y, w=34):
    d.rectangle([cx - w / 2, top_y, cx + w / 2, bot_y], fill=SKIN)


def straight_leg(d, cx, top_y, ankle_y, w=38, fill=PANTS_D):
    d.rectangle([cx - w / 2, top_y, cx + w / 2, ankle_y],
                fill=fill, outline=INK, width=3)


def shoe(d, cx, cy, fill, w=58):
    d.ellipse([cx - w / 2, cy - 10, cx + w / 2, cy + 10],
              fill=fill, outline=INK, width=2)


def shadow(d, cx, cy, rx):
    d.ellipse([cx - rx, cy - 12, cx + rx, cy + 12], fill=SHADOW)


def chair(d, cx, back_top, seat_y, half_w=96, floor_y=962):
    d.rounded_rectangle([cx - half_w, back_top, cx + half_w, seat_y + 6],
                        radius=16, fill=WOOD, outline=INK, width=3)
    d.rounded_rectangle([cx - half_w + 22, back_top + 26,
                         cx + half_w - 22, seat_y - 30],
                        radius=12, fill=(146, 98, 58), outline=INK, width=2)
    d.rectangle([cx - half_w - 8, seat_y, cx + half_w + 8, seat_y + 20],
                fill=WOOD_D, outline=INK, width=3)
    for lx in (cx - half_w + 6, cx + half_w - 30):
        d.rectangle([lx, seat_y + 20, lx + 24, floor_y],
                    fill=WOOD_D, outline=INK, width=2)


# ---------------------------------------------------------------- head layer
def draw_head_layer(rx, ry, hair, female, p, mouth_open, blink, bow=False):
    """Expressive head on a 340x340 transparent layer (expr_render_v2)."""
    S_ = 340
    im = Image.new("RGBA", (S_, S_), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    cx = cy = S_ // 2
    if female:
        d.rounded_rectangle([cx - rx - 5, cy - ry - 9, cx + rx + 5, cy + ry - 4],
                            radius=rx, fill=hair + (255,))
        d.rounded_rectangle([cx - rx - 3, cy - 8, cx - rx + 15, cy + ry + 20],
                            radius=9, fill=hair + (255,))
        d.rounded_rectangle([cx + rx - 15, cy - 8, cx + rx + 3, cy + ry + 20],
                            radius=9, fill=hair + (255,))
    d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry],
              fill=SKIN + (255,), outline=INK + (255,), width=4)
    pts = []
    import math
    for i in range(21):
        a = math.radians(203 + i * (134 / 20))
        pts.append((cx + rx * math.cos(a), cy + ry * math.sin(a)))
    for i in range(20, -1, -1):
        u = i / 20
        pts.append((cx - (rx - 7) + 2 * (rx - 7) * u,
                    cy - ry * 0.72 + 12 * math.sin(math.pi * u)))
    d.polygon(pts, fill=hair + (255,))
    bw = 15 + 10 * max(0.0, p["smile"])
    for sgn in (-1, 1):
        bx = cx + sgn * (rx - 30)
        d.ellipse([bx - bw, cy + 24, bx + bw, cy + 24 + bw * 0.75],
                  fill=BLUSH + (255,))
    lid = max(p["lid"], blink)
    for sgn in (-1, 1):
        ex = cx + sgn * 35
        ey = cy - 10
        ew, eh = 18, 23 * p["wide"]
        if p["happy"] > 0.5:
            d.arc([ex - ew, ey - 6, ex + ew, ey + 20], start=200, end=340,
                  fill=INK + (255,), width=6)
            continue
        d.ellipse([ex - ew, ey - eh, ex + ew, ey + eh],
                  fill=(255, 255, 255, 255), outline=INK + (255,), width=3)
        px = ex + p["lookx"] * 8
        py = ey + p["looky"] * 8
        d.ellipse([px - 8.5, py - 10.5, px + 8.5, py + 10.5], fill=INK + (255,))
        d.ellipse([px - 3, py - 6, px + 2, py - 1], fill=(255, 255, 255, 255))
        if lid > 0.03:
            ytop = ey - eh - 2
            yedge = ey - eh + 2 * eh * min(lid, 1.0)
            poly = [(ex - ew - 2, ytop), (ex + ew + 2, ytop)]
            for i in range(10, -1, -1):
                u = i / 10
                poly.append((ex - ew + 2 * ew * u,
                             yedge - 7 * math.sin(math.pi * u) * (1 - lid * 0.5)))
            d.polygon(poly, fill=SKIN + (255,))
            edge = [(ex - ew + 2 * ew * (i / 10),
                     yedge - 7 * math.sin(math.pi * (i / 10)) * (1 - lid * 0.5))
                    for i in range(11)]
            d.line(edge, fill=INK + (255,), width=5, joint="curve")
    for sgn in (-1, 1):
        ex = cx + sgn * 35
        by = cy - 45 - p["raise_"] * 11
        inner_dy = -18 * p["sad"]
        outer_dy = 5 * p["sad"]
        x_in, x_out = ex - sgn * 21, ex + sgn * 21
        d.line([(x_out, by + outer_dy), (x_in, by + inner_dy)],
               fill=INK + (255,), width=9)
        for (bx, byy) in ((x_out, by + outer_dy), (x_in, by + inner_dy)):
            d.ellipse([bx - 4, byy - 4, bx + 4, byy + 4], fill=INK + (255,))
    d.line([(cx + 2, cy + 8), (cx - 3, cy + 24), (cx + 5, cy + 27)],
           fill=(190, 140, 105, 255), width=4, joint="curve")
    mx, my = cx, cy + 52
    mw = 27 + 9 * abs(p["smile"])
    if mouth_open > 0.10:
        mh = 6 + 25 * mouth_open
        d.ellipse([mx - mw * 0.62, my - mh / 2, mx + mw * 0.62, my + mh / 2],
                  fill=(122, 42, 32, 255), outline=INK + (255,), width=3)
        if mouth_open > 0.35:
            d.ellipse([mx - mw * 0.45, my + mh * 0.08,
                       mx + mw * 0.45, my + mh * 0.48],
                      fill=(196, 96, 96, 255))
            d.rectangle([mx - mw * 0.48, my - mh / 2 + 2,
                         mx + mw * 0.48, my - mh / 2 + 9],
                        fill=(255, 255, 255, 255))
    else:
        pts = []
        for i in range(21):
            u = i / 20
            x = mx - mw + 2 * mw * u
            y = my + p["smile"] * 17 * (1 - (2 * u - 1) ** 2) - p["smile"] * 5
            pts.append((x, y))
        d.line(pts, fill=(140, 62, 48, 255), width=7, joint="curve")
        for (x, y) in (pts[0], pts[-1]):
            d.ellipse([x - 3.5, y - 3.5, x + 3.5, y + 3.5],
                      fill=(140, 62, 48, 255))
    if p["tear"] > 0.02:
        tx = cx - 35
        ty = cy + 16 + 34 * p["tear"]
        r = 4 + 6 * p["tear"]
        d.polygon([(tx, ty - r * 1.7), (tx - r * 0.75, ty + r * 0.5),
                   (tx + r * 0.75, ty + r * 0.5)], fill=(110, 175, 225, 235))
        d.ellipse([tx - r * 0.75, ty - r * 0.3, tx + r * 0.75, ty + r * 1.1],
                  fill=(110, 175, 225, 235))
    if bow:
        bx, by = cx, cy - ry - 2
        d.polygon([(bx - 38, by - 8), (bx - 7, by - 21), (bx - 7, by + 9)],
                  fill=(230, 90, 130, 255), outline=INK + (255,))
        d.polygon([(bx + 38, by - 8), (bx + 7, by - 21), (bx + 7, by + 9)],
                  fill=(230, 90, 130, 255), outline=INK + (255,))
        d.ellipse([bx - 10, by - 14, bx + 10, by + 7],
                  fill=(200, 60, 110, 255), outline=INK + (255,), width=2)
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
    straight_leg(d, cx - 40, floor_y - 208, floor_y - 8, w=38,
                 fill=ch["pants"] or SKIN)
    straight_leg(d, cx + 40, floor_y - 208, floor_y - 8, w=38,
                 fill=ch["pants"] or SKIN)
    shoe(d, cx - 40, floor_y, ch["shoe"])
    shoe(d, cx + 40, floor_y, ch["shoe"])
    torso(d, cx, floor_y - 502, floor_y - 196, 134, 146, top)
    sh_y = floor_y - 482
    if variant == "phone":
        arm(d, (cx - 64, sh_y), (cx - 100, floor_y - 378),
            (cx - 108, floor_y - 278), top)
        seg(d, (cx + 64, sh_y), (cx + 138, floor_y - 398), 40, top)
        seg(d, (cx + 138, floor_y - 398), (cx + 88, floor_y - 554), 33, SKIN)
        d.rounded_rectangle([cx + 70, floor_y - 634, cx + 108, floor_y - 554],
                            radius=9, fill=(40, 46, 60), outline=INK, width=2)
        hand(d, (cx + 88, floor_y - 554), 16)
    elif variant == "mug":
        arm(d, (cx - 64, sh_y), (cx - 100, floor_y - 378),
            (cx - 108, floor_y - 278), top)
        arm(d, (cx + 64, sh_y), (cx + 104, floor_y - 372),
            (cx + 62, floor_y - 452), top)
        d.rounded_rectangle([cx + 44, floor_y - 492, cx + 84, floor_y - 446],
                            radius=8, fill=(205, 110, 72), outline=INK, width=2)
        hand(d, (cx + 62, floor_y - 452), 15)
    elif variant == "flowers":
        arm(d, (cx - 64, sh_y), (cx - 100, floor_y - 378),
            (cx - 108, floor_y - 278), top)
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
        arm(d, (cx + 64, sh_y), (cx + 100, floor_y - 378),
            (cx + 108, floor_y - 278), top)
        d.rounded_rectangle([cx - 168, floor_y - 330, cx - 84, floor_y - 210],
                            radius=14, fill=(150, 96, 64), outline=INK, width=3)
        d.arc([cx - 148, floor_y - 372, cx - 104, floor_y - 300],
              start=180, end=360, fill=INK, width=6)
        hand(d, (cx - 104, floor_y - 292), 15)
    elif variant == "apron":
        arm(d, (cx - 64, sh_y), (cx - 100, floor_y - 378),
            (cx - 108, floor_y - 278), top)
        arm(d, (cx + 64, sh_y), (cx + 100, floor_y - 378),
            (cx + 108, floor_y - 278), top)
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
        arm(d, (cx - 64, sh_y), (cx - 100, floor_y - 378),
            (cx - 108, floor_y - 278), top)
        arm(d, (cx + 64, sh_y), (cx + 100, floor_y - 378),
            (cx + 108, floor_y - 278), top)
    return dict(head=(cx, floor_y - 610), head_rot=0)


def _standing_child(d, ch, cx, floor_y, variant="plain", top=None):
    """Child standing: adult metrics scaled to ~0.72, dress + straight legs."""
    top = top or ch["top"]
    shadow(d, cx, floor_y + 10, 88)
    neck(d, cx, floor_y - 392, floor_y - 352, w=28)
    for kx in (cx - 30, cx + 30):
        straight_leg(d, kx, floor_y - 150, floor_y - 8, w=30, fill=SKIN)
        shoe(d, kx, floor_y, ch["shoe"], w=48)
    torso(d, cx, floor_y - 362, floor_y - 140, 104, 142, top)
    sh_y = floor_y - 342
    arm(d, (cx - 50, sh_y), (cx - 80, floor_y - 262),
        (cx - 86, floor_y - 186), top, upper_w=34, fore_w=28, hand_r=14)
    arm(d, (cx + 50, sh_y), (cx + 80, floor_y - 262),
        (cx + 86, floor_y - 186), top, upper_w=34, fore_w=28, hand_r=14)
    return dict(head=(cx, floor_y - 440), head_rot=0)


def _seated(d, ch, cx, seat_y, variant="table", top=None, floor_y=962):
    top = top or ch["top"]
    child = ch["child"]
    if child:
        head_y, torso_top, torso_bot = seat_y - 247, seat_y - 152, seat_y + 10
        knee_dy, shin_bot, shoe_y = 22, seat_y + 130, seat_y + 138
        leg_fill, leg_w, knee_r = SKIN, 30, 26
        top_w, bot_w, sh_dx, sh_y = 106, 152, 50, seat_y - 132
        uw, fw, hr = 34, 28, 14
        neck(d, cx, seat_y - 194, seat_y - 144, w=30)
    else:
        head_y, torso_top, torso_bot = seat_y - 384, seat_y - 278, seat_y + 10
        knee_dy, shin_bot, shoe_y = 17, seat_y + 156, seat_y + 164
        leg_fill, leg_w, knee_r = ch["pants"] or SKIN, 38, 33
        top_w, bot_w, sh_dx, sh_y = 134, 178, 64, seat_y - 258
        uw, fw, hr = 40, 33, 16
        neck(d, cx, seat_y - 320, seat_y - 270)
    torso(d, cx, torso_top, torso_bot, top_w, bot_w, top)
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
