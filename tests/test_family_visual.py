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
assert textanim.DEFAULT_SETTINGS["text_color"] == textanim.B1_INK
assert textanim.DEFAULT_SETTINGS["spoken_color"] == textanim.B1_RED

# --- timeline with fake voice/timings
pack = packs.get_pack("animated-family-drama")
parsed = script_parse.parse_script(SCRIPT, pack=pack)
lines = parsed["lines"]
assert len(lines) == 10, len(lines)

render._load_wav_24k = lambda path: np.zeros(24000 * 4, dtype=np.float32)
timings.transcribe_words = lambda path, language="en": []
timings.align_words = lambda text, ww, dur: words_for(
    text, per=max(0.18, dur / max(1, len(text.split()))))

cfg = {"render": {"ratio": "16:9", "gap": 0.2, "tail": 0.5,
                  "transition": "slide"}}
paths = {ln.id: "fake.wav" for ln in lines}
tl, _ = render.build_timeline(lines, paths, cfg, pack=pack,
                              text_settings=dict(pack.text_style))
assert tl["transition"] == "slide"
assert tl["cards"], "key-beat cards missing"
card_words = [c["card"] for c in tl["cards"]]
assert "Anniversary" in card_words, card_words
assert "Divorce papers" in card_words, card_words
# cards enter at/after their line start and exit before the next card
for a, b in zip(tl["cards"], tl["cards"][1:]):
    assert a["end"] <= b["start"] + 0.01, (a, b)
# Mia has emotion tags in scenes 1-2, so she must be staged there
shot_names = [{p["name"] for p in s["placed"]} for s in tl["shots"]]
assert any("mia" in n for n in shot_names[:1]), shot_names
assert any("mia" in n for n in shot_names[1:2]), shot_names
# slide tracks: entrance offset settles, then beat steps move
tracks = tl["slide_tracks"]
assert tracks, "slide tracks missing"
first = next(iter(tracks.values()))
someone = next(iter(first.values()))
assert abs(someone[0][1]) > 30, someone          # slides in
assert abs(someone[1][1]) < 40, someone          # settles near place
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
