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
from PIL import Image, ImageDraw

from . import rig
from .fonts import load_font
from .rig import (W, H, WALL, FLOOR, BASEBOARD, INK, WOOD, WOOD_D, RUG,
                  SKIN, PANTS_D, WHITE_SHIRT, chair, hand, shadow)

NIGHT_WALL = (52, 62, 96); NIGHT_FLOOR = (74, 62, 66)
EVENING_WALL = (244, 224, 196)


def _room(d, tod, wall=WALL, floor=FLOOR, floor_y=770):
    if tod == "night":
        wall, floor = NIGHT_WALL, NIGHT_FLOOR
    elif tod == "evening":
        wall = EVENING_WALL
    d.rectangle([0, 0, W, H], fill=wall)
    d.rectangle([0, floor_y, W, H], fill=floor)
    d.rectangle([0, floor_y - 8, W, floor_y + 8], fill=BASEBOARD)


def _window(d, x, y, w, h, tod):
    sky = (30, 42, 78) if tod == "night" else \
          (250, 214, 160) if tod in ("evening", "morning") else (191, 224, 238)
    d.rectangle([x, y, x + w, y + h], fill=sky, outline=WOOD_D, width=7)
    d.line([x + w / 2, y, x + w / 2, y + h], fill=WOOD_D, width=5)
    d.line([x, y + h / 2, x + w, y + h / 2], fill=WOOD_D, width=5)
    if tod == "night":
        d.ellipse([x + 34, y + 30, x + 96, y + 92], fill=(245, 240, 214))
        for sx, sy in ((150, 46), (210, 90), (120, 130), (240, 40)):
            if sx < w - 16 and sy < h - 16:
                d.ellipse([x + sx, y + sy, x + sx + 7, y + sy + 7],
                          fill=(245, 240, 214))
    else:
        d.ellipse([x + 36, y + 32, x + 118, y + 114], fill=(255, 205, 70))
        d.rounded_rectangle([x + w - 150, y + 52, x + w - 40, y + 84],
                            radius=16, fill=(255, 255, 255))


def _picture(d, x, y, w=220, h=280):
    d.rectangle([x, y, x + w, y + h], fill=(191, 224, 238),
                outline=WOOD_D, width=7)
    d.ellipse([x + 40, y + 50, x + w - 40, y + 150], fill=(86, 140, 96))
    d.rectangle([x + w / 2 - 15, y + 145, x + w / 2 + 15, y + 220], fill=WOOD)


def _pendant(d, cx, tod):
    d.line([cx, 0, cx, 92], fill=INK, width=6)
    d.pieslice([cx - 72, 62, cx + 72, 206], start=180, end=360,
               fill=(205, 110, 72), outline=INK, width=3)
    glow = (255, 232, 160) if tod in ("evening", "night") else (240, 236, 220)
    d.ellipse([cx - 25, 150, cx + 25, 200], fill=glow)


def _rug(d, x0=430, x1=1550):
    d.ellipse([x0, 918, x1, 1042], fill=RUG, outline=(70, 118, 106), width=3)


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
        _room(d, tod)
        _picture(d, 235, 145)
        _pendant(d, 820, tod)
        _rug(d)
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
        d.rectangle([862, 632, 878, 686], fill=(245, 240, 225),
                    outline=INK, width=2)
        d.ellipse([861, 612, 879, 638], fill=(255, 190, 70))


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
        _room(d, tod)
        _window(d, 150, 130, 330, 330, tod)
        # fridge
        d.rounded_rectangle([640, 300, 850, 800], radius=18,
                            fill=(214, 224, 232), outline=INK, width=3)
        d.line([640, 500, 850, 500], fill=INK, width=3)
        d.rectangle([812, 420, 826, 480], fill=(120, 132, 144))
        d.rectangle([812, 540, 826, 620], fill=(120, 132, 144))
        # wall cabinets
        for cx0 in (1180, 1440, 1700):
            d.rectangle([cx0, 120, cx0 + 220, 320], fill=(146, 170, 160),
                        outline=INK, width=3)
            d.rectangle([cx0 + 96, 290, cx0 + 124, 304], fill=INK)
        _rug(d, 300, 1300)

    def front(self, d, placed, tod):
        # counter block (top at 646 = counter-hand height)
        d.rectangle([1160, 646, W, 962], fill=(122, 102, 88),
                    outline=INK, width=3)
        d.rectangle([1160, 646, W, 678], fill=(150, 128, 108))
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
        _room(d, tod)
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
        _window(d, 1560, 130, 280, 300, tod)
        _rug(d, 520, 1560)
        # floor lamp
        d.line([1700, 560, 1700, 946], fill=INK, width=7)
        d.pieslice([1628, 440, 1772, 584], start=180, end=360,
                   fill=(250, 226, 160), outline=INK, width=3)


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
        _room(d, tod)
        _window(d, 130, 120, 300, 320, tod)
        # headboard + mattress + pillows
        d.rounded_rectangle([380, 290, 1440, 620], radius=26,
                            fill=WOOD, outline=INK, width=3)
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
        _room(d, tod, wall=(248, 232, 222))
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
        d.rectangle([0, 0, W, H], fill=sky)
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
        _room(d, tod, wall=(240, 228, 208))
        _window(d, 130, 130, 340, 340, tod)
        # menu board
        d.rounded_rectangle([1240, 110, 1820, 380], radius=14,
                            fill=(52, 58, 64), outline=INK, width=3)
        d.text((1530, 160), "COFFEE", fill=(255, 226, 160), anchor="mm",
               font=load_font(54))
        for i, lw in enumerate((420, 340, 460, 300)):
            d.rectangle([1300, 215 + i * 42, 1300 + lw, 233 + i * 42],
                        fill=(220, 226, 232))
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
        _room(d, tod)
        _picture(d, 240, 170, 200, 260)
        # door frame + dark room beyond
        d.rectangle([1000, 150, 1380, 962], fill=(70, 62, 78),
                     outline=WOOD_D, width=8)
        d.rectangle([1040, 190, 1340, 962], fill=(88, 78, 96))
        # runner rug
        d.polygon([(560, 962), (1500, 962), (1620, 1060), (440, 1060)],
                  fill=(168, 84, 84), outline=INK, width=3)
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


