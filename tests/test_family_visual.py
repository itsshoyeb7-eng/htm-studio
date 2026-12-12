"""Family Drama visual-upgrade tests.

Run: python3 tests/test_family_visual.py
Covers B1 caption chunks, card derivation/placement, narration-beat
slide tracks, cast augmentation and transition config — without
voice generation (fake timings are injected into build_timeline by
monkeypatching the wav loader + whisper word timings).
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import numpy as np

from htm import packs, render, script_parse, scenes, textanim, timings

SCRIPT = open(os.path.join(os.path.dirname(os.path.dirname(
    os.path.dirname(os.path.abspath(__file__)))),
    "test-script-1min.md")).read()


def words_for(text, start=0.0, per=0.32):
    out, t = [], start
    for w in text.split():
        out.append(dict(text=w, start=t, end=t + per))
        t += per
    return out


# --- B1 caption chunks: whole chunk, punctuation split, caps
ws = words_for("I forgot our anniversary. Again. Sarah said nothing "
               "all morning long today.")
chunks = textanim.caption_chunks(ws, max_words=7)
texts = [" ".join(w["text"] for w in c) for c in chunks]
assert texts[0] == "I forgot our anniversary.", texts
assert all(len(c) <= 9 for c in chunks), texts
# Reference subtitle (HalfTheMan Ep6): small italic white, soft
# shadow, no bg / no rule.
assert textanim.DEFAULT_SETTINGS["text_color"] == (255, 255, 255)
assert textanim.DEFAULT_SETTINGS["font_size"] == 36
assert textanim.DEFAULT_SETTINGS["font"] == "italic"
assert textanim.DEFAULT_SETTINGS["spoken_color"] == textanim.B1_RED
# Shoyeb caption design: bold Fredoka animation font, no bg, no rule
assert textanim.DEFAULT_SETTINGS["font"] == "italic"
from htm import fonts as _fonts
assert _fonts.load_font(48, "fredoka").getname()[0] == "Fredoka"
_anim = textanim.TextAnimator(dict(textanim.DEFAULT_SETTINGS))
_anim.add_line(words_for("I forgot our anniversary again today."),
               3.0, None)
_chunk, _layout, _end = _anim.phrases[0]
_layer, _off = _anim._render_layer(_chunk, _layout, 1.0, 1.0, 1.0)
# corners fully transparent: no background wash/pill block
for _xy in ((2, 2), (_layer.width - 3, 2), (2, _layer.height - 3),
            (_layer.width - 3, _layer.height - 3)):
    assert _layer.getpixel(_xy)[3] == 0, _xy
# caption layer really is white fill + near-black outline pixels
_px = list(_layer.getdata())
assert any(r > 245 and g > 245 and b > 245 and a > 200
           for r, g, b, a in _px), "white caption fill missing"
assert any(r < 40 and g < 40 and b < 40 and a > 200
           for r, g, b, a in _px), "black caption outline missing"
assert _layout["size"] == 36, _layout["size"]

# --- backgrounds: rich multi-tone, never one flat colour
# (Shoyeb v3: "bg te ekta color dekha jay")
for _tpl, _tod in (("kitchen", "morning"), ("living", "evening"),
                   ("bedroom", "night")):
    _placed = scenes.resolve_cast(_tpl, None)
    _bg = scenes.make_layers(_tpl, _tod, _placed)["background"]
    _cols = _bg.resize((480, 270)).getcolors(480 * 270)
    assert len(_cols) > 900, (_tpl, len(_cols))
    # no single colour dominates the frame
    _top = max(c for c, _ in _cols) / (480 * 270)
    assert _top < 0.16, (_tpl, _top)

# --- indoor glow is lamp-lit, never sunlight (Shoyeb 2026-12-12:
# "Ghorer vitor abr rod kisher? Rod to bahirer scene er silo")
_src = open(os.path.join(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__))), "htm", "scenes.py")).read()
assert "Sun shaft slanting" not in _src
assert "sunset/window glow halo" not in _src
# outdoor street keeps its sun
assert 'd.ellipse([1600, 70, 1730, 200], fill=(255, 205, 70))' in _src
# indoor window sky has no sun disc fill
_win = _src[_src.index("def _window"):_src.index("def _picture")]
assert "(255, 214, 92)" not in _win

# --- timeline with fake voice/timings
pack = packs.get_pack("animated-family-drama")
parsed = script_parse.parse_script(SCRIPT, pack=pack)
lines = parsed["lines"]
assert len(lines) == 10, len(lines)

render._load_wav_24k = lambda path: np.zeros(24000 * 4, dtype=np.float32)
timings.transcribe_words = lambda path, language="en": []
timings.align_words = lambda text, ww, dur: words_for(
    text, per=max(0.18, dur / max(1, len(text.split()))))

paths = {ln.id: "fake.wav" for ln in lines}
# DEFAULT = original test-1min style (Shoyeb 2026-12-12 reset):
# stills + push-in, hard cuts, bubbles + expressions only.
cfg_def = {"render": {"ratio": "16:9", "gap": 0.2, "tail": 0.5}}
tl_def, _ = render.build_timeline(lines, paths, cfg_def, pack=pack,
                                  text_settings=dict(pack.text_style))
assert tl_def["transition"] == "cut", tl_def["transition"]
assert not tl_def["cards"] and not tl_def["slide_tracks"] \
    and not tl_def["overlays"], \
    (tl_def["cards"], tl_def["slide_tracks"])
# reference grammar: small italic subtitles ON, bubbles OFF
assert pack.text_style["enabled"] is True
assert tl_def["phrases"], "reference subtitles missing"
assert not tl_def["bubbles"], "bubbles must be off by default"
# Opt-in extras still work when explicitly enabled.
cfg = {"render": {"ratio": "16:9", "gap": 0.2, "tail": 0.5,
                  "transition": "slide", "cards": True,
                  "slide": True, "overlays": True}}
tl, _ = render.build_timeline(
    lines, paths, cfg, pack=pack,
    text_settings=dict(pack.text_style, enabled=True))
assert tl["transition"] == "slide"
assert tl["cards"], "key-beat cards missing"
card_words = [c["card"] for c in tl["cards"]]
assert "Anniversary" in card_words, card_words
assert "Divorce papers" in card_words, card_words
# cards enter at/after their line start and exit before the next card
for a, b in zip(tl["cards"], tl["cards"][1:]):
    assert a["end"] <= b["start"] + 0.01, (a, b)
# Narration-matched staging: 5 shots, picture follows the narration
# (silence -> cooking/apron+Mia laughing -> playing -> Sarah smile
# -> bedroom papers).  Mia enters only when the narration does.
assert len(tl["shots"]) == 5, [s["template"] for s in tl["shots"]]
shot_names = [{p["name"] for p in s["placed"]} for s in tl["shots"]]
assert "mia" not in shot_names[0], shot_names
assert "mia" in shot_names[1] and "mia" in shot_names[2], shot_names
poses = [{p["name"]: p["pose"] for p in s["placed"]}
         for s in tl["shots"]]
assert poses[1]["daniel"] == "standing-apron", poses   # cooking beat
assert poses[4]["daniel"] == "standing", poses         # at the drawer
assert poses[4]["sarah"] == "lying-bed", poses
# slide tracks: entrance offset settles, then beat steps move
tracks = tl["slide_tracks"]
assert tracks, "slide tracks missing"
first = next(iter(tracks.values()))
someone = next(iter(first.values()))
assert abs(someone[0][1]) > 30, someone          # slides in
assert abs(someone[1][1]) < 40, someone          # settles near place
# slower pacing (Shoyeb: animations were a bit fast)
assert someone[1][0] - someone[0][0] >= 0.8, someone
assert render.PACE_CARD_IN > 0.42 and render.PACE_BUBBLE_POP > 0.30
assert render.PACE_TRANSITION > 0.48 and render.PACE_PUSH_IN < 0.045
# caption phrases are chunks with B1 layout rows
assert tl["phrases"] and tl["phrases"][0]["rows"], tl["phrases"][:1]

# --- renderer: frames render, card avoids faces, transition modes
renderer = render.FrameRenderer(tl)
for t in (0.4, 2.0, 8.0, 20.0, 33.0):
    im = renderer.frame(int(t * render.FPS))
    assert im.size == (1920, 1080)
shot = tl["shots"][0]
card = tl["cards"][0]
x, y = renderer._card_position(shot, card, 372, 243, card["start"] + 0.5)
layers = renderer._layers(shot)
for p in shot["placed"]:
    hx, hy = layers["anchors"][p["name"]]["head"]
    assert not (x - 40 < hx < x + 412 and y - 40 < hy < y + 283), \
        (p["name"], x, y, hx, hy)

for mode in ("fade", "cut"):
    cfg2 = {"render": {"ratio": "16:9", "gap": 0.2, "tail": 0.5,
                       "transition": mode}}
    tl2, _ = render.build_timeline(lines, paths, cfg2, pack=pack,
                                   text_settings=dict(pack.text_style))
    assert tl2["transition"] == mode
    im = render.FrameRenderer(tl2).frame(int(16.2 * render.FPS))
    assert im.size == (1920, 1080)

# --- 9:16 layers + frame
cfg3 = {"render": {"ratio": "9:16", "gap": 0.2, "tail": 0.5,
                   "transition": "slide"}}
tl3, _ = render.build_timeline(lines, paths, cfg3, pack=pack,
                               text_settings=dict(pack.text_style))
im = render.FrameRenderer(tl3).frame(int(2.0 * render.FPS))
assert im.size == (1080, 1920), im.size

# --- every template builds layered (background/bodies/front)
for name in scenes.TEMPLATES:
    if name == "endcard":
        continue
    placed = scenes.resolve_cast(name, None)
    layers = scenes.make_layers(name, "evening", placed)
    assert layers["background"].size == (1920, 1080)
    assert layers["front"].mode == "RGBA"
    assert len(layers["bodies"]) == len(placed)

print("family visual tests OK")