def make_base(template_name, tod, placed, templates=None,
              characters=None, canvas=(W, H)):
    """Static shot background: back layer + bodies + front layer (no heads).

    Returns (image, head_anchors) where head_anchors maps name ->
    dict(head=(x,y), head_rot, gaze). `templates`/`characters` come
    from the selected template pack (built-in sets by default).
    """
    if canvas[1] > canvas[0]:        # 9:16 vertical composition
        return make_base_vertical(template_name, tod, placed,
                                  templates=templates,
                                  characters=characters)
    tpl = (TEMPLATES if templates is None else templates)[template_name]
    im = Image.new("RGB", (W, H), WALL)
    d = ImageDraw.Draw(im)
    tpl.back(d, tod)
    anchors = {}
    for p in placed:
        outfit = tpl.outfit.get(p["name"])
        anchor = rig.draw_body(d, p["name"], p["pose"], p["cx"], p["base_y"],
                               top_override=outfit,
                               characters=characters)
        anchor["gaze"] = p["gaze"]
        anchors[p["name"]] = anchor
    tpl.front(d, placed, tod)
    return im, anchors


# ------------------------------------------------------- 9:16 vertical
# True vertical composition for Shorts/Reels (1080x1920): portrait sets
# drawn for the tall frame, characters re-staged in columns/rows at
# portrait scale, furniture placed for vertical. NOT a crop or shrink
# of the 16:9 frame. Bodies/heads are the same approved test rig,
# drawn as layers and scaled uniformly (never stretched).
VW, VH = 1080, 1920


def _v_room(d, tod, wall=WALL, floor=FLOOR, floor_y=1420):
    if tod == "night":
        wall, floor = NIGHT_WALL, NIGHT_FLOOR
    elif tod == "evening":
        wall = EVENING_WALL
    d.rectangle([0, 0, VW, VH], fill=wall)
    band = tuple(max(0, c - 14) for c in wall)
    d.rectangle([0, 760, VW, floor_y], fill=band)
    d.rectangle([0, 752, VW, 768], fill=BASEBOARD)
    d.rectangle([0, floor_y, VW, VH], fill=floor)
    d.rectangle([0, floor_y - 8, VW, floor_y + 8], fill=BASEBOARD)
    d.ellipse([90, 1560, 990, 1760], fill=RUG, outline=(70, 118, 106),
              width=3)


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
    wall = (248, 232, 222) if template_name == "child_bedroom" else WALL
    if template_name == "office":
        wall = (64, 78, 110) if tod == "night" else (226, 232, 238)
    if template_name == "coffee_shop":
        wall = (240, 228, 208)
    _v_room(d, tod, wall=wall)
    if template_name == "kitchen":
        _window(d, 70, 110, 330, 330, tod)
        for cx0 in (470, 710):
            d.rectangle([cx0, 110, cx0 + 220, 310], fill=(146, 170, 160),
                        outline=INK, width=3)
            d.rectangle([cx0 + 96, 280, cx0 + 124, 294], fill=INK)
        d.rounded_rectangle([760, 420, 970, 920], radius=18,
                            fill=(214, 224, 232), outline=INK, width=3)
        d.line([760, 620, 970, 620], fill=INK, width=3)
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
               font=load_font(54))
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


def make_base_vertical(template_name, tod, placed, templates=None,
                       characters=None):
    """9:16 shot background: portrait set + re-staged bodies (no heads).

    Characters keep their poses and slot order; columns/scale adapt to
    cast size so nobody is cut off. Returns (image, head_anchors) with
    an extra per-character `scale` for head sizing."""
    tpl = (TEMPLATES if templates is None else templates)[template_name]
    im = Image.new("RGB", (VW, VH), WALL)
    d = ImageDraw.Draw(im)
    _v_backdrop(d, template_name, tod)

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
        im.paste(scaled, (ox, oy), scaled)
        hx = ox + anchor["head"][0] * sc
        hy = oy + anchor["head"][1] * sc
        anchors[p["name"]] = dict(head=(hx, hy), head_rot=0,
                                  gaze=p["gaze"], scale=sc)

    # furniture in front: table/desk slab, counter, blanket, door panel
    d = ImageDraw.Draw(im)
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
                        fill=(150, 128, 108))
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
    return im, anchors
