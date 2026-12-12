"""Timeline assembly + frame rendering + ffmpeg encode.

Pipeline: parsed lines + voice wavs -> timed timeline (shots, words,
expression tracks, bubbles, narration text) -> PIL frames (multiprocess,
layer caches) -> ffmpeg H.264/AAC, yuv420p, faststart, explicit maps.
"""
import json
import math
import os
import subprocess
import time
import wave
from multiprocessing import Pool

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from . import b1 as b1mod
from . import b1_ai_art
from . import expressions, fonts, packs, rig, scenes, textanim, timings
from .rig import W, H

FPS = 30

# Family Drama animation pacing (Shoyeb 2026-12-12: "halka fast silo
# animated gulo" — a bit fast).  Entrances run ~35-50% longer and
# start slightly BEFORE their narration beat so they settle ON the
# spoken word instead of snapping in after it.  B1 pacing lives in
# htm/b1.py and is unchanged.
PACE_SLIDE_IN = 0.85      # character slide-in at shot start (was .58)
PACE_REPOSITION = 0.68    # per-line reposition step (was .46)
PACE_CARD_IN = 0.62       # info-card float/pop entrance (was .42)
PACE_CARD_OUT = 0.45      # info-card exit (was .30)
PACE_BUBBLE_POP = 0.45    # speech/thought bubble pop (was .30)
PACE_OVERLAY_POP = 0.50   # symbolic overlay pop (was .34)
PACE_TRANSITION = 0.68    # shot slide/fade transition (was .48)
PACE_PUSH_IN = 0.032      # camera push-in amount per shot (was .045)
PACE_EXPR_BLEND = 0.62    # expression blend onto its beat (was .45)

# Symbolic overlay icons: keyword spoken -> icon pops in at that word.
# First hit in spoken order wins, one overlay per line.
OVERLAY_KEYWORDS = [
    ("papers", {"papers", "signed", "sign", "divorce", "letter",
                "envelope", "documents"}),
    ("phone", {"phone", "called", "call", "ringing", "rang", "texted",
               "message", "buzzed"}),
    ("heart", {"love", "heart", "kiss", "hug", "smiled", "smile",
               "laughed", "laugh", "laughing"}),
    ("storm", {"angry", "fight", "shouted", "storm", "furious",
               "slammed", "screamed"}),
    ("clock", {"friday", "clock", "late", "deadline", "tomorrow",
               "midnight"}),
    ("tear", {"cried", "crying", "tears", "tear", "sobbed"}),
    ("coin", {"money", "paid", "bill", "rent", "salary", "dollars",
              "cash"}),
    ("bulb", {"idea", "realized", "suddenly"}),
    ("zzz", {"asleep", "sleeping", "slept", "snoring"}),
    ("star", {"beautiful", "perfect", "amazing", "wonderful"}),
    ("flowers", {"flowers", "flower", "roses", "bouquet"}),
    ("coffee", {"coffee", "tea", "breakfast", "dinner", "cooked"}),
]


# B1-style info cards for Family Drama key beats.  Each entry:
# (keywords, icon, card word, grey sub, overlay kind to suppress).
# The card floats/slides in at the exact spoken keyword, like B1.
CARD_KEYWORDS = [
    ({"anniversary"}, "heart", "Anniversary", "forgot again", "heart"),
    ({"silence", "silent", "nothing"}, "comment", "Silence",
     "said nothing", None),
    ({"scared", "afraid", "shouting", "shouted"}, "ghost", "Scared",
     "more than shouting", "storm"),
    ({"breakfast", "cooked", "cooking", "cook", "toast", "dinner",
      "lunch"}, "cake", "Breakfast", "he cooked", "coffee"),
    ({"coffee", "tea"}, "cake", "Coffee", "spilled", "coffee"),
    ({"laughed", "laugh", "laughing"}, "heart", "She laughed",
     "so hard", "heart"),
    ({"early", "home"}, "door", "Home early", "that evening", None),
    ({"phone", "laptop", "called", "ringing"}, "phone", "Phone",
     "no phone", "phone"),
    ({"played", "playing", "floor"}, "star", "Played again",
     "like I used to", "star"),
    ({"smiled", "smile", "smiling"}, "heart", "First smile",
     "real smile", "heart"),
    ({"months", "years", "weeks"}, "calendar", "Months",
     "time passed", "clock"),
    ({"papers", "signed", "divorce", "documents"}, "cross",
     "Divorce papers", "already signed", "papers"),
    ({"tomorrow", "morning"}, "calendar", "Tomorrow",
     "dated tomorrow", "clock"),
    ({"leaving", "leave", "left", "gone"}, "door", "Leaving",
     "in the morning", None),
    ({"love", "kiss", "hug", "heart"}, "heart", "Love", "her heart",
     "heart"),
    ({"money", "paid", "bill", "rent", "salary", "cash"}, "cash",
     "Money", "the bill", "coin"),
    ({"late", "clock", "deadline", "midnight", "friday"}, "clock",
     "Too late", "the clock", "clock"),
    ({"night", "asleep", "sleeping", "slept"}, "moon", "That night",
     "after dark", "zzz"),
    ({"cried", "crying", "tears", "tear"}, "ghost", "Tears",
     "she cried", "tear"),
    ({"angry", "fight", "furious", "slammed"}, "cross", "The fight",
     "angry words", "storm"),
    ({"work", "boss", "office", "job"}, "gear", "Work", "the boss",
     None),
    ({"school", "book", "study", "homework"}, "book", "School",
     "her book", None),
    ({"flowers", "flower", "roses", "bouquet"}, "heart", "Flowers",
     "for her", "flowers"),
    ({"secret", "knew", "know", "idea", "realized"}, "question",
     "She knew", "the secret", "bulb"),
    ({"family", "daughter", "son", "child", "baby"}, "crowd",
     "Family", "together", None),
    ({"drawer", "letter", "envelope"}, "door", "The drawer",
     "hidden inside", "papers"),
]
EMOTION_CARDS = {
    "happy": ("sun", "Happy", "a good moment"),
    "laughing": ("heart", "Laughter", "she laughed"),
    "hopeful": ("star", "Hope", "maybe okay"),
    "guilty": ("ghost", "Guilty", "he knew it"),
    "sad": ("ghost", "Sad", "it hurt"),
    "tearful": ("ghost", "Tears", "she cried"),
    "cold": ("comment", "Cold", "same as always"),
    "angry": ("cross", "Angry", "the fight"),
    "shocked": ("question", "Shocked", "he froze"),
    "worried": ("ghost", "Worried", "afraid"),
}


def _clamp01(x):
    return min(1.0, max(0.0, x))


def _ease_out(x):
    x = _clamp01(x)
    return 1.0 - (1.0 - x) ** 3


def _ease_back(x, s=1.45):
    """Ease-out with overshoot — pop-in feel."""
    x = _clamp01(x)
    return 1.0 + (s + 1.0) * (x - 1.0) ** 3 + s * (x - 1.0) ** 2


def _overlay_icon(kind, size=150):
    """Symbolic overlay icon on transparency, flat ink-outline style."""
    im = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    ink = (35, 32, 40, 255)
    c = size / 2
    if kind == "heart":
        d.polygon([(c, size * 0.88), (size * 0.12, size * 0.42),
                   (size * 0.30, size * 0.14), (c, size * 0.34),
                   (size * 0.70, size * 0.14), (size * 0.88, size * 0.42)],
                  fill=(232, 74, 90, 255), outline=ink, width=5)
    elif kind == "storm":
        for cx, cy, r in ((0.36, 0.42, 0.24), (0.58, 0.34, 0.28),
                          (0.72, 0.46, 0.20)):
            d.ellipse([size * (cx - r), size * (cy - r),
                       size * (cx + r), size * (cy + r)],
                      fill=(105, 112, 130, 255), outline=ink, width=5)
        d.rectangle([size * 0.16, size * 0.40, size * 0.88, size * 0.58],
                    fill=(105, 112, 130, 255))
        d.polygon([(size * 0.52, size * 0.56), (size * 0.38, size * 0.84),
                   (size * 0.50, size * 0.84), (size * 0.42, size * 0.98),
                   (size * 0.66, size * 0.70), (size * 0.54, size * 0.70)],
                  fill=(250, 205, 60, 255), outline=ink, width=4)
    elif kind == "clock":
        d.ellipse([size * 0.12, size * 0.12, size * 0.88, size * 0.88],
                  fill=(255, 252, 245, 255), outline=ink, width=7)
        d.line([c, c, c, size * 0.26], fill=ink, width=8)
        d.line([c, c, size * 0.68, size * 0.60], fill=(232, 74, 90, 255),
               width=8)
        d.ellipse([c - 7, c - 7, c + 7, c + 7], fill=ink)
    elif kind == "papers":
        d.rectangle([size * 0.24, size * 0.14, size * 0.80, size * 0.88],
                    fill=(255, 252, 245, 255), outline=ink, width=5)
        for i in range(4):
            y = size * (0.32 + i * 0.13)
            d.line([size * 0.34, y, size * 0.70, y],
                   fill=(150, 150, 145, 255), width=5)
        d.line([size * 0.34, size * 0.80, size * 0.58, size * 0.74],
               fill=(232, 74, 90, 255), width=5)
    elif kind == "phone":
        d.rounded_rectangle([size * 0.32, size * 0.10, size * 0.68,
                             size * 0.90], radius=14,
                            fill=(60, 65, 80, 255), outline=ink, width=5)
        d.rectangle([size * 0.38, size * 0.20, size * 0.62, size * 0.76],
                    fill=(190, 225, 245, 255))
        for r in (0.30, 0.42):     # ring marks
            d.arc([c - size * r, c - size * r, c + size * r, c + size * r],
                  -50, 50, fill=(232, 74, 90, 255), width=6)
            d.arc([c - size * r, c - size * r, c + size * r, c + size * r],
                  130, 230, fill=(232, 74, 90, 255), width=6)
    elif kind == "tear":
        d.polygon([(c, size * 0.10), (size * 0.24, size * 0.58),
                   (size * 0.38, size * 0.86), (size * 0.62, size * 0.86),
                   (size * 0.76, size * 0.58)],
                  fill=(120, 180, 230, 255), outline=ink, width=5)
        d.ellipse([size * 0.38, size * 0.58, size * 0.50, size * 0.74],
                  fill=(220, 240, 255, 255))
    elif kind == "coin":
        d.ellipse([size * 0.16, size * 0.16, size * 0.84, size * 0.84],
                  fill=(250, 205, 60, 255), outline=ink, width=6)
        d.ellipse([size * 0.28, size * 0.28, size * 0.72, size * 0.72],
                  outline=(190, 140, 30, 255), width=5)
        fnt = fonts.load_font(int(size * 0.42))
        d.text((c, c), "$", font=fnt, fill=(150, 105, 20, 255),
               anchor="mm")
    elif kind == "bulb":
        d.ellipse([size * 0.26, size * 0.12, size * 0.74, size * 0.62],
                  fill=(255, 232, 130, 255), outline=ink, width=5)
        d.rectangle([size * 0.42, size * 0.62, size * 0.58, size * 0.78],
                    fill=(150, 150, 145, 255), outline=ink, width=4)
        for ang in range(-70, 80, 35):
            import math as _m
            x1 = c + size * 0.34 * _m.sin(_m.radians(ang))
            y1 = size * 0.37 - size * 0.34 * _m.cos(_m.radians(ang))
            x2 = c + size * 0.44 * _m.sin(_m.radians(ang))
            y2 = size * 0.37 - size * 0.44 * _m.cos(_m.radians(ang))
            d.line([x1, y1, x2, y2], fill=(240, 180, 40, 255), width=6)
    elif kind == "zzz":
        for i, (dx, dy, s) in enumerate(((0.30, 0.62, 0.30),
                                         (0.52, 0.40, 0.38),
                                         (0.72, 0.16, 0.46))):
            fnt = fonts.load_font(int(size * s))
            d.text((size * dx, size * dy), "Z", font=fnt,
                   fill=(90, 130, 200, 255), anchor="mm",
                   stroke_width=3, stroke_fill=ink)
    elif kind == "star":
        pts = []
        for i in range(10):
            r = size * (0.42 if i % 2 == 0 else 0.18)
            ang = -math.pi / 2 + i * math.pi / 5
            pts.append((c + r * math.cos(ang), c + r * math.sin(ang)))
        d.polygon(pts, fill=(250, 205, 60, 255), outline=ink, width=5)
    elif kind == "flowers":
        for dx, dy in ((-0.16, -0.10), (0.16, -0.14), (0.0, 0.02)):
            for i in range(5):
                ang = i * 2 * math.pi / 5
                px = c + size * dx + size * 0.11 * math.cos(ang)
                py = size * 0.36 + size * dy + size * 0.11 * math.sin(ang)
                d.ellipse([px - size * 0.09, py - size * 0.09,
                           px + size * 0.09, py + size * 0.09],
                          fill=(245, 150, 175, 255), outline=ink, width=4)
            d.ellipse([c + size * dx - 9, size * 0.36 + size * dy - 9,
                       c + size * dx + 9, size * 0.36 + size * dy + 9],
                      fill=(250, 205, 60, 255), outline=ink, width=3)
        d.polygon([(c - size * 0.16, size * 0.58), (c + size * 0.16,
                   size * 0.58), (c + size * 0.07, size * 0.92),
                   (c - size * 0.07, size * 0.92)],
                  fill=(120, 190, 230, 255), outline=ink, width=5)
    elif kind == "coffee":
        d.rounded_rectangle([size * 0.22, size * 0.38, size * 0.70,
                             size * 0.78], radius=12,
                            fill=(255, 252, 245, 255), outline=ink, width=5)
        d.arc([size * 0.62, size * 0.44, size * 0.90, size * 0.72],
              -80, 80, fill=ink, width=7)
        d.rectangle([size * 0.22, size * 0.38, size * 0.70, size * 0.48],
                    fill=(150, 95, 60, 255))
        for dx in (-0.10, 0.06):
            d.arc([c + size * dx - 16, size * 0.10, c + size * dx + 16,
                   size * 0.34], 200, 340, fill=(170, 170, 165, 255),
                  width=6)
    return im


def _load_wav_24k(path):
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-f", "f32le",
         "-ac", "1", "-ar", "24000", "-"], capture_output=True, check=True)
    return np.frombuffer(r.stdout, dtype=np.float32)


def build_timeline(lines, voice_paths, cfg, narrator=None, progress=None,
                   pack=None, text_settings=None, uploaded=None,
                   language="en"):
    """Returns a picklable timeline dict + stage timing info.

    `pack` is the selected niche/template pack (htm.packs); its scene
    templates, characters, expression presets and text style drive the
    build. `text_settings` overrides the pack's text style (dashboard /
    config values, resolved by the caller). `uploaded` (from
    htm.voice_upload.prepare) replaces per-line generated voice with
    one uploaded full-episode track already aligned to the lines."""
    progress = progress or (lambda *a: None)
    pack = pack or packs.get_pack(cfg=cfg)
    narrator = narrator or pack.narrator
    ratio = str(cfg["render"].get("ratio") or "16:9")
    canvas = (1080, 1920) if ratio == "9:16" else (1920, 1080)
    # Original test-1min style is the DEFAULT (Shoyeb 2026-12-12:
    # "Eita valo silo just mukh er expression thik korle e hoto"):
    # stills + gentle push-in, hard cuts, bubbles only, expressions /
    # blinking / envelope mouth.  Caption text, info cards, slide
    # repositioning and symbolic overlays are opt-in backend options.
    transition = str(cfg["render"].get("transition") or "cut").lower()
    if transition not in ("slide", "fade", "cut"):
        transition = "cut"
    cards_on = bool(cfg["render"].get("cards"))
    slide_on = bool(cfg["render"].get("slide"))
    overlays_on = bool(cfg["render"].get("overlays"))
    bubbles_on = bool(cfg["render"].get("bubbles"))
    gap = cfg["render"].get("gap", 0.35)
    tail = cfg["render"].get("tail", 0.8)
    t0 = time.time()
    sr = 24000

    if uploaded:
        # ---- uploaded voice: line spans + word times from alignment,
        # narration track is the uploaded audio itself (padded to total)
        starts = dict(uploaded["line_starts"])
        durations = dict(uploaded["line_durations"])
        line_words = uploaded["line_words"]
        combined = _load_wav_24k(uploaded["audio_path"])
        last_end = max(starts[ln.id] + durations[ln.id] for ln in lines)
        total = max(len(combined) / sr, last_end) + tail
        pad = int(total * sr) - len(combined)
        if pad > 0:
            combined = np.concatenate(
                [combined, np.zeros(pad, dtype=np.float32)])
        timings_secs = uploaded["stats"].get("transcribe_secs", 0.0)
        progress("timings", len(lines), len(lines),
                 "word timings from uploaded voice alignment")
    else:
        # ---- line timing + combined audio (generated per-line voice)
        starts, durations, audio_parts = {}, {}, []
        t = 0.0
        for i, ln in enumerate(lines):
            starts[ln.id] = t
            samples = _load_wav_24k(voice_paths[ln.id])
            ln_dur = len(samples) / sr
            durations[ln.id] = ln_dur
            audio_parts.append(samples)
            t += ln_dur
            if i < len(lines) - 1:
                audio_parts.append(np.zeros(int(gap * sr),
                                            dtype=np.float32))
                t += gap
        total = t + tail
        audio_parts.append(np.zeros(int(tail * sr), dtype=np.float32))
        combined = np.concatenate(audio_parts)

        # ---- word timings (cached whisper)
        line_words = {}
        for i, ln in enumerate(lines):
            ww = timings.transcribe_words(voice_paths[ln.id], language)
            aligned = timings.align_words(ln.text, ww, durations[ln.id])
            for w in aligned:
                w["start"] += starts[ln.id]
                w["end"] += starts[ln.id]
                w["line"] = ln.id
            line_words[ln.id] = aligned
            progress("timings", i + 1, len(lines), f"word timings {ln.id}")
        timings_secs = time.time() - t0

    n_frames = int(round(total * FPS))
    env = np.zeros(n_frames)
    win = sr // FPS
    for f in range(n_frames):
        seg = combined[f * win:(f + 1) * win]
        env[f] = float(np.sqrt(np.mean(seg ** 2))) if len(seg) else 0.0
    env = np.convolve(env, np.ones(3) / 3, mode="same")
    env = np.clip((env - 0.015) / 0.10, 0, 1) ** 0.8

    # ---- shots (each shot holds until the next shot's first line;
    # for generated voice that equals last-line-end + gap, as before)
    is_b1 = getattr(pack, "renderer", "family") == "b1"
    shots = []
    for idx, ln in enumerate(lines):
        if is_b1:
            # B1: one narration line = one shot, card in every shot
            shots.append(dict(shot_id=idx, template="b1",
                              tod=ln.time_of_day, placed=[],
                              start=starts[ln.id], end=0.0,
                              endcard=ln.endcard,
                              endcard_text=ln.text if ln.endcard else None))
        elif not shots or shots[-1]["shot_id"] != ln.shot_id:
            placed = scenes.resolve_cast(ln.template, ln.cast,
                                         templates=pack.templates,
                                         characters=pack.characters)
            shots.append(dict(shot_id=ln.shot_id, template=ln.template,
                              tod=ln.time_of_day, placed=placed,
                              start=starts[ln.id], end=0.0,
                              scene_no=ln.scene_no, line_ids=[],
                              endcard=ln.endcard,
                              endcard_text=ln.text if ln.endcard else None))
        if not is_b1:
            shots[-1]["line_ids"].append(ln.id)
    for i, shot in enumerate(shots):
        shot["end"] = shots[i + 1]["start"] if i + 1 < len(shots) else total

    if not is_b1:
        # A character with an emotion tag / dialogue in this shot is
        # present in the story beat (e.g. {Mia:laughing} at breakfast)
        # even when the template default cast omitted them.  Add them
        # to a free slot so narration is shown, not just heard.
        by_id = {ln.id: ln for ln in lines}
        for shot in shots:
            if shot["endcard"]:
                continue
            present = {p["name"] for p in shot["placed"]}
            wanted = []
            for lid in shot.get("line_ids", []):
                ln = by_id[lid]
                for name in ln.emotions:
                    if name != "_speaker" and name not in present \
                            and name not in wanted:
                        wanted.append(name)
                if ln.kind == "dialogue":
                    name = ln.speaker.strip().lower()
                    if name not in present and name not in wanted:
                        wanted.append(name)
            if not wanted:
                continue
            tpl = pack.templates[shot["template"]]
            used = {p["slot"] for p in shot["placed"]}
            for name in wanted:
                slot = tpl.default_cast.get(name)
                if slot is None or slot in used:
                    slot = next((sl for sl in tpl.slots
                                 if sl not in used), None)
                if slot is None:
                    continue
                spec = tpl.slots[slot]
                shot["placed"].append(dict(
                    name=name, slot=slot, pose=spec["pose"],
                    cx=spec["cx"], base_y=spec["base_y"],
                    gaze=spec["gaze"],
                    child=rig.character(name, pack.characters)["child"]))
                used.add(slot)
                present.add(name)
            shot["placed"].sort(key=lambda p: p["cx"])

    # ---- expression tracks
    tracks = {}

    def track(name):
        name = name.strip().lower()
        if name not in tracks:
            # Gentle blend: expression lands on its narration beat
            # without snapping (slower pacing, Shoyeb 2026-12-12)
            tracks[name] = expressions.ExprTrack(
                name, transition=PACE_EXPR_BLEND,
                presets=pack.expressions)
            tracks[name].set(0.0, "neutral")
        return tracks[name]

    for shot in shots:
        for p in shot["placed"]:
            track(p["name"])
            if p["pose"] == "lying-bed":
                track(p["name"]).set(shot["start"], "asleep")
    for ln in lines:
        lt = starts[ln.id]
        for name, emo in ln.emotions.items():
            if name == "_speaker":
                track(ln.speaker).set(lt, emo)
            else:
                track(name).set(lt, emo)
        if "_speaker" not in ln.emotions and ln.kind == "narration":
            emo = expressions.heuristic_emotion(ln.text)
            if emo:
                track(ln.speaker).set(lt, emo)
    track_data = {name: dict(keys=tr.keys, blink_off=tr.blink_off,
                             blink_period=tr.blink_period,
                             transition=tr.transition)
                  for name, tr in tracks.items()}

    # ---- bubbles (dialogue + thought segments; B1 has none)
    bubbles = []
    for ln in ([] if is_b1 or not bubbles_on else lines):
        words = line_words[ln.id]
        for seg in ln.segments:
            if seg["kind"] not in ("dialogue", "thought"):
                continue
            if ln.kind == "dialogue" and seg is ln.segments[0]:
                w0, w1 = starts[ln.id], starts[ln.id] + durations[ln.id]
            else:
                seg_words = words[seg["word_start"]:seg["word_end"]]
                if not seg_words:
                    continue
                w0, w1 = seg_words[0]["start"], seg_words[-1]["end"]
            bubbles.append(dict(kind=seg["kind"],
                                speaker=seg["speaker"].strip().lower(),
                                text=seg["text"],
                                start=w0 - 0.18,
                                end=w1 + (0.7 if seg["kind"] == "thought"
                                          else 0.25),
                                shot_id=ln.shot_id))

    # ---- narration text phrases
    eff_text = dict(text_settings if text_settings is not None
                    else pack.text_style)
    if not is_b1:
        # Migrate the exact legacy karaoke defaults (white/yellow,
        # 58px, 8 words) saved in old configs to the B1 caption
        # design Shoyeb asked for.  Any custom colour/size he chose
        # is preserved; only the untouched old default combo moves.
        def _is(value, rgb):
            return textanim._rgb(value, None) == rgb
        if _is(eff_text.get("text_color"), (255, 255, 255)) and \
                _is(eff_text.get("spoken_color"), (255, 213, 0)):
            eff_text["text_color"] = textanim.B1_INK
            eff_text["spoken_color"] = textanim.B1_RED
            if eff_text.get("font_size") in (58, None):
                eff_text["font_size"] = 48
            if eff_text.get("words_per_phrase") in (8, None):
                eff_text["words_per_phrase"] = 7
            if eff_text.get("y_pct") in (92.8, None):
                eff_text["y_pct"] = 91.5
        # Reference subtitle (HalfTheMan Ep6): small italic white,
        # soft shadow, no bg/rule.  Migrate old caption defaults.
        if eff_text.get("font_size") in (48, 58, 64, None) and \
                eff_text.get("font") in (None, "dejavu", "fredoka"):
            eff_text.update(enabled=True, font_size=36,
                            words_per_phrase=6, y_pct=94.2,
                            text_color="#ffffff", font="italic")
        eff_text["style"] = "ref_subtitle"
    eff_text["canvas_w"], eff_text["canvas_h"] = canvas
    if canvas[1] > canvas[0]:        # 9:16: fit text to portrait frame
        eff_text["max_width"] = min(eff_text.get("max_width", 1500),
                                    canvas[0] - 120)
        if "y_pct" not in (text_settings or {}) or \
                eff_text.get("y_pct") == 91.5:
            eff_text["y_pct"] = 93.6
        eff_text["words_per_phrase"] = min(
            eff_text.get("words_per_phrase", 7), 5)
    animator = textanim.TextAnimator(eff_text)
    for i, ln in enumerate([] if is_b1 else lines):
        if ln.endcard:
            continue
        nxt = starts[lines[i + 1].id] if i + 1 < len(lines) else None
        animator.add_line(line_words[ln.id], starts[ln.id] + durations[ln.id], nxt)
    phrase_data = []
    for ph, layout, end in animator.phrases:
        phrase_data.append(dict(
            words=[dict(text=w["text"], start=w["start"], end=w["end"])
                   for w in ph],
            size=layout["size"], end=end,
            rows=layout["rows"], widths=layout["widths"]))

    # ---- mouth speaker per line
    line_spans = []
    for ln in lines:
        mouth = ln.speaker.strip().lower()
        line_spans.append(dict(id=ln.id, start=starts[ln.id],
                               end=starts[ln.id] + durations[ln.id], mouth=mouth,
                               kind=ln.kind))

    b1_data = None
    if is_b1:
        b1_shots, b1_captions = [], []
        metas = [b1mod.plan_line(ln, idx)
                 for idx, ln in enumerate(lines)]
        # Scene-art stage (before render): AI generate per line via
        # free Cloudflare Workers AI, library fallback per line —
        # never fails the build. Mode from cfg b1.scene_art.
        art_stats = b1_ai_art.prepare_scene_art(
            metas, cfg, progress=progress)
        for idx, ln in enumerate(lines):
            meta = metas[idx]
            b1_shots.append(dict(
                start=shots[idx]["start"], end=shots[idx]["end"],
                meta=meta,
                # word timings drive card entrance + doodle beats
                words=[dict(text=w["text"], start=w["start"],
                            end=w["end"])
                       for w in line_words[ln.id]]))
            if not ln.endcard:
                b1_captions += b1mod.caption_chunks(
                    line_words[ln.id], starts[ln.id],
                    starts[ln.id] + durations[ln.id])
        b1_data = dict(shots=b1_shots, captions=b1_captions,
                       art_stats=art_stats)

    # ---- symbolic overlays (family drama): an icon pops in at the
    # exact narration moment its keyword is spoken (Shoyeb's rule:
    # symbolic signs only as animated overlays at the story moment)
    overlays = []
    if not is_b1 and overlays_on:
        for ln in lines:
            if ln.endcard:
                continue
            hit = None
            for w in line_words[ln.id]:
                wt = w["text"].strip(".,!?;:'\"").lower()
                for kind, keys in OVERLAY_KEYWORDS:
                    if wt in keys:
                        hit = (kind, w["start"])
                        break
                if hit:
                    break
            if hit:
                overlays.append(dict(
                    kind=hit[0], start=hit[1] - 0.16,
                    end=min(hit[1] + 1.85,
                            starts[ln.id] + durations[ln.id] + 0.5),
                    speaker=ln.speaker.strip().lower(),
                    shot_id=ln.shot_id))

    # ---- B1-style info cards at key narration beats (family drama).
    # One card per line maximum, entering at the spoken keyword and
    # exiting cleanly before the next card.  Position is chosen at
    # render time to avoid faces/bubbles.
    cards = []
    if not is_b1 and cards_on:
        for ln in lines:
            if ln.endcard:
                continue
            # Strongest story beat wins, not merely the first keyword:
            # "That night I found the divorce papers" cards the papers,
            # not the night.  Lower number = stronger beat.
            priority = {"Divorce papers": 0, "Anniversary": 1,
                        "Leaving": 2, "Tomorrow": 3, "First smile": 4,
                        "She laughed": 5, "Silence": 6, "Scared": 7,
                        "Breakfast": 8, "Coffee": 9, "Phone": 10,
                        "Played again": 11, "Home early": 12,
                        "Months": 13, "That night": 30}
            found, found_rank = None, None
            for wi, w in enumerate(line_words[ln.id]):
                wt = w["text"].strip(".,!?;:'\"").lower()
                for keys, icon, card, sub, suppress in CARD_KEYWORDS:
                    if wt in keys:
                        rank = (priority.get(card, 20), wi)
                        if found_rank is None or rank < found_rank:
                            found_rank = rank
                            found = dict(icon=icon, card=card, sub=sub,
                                         suppress=suppress,
                                         start=w["start"] - 0.24,
                                         word=wt)
                        break
            if found and found["card"] == "Breakfast" and \
                    "never" in ln.text.lower():
                found["card"] = "Never cook"
                found["sub"] = "you never cook"
            if found is None:
                emo = ln.emotions.get("_speaker") or \
                    next((e for n, e in ln.emotions.items()
                          if n != "_speaker"), None)
                if emo in EMOTION_CARDS:
                    icon, card, sub = EMOTION_CARDS[emo]
                    found = dict(icon=icon, card=card, sub=sub,
                                 suppress=None,
                                 start=starts[ln.id] - 0.10, word=emo)
            if found:
                line_end = starts[ln.id] + durations[ln.id]
                cards.append(dict(
                    **found,
                    end=min(line_end + 0.45, found["start"] + 2.7),
                    shot_id=ln.shot_id, line_id=ln.id,
                    speaker=ln.speaker.strip().lower(),
                    index=len(cards)))
        for i, card in enumerate(cards):
            if i + 1 < len(cards):
                card["end"] = min(card["end"],
                                   cards[i + 1]["start"] - 0.08)
            card["end"] = max(card["end"], card["start"] + 0.55)
        # A card already says it: drop the duplicate symbolic icon.
        suppress_at = {(c["line_id"], c["suppress"]) for c in cards
                       if c.get("suppress")}
        if suppress_at:
            kept = []
            for ov in overlays:
                # overlay has no line_id; match by shot + time window
                dup = any(c["shot_id"] == ov["shot_id"]
                          and c.get("suppress") == ov["kind"]
                          and abs(c["start"] - ov["start"]) < 1.2
                          for c in cards)
                if not dup:
                    kept.append(ov)
            overlays = kept

    # ---- slide animation tracks, synced to narration beats.
    # Characters slide in at shot start, then reposition in small
    # steps at each line: the focus character moves toward the scene
    # centre/other character, the rest ease back.  No looping motion,
    # no sway, no limb animation — translation only, on the beat.
    slide_tracks = {}
    if not is_b1 and slide_on:
        by_id = {ln.id: ln for ln in lines}
        for shot_idx, shot in enumerate(shots):
            if shot["endcard"] or not shot["placed"]:
                continue
            placed = shot["placed"]
            centre = sum(p["cx"] for p in placed) / len(placed)
            tracks = {p["name"]: [] for p in placed}
            targets = {p["name"]: 0.0 for p in placed}
            shot_lines = [by_id[lid] for lid in shot.get("line_ids", [])]
            for li, ln in enumerate(shot_lines):
                # focus: dialogue/thought speaker, else emotion-tagged
                # character, else narrator, else a mentioned character
                focus = None
                if ln.kind in ("dialogue", "thought"):
                    cand = ln.speaker.strip().lower()
                    if cand in tracks:
                        focus = cand
                if focus is None:
                    for name in ln.emotions:
                        if name in tracks:
                            focus = name
                            break
                if focus is None:
                    cand = ln.speaker.strip().lower()
                    if cand in tracks:
                        focus = cand
                if focus is None:
                    low = ln.text.lower()
                    for p in placed:
                        if p["name"] in low:
                            focus = p["name"]
                            break
                if focus is None and placed:
                    focus = placed[0]["name"]
                line_t = starts[ln.id]
                for p in placed:
                    name = p["name"]
                    pose = p["pose"]
                    amp = 26.0 if pose.startswith("standing") else \
                        15.0 if pose.startswith("seated") else 8.0
                    if name == focus:
                        direction = 1.0 if p["cx"] < centre else \
                            -1.0 if p["cx"] > centre else \
                            (1.0 if shot_idx % 2 == 0 else -1.0)
                        # Alternate a little by line so consecutive
                        # beats visibly step, without drifting away.
                        target = direction * amp * (1.0 if li % 2 == 0
                                                    else 0.45)
                    else:
                        direction = -1.0 if p["cx"] < centre else 1.0
                        target = direction * amp * 0.32
                    if li == 0:
                        # Slide in from the nearest side at shot start.
                        entry = -118.0 if p["cx"] < 960 else 118.0
                        if pose.startswith("seated"):
                            entry *= 0.55
                        elif pose == "lying-bed":
                            entry *= 0.35
                        tracks[name].append((shot["start"], entry))
                        tracks[name].append((shot["start"] + PACE_SLIDE_IN, target))
                    else:
                        # Start just before the line so the step is
                        # already moving as the narration beat lands
                        tracks[name].append(
                            (line_t - 0.22, targets[name]))
                        tracks[name].append(
                            (line_t - 0.22 + PACE_REPOSITION, target))
                    targets[name] = target
            slide_tracks[shot["shot_id"]] = tracks

    timeline = dict(
        b1=b1_data, language=language, overlays=overlays, cards=cards,
        slide_tracks=slide_tracks, transition=transition,
        total=total, n_frames=n_frames, env=env, combined=combined, sr=sr,
        shots=shots, tracks=track_data, bubbles=bubbles,
        phrases=phrase_data, line_spans=line_spans,
        text_settings=animator.s, narrator=narrator.strip().lower(),
        pack_id=pack.id, canvas=canvas, ratio=ratio)
    return timeline, dict(timings_secs=timings_secs)


# --------------------------------------------------------------- frame render
class FrameRenderer:
    def __init__(self, tl):
        self.tl = tl
        self.pack = packs.get_pack(tl.get("pack_id"))
        self.canvas = tuple(tl.get("canvas") or (W, H))
        self.layer_cache = {}
        self.head_cache = {}
        self._rim_cache = {}
        self.bubble_cache = {}
        self.card_cache = {}
        self.overlay_cache = {}
        self.tracks = {}
        for name, td in tl["tracks"].items():
            tr = expressions.ExprTrack(name, td["transition"],
                                       presets=self.pack.expressions)
            tr.keys = [(t, dict(p)) for t, p in td["keys"]]
            tr.blink_off, tr.blink_period = td["blink_off"], td["blink_period"]
            self.tracks[name] = tr
        self.animator = textanim.TextAnimator(tl["text_settings"])
        self.animator.phrases = []
        for ph in tl["phrases"]:
            layout = dict(
                font=fonts.load_font(ph["size"],
                                     tl["text_settings"].get("font")),
                size=ph["size"], rows=ph["rows"], widths=ph["widths"])
            self.animator.phrases.append((ph["words"], layout, ph["end"]))

    def _shot(self, t):
        for shot in self.tl["shots"]:
            if shot["start"] <= t < shot["end"]:
                return shot
        return self.tl["shots"][-1]

    def _shot_index(self, shot):
        for i, s in enumerate(self.tl["shots"]):
            if s["shot_id"] == shot["shot_id"] and s["start"] == shot["start"]:
                return i
        return 0

    def _layers(self, shot):
        key = shot["shot_id"]
        if key not in self.layer_cache:
            layers = scenes.make_layers(
                shot["template"], shot["tod"], shot["placed"],
                templates=self.pack.templates,
                characters=self.pack.characters,
                canvas=self.canvas)
            if shot["endcard"]:
                style = self.pack.end_card
                bg = Image.new("RGB", self.canvas, tuple(style["bg"]))
                d = ImageDraw.Draw(bg)
                # Soft radial-feel backdrop + red B1 accent rule.
                cw, ch = self.canvas
                for scale, col in ((1.0, (34, 40, 58)),
                                   (0.72, (42, 50, 70)),
                                   (0.45, (52, 60, 82))):
                    d.ellipse([cw / 2 - cw * 0.42 * scale,
                               ch / 2 - ch * 0.42 * scale,
                               cw / 2 + cw * 0.42 * scale,
                               ch / 2 + ch * 0.42 * scale], fill=col)
                fnt = fonts.load_font(style["font_size"])
                text = shot["endcard_text"] or style["default_text"]
                d.text((cw / 2, ch / 2 - 24), text, font=fnt,
                       fill=tuple(style["fg"]), anchor="mm")
                tw = d.textlength(text, font=fnt)
                d.line([cw / 2 - tw / 2, ch / 2 + 52,
                        cw / 2 + tw / 2, ch / 2 + 52],
                       fill=(236, 67, 56), width=7)
                layers["background"] = bg
                layers["bodies"] = []
                layers["front"] = Image.new("RGBA", self.canvas,
                                            (0, 0, 0, 0))
                layers["front_shadow"] = layers["front"]
            self.layer_cache[key] = layers
        return self.layer_cache[key]

    def _head(self, name, p, mouth_open, blink):
        ch = rig.character(name, self.pack.characters)
        q = tuple(round(p[k] / 0.05) for k in expressions.PARAMS)
        key = (name, q, round(mouth_open / 0.08), round(blink / 0.15))
        layer = self.head_cache.get(key)
        if layer is None:
            layer = rig.draw_head_layer(ch["rx"], ch["ry"], ch["hair"],
                                        ch["female"], p, mouth_open, blink,
                                        bow=ch["bow"])
            size = ch["head_scale"]
            layer = layer.resize((size, size), Image.LANCZOS)
            if len(self.head_cache) > 4000:
                self.head_cache.clear()
            self.head_cache[key] = layer
        return layer

    def _slide_dx(self, shot, name, t):
        """Narration-beat slide offset (px) for one character."""
        keys = (self.tl.get("slide_tracks") or {}).get(
            shot["shot_id"], {}).get(name) or []
        if not keys:
            return 0.0
        if t <= keys[0][0]:
            return keys[0][1]
        for (t0, x0), (t1, x1) in zip(keys, keys[1:]):
            if t0 <= t <= t1:
                u = _clamp01((t - t0) / max(0.01, t1 - t0))
                # smoothstep: gentle start/stop, no bounce/sway
                u = u * u * (3 - 2 * u)
                return x0 + (x1 - x0) * u
        return keys[-1][1]

    def _scene_frame(self, shot, t):
        """Background + sliding bodies/heads + front furniture +
        symbolic overlays, with gentle camera push-in.  Cards,
        bubbles and captions are drawn afterwards, fixed to frame."""
        tl = self.tl
        layers = self._layers(shot)
        anchors = layers["anchors"]
        im = layers["background"].copy()
        if shot["endcard"]:
            return im
        # current mouth speaker
        mouth_name = None
        for span in tl["line_spans"]:
            if span["start"] <= t <= span["end"]:
                mouth_name = span["mouth"]
                break
        f = int(round(t * FPS))
        env = float(tl["env"][f]) if 0 <= f < len(tl["env"]) else 0.0
        offsets = {}
        # warm rim glow: blurred orange silhouette behind each body,
        # offset toward the light — characters glow, never flat
        for body in layers["bodies"]:
            dx = self._slide_dx(shot, body["name"], t)
            ox, oy = body["offset"]
            rim = body.get("_rim")
            if rim is None:
                alpha = body["layer"].split()[3]
                rim = Image.new("RGBA", body["layer"].size,
                                (255, 168, 88, 0))
                rim.putalpha(alpha.point(lambda a: int(a * 0.55)))
                rim = rim.filter(ImageFilter.GaussianBlur(14))
                body["_rim"] = rim
            im.paste(rim, (int(ox + dx + 12), int(oy - 8)), rim)
        for body in layers["bodies"]:
            name = body["name"]
            dx = self._slide_dx(shot, name, t)
            offsets[name] = dx
            ox, oy = body["offset"]
            im.paste(body["layer"], (int(ox + dx), int(oy)),
                     body["layer"])
        for p in shot["placed"]:
            name = p["name"]
            anchor = anchors[name]
            tr = self.tracks.get(name)
            params = tr.at(t) if tr else dict(
                self.pack.expressions["neutral"])
            if params["lookx"] == 0:
                params["lookx"] = anchor["gaze"]
            mouth_open = 0.0
            if name == mouth_name:
                mouth_open = min(0.72, env * 0.62)
            if params["happy"] > 0.5:
                mouth_open = max(mouth_open, 0.5)
            blink = tr.blink(t) if tr else 0.0
            layer = self._head(name, params, mouth_open, blink)
            size = int(rig.character(name, self.pack.characters)
                       ["head_scale"] * anchor.get("scale", 1.0))
            if size != layer.width:
                layer = layer.resize((size, size), Image.LANCZOS)
            hx, hy = anchor["head"]
            hx += offsets.get(name, 0.0)
            # head rim glow toward the light (cached per head layer)
            _rim = self._rim_cache.get(id(layer))
            if _rim is None:
                _alpha = layer.split()[3]
                _rim = Image.new("RGBA", layer.size, (255, 178, 96, 0))
                _rim.putalpha(_alpha.point(lambda a: int(a * 0.5)))
                _rim = _rim.filter(ImageFilter.GaussianBlur(10))
                if len(self._rim_cache) > 4000:
                    self._rim_cache.clear()
                self._rim_cache[id(layer)] = _rim
            im.paste(_rim, (int(hx - size / 2 + 9),
                            int(hy + params["dy"] - size / 2 - 6)), _rim)
            im.paste(layer, (int(hx - size / 2),
                             int(hy + params["dy"] - size / 2)), layer)
        # Front furniture over bodies (table/counter/blanket/door),
        # with its soft shadow.
        im.paste(layers["front_shadow"], (0, 10),
                 layers["front_shadow"])
        im.paste(layers["front"], (0, 0), layers["front"])
        # Symbolic overlays slide/pop in at their spoken keyword,
        # beside the speaker's head (following the character slide).
        for ov in tl.get("overlays") or []:
            if ov["shot_id"] != shot["shot_id"]:
                continue
            if not (ov["start"] <= t <= ov["end"]):
                continue
            anchor = anchors.get(ov["speaker"])
            if not anchor:
                continue
            hx, hy = anchor["head"]
            hx += offsets.get(ov["speaker"], 0.0)
            side = 1 if hx < self.canvas[0] / 2 else -1
            ox, oy = hx + side * 205, hy - 168
            p = _clamp01((t - ov["start"]) / PACE_OVERLAY_POP)
            scale = 0.55 + 0.45 * _ease_back(p, s=1.6)
            alpha = min(_clamp01(p / 0.55),
                        _clamp01((ov["end"] - t) / 0.45))
            if alpha <= 0.01:
                continue
            icon = self.overlay_cache.get(ov["kind"])
            if icon is None:
                icon = _overlay_icon(ov["kind"])
                self.overlay_cache[ov["kind"]] = icon
            nw = max(8, int(icon.width * scale))
            layer = icon.resize((nw, nw), Image.BILINEAR)
            if alpha < 0.99:
                layer = textanim.fade(layer, round(alpha, 2))
            slide = side * 44 * (1 - _ease_out(p))
            rise = 18 * (1 - _ease_out(p))
            im.paste(layer,
                     (int(ox - nw / 2 + slide), int(oy - nw / 2 - rise)),
                     layer)
        # subtle bloom: bright areas bleed warm light (reference glow)
        _small = im.resize((im.width // 4, im.height // 4),
                           Image.BILINEAR)
        _bloom = _small.filter(ImageFilter.GaussianBlur(4)).point(
            lambda v: int(v * 0.30)).resize(im.size, Image.BILINEAR)
        im = ImageChops.add(im, _bloom)
        # Gentle camera push-in over the shot (scene layer only;
        # cards/bubbles/caption stay fixed to the frame).
        local = t - shot["start"]
        dur = max(0.1, shot["end"] - shot["start"])
        # Reference framing grammar: shots alternate wide / closer
        # framing with a slow zoom + pan, hard cut on the beat.
        base_zoom = 1.16 if (shot.get("shot_id") or 0) % 2 else 1.0
        zoom = base_zoom + 0.055 * _ease_out(local / dur)
        if zoom > 1.002 or base_zoom > 1.0:
            heads = [(anchors[p["name"]]["head"][0]
                      + offsets.get(p["name"], 0.0),
                      anchors[p["name"]]["head"][1])
                     for p in shot["placed"] if p["name"] in anchors]
            if heads:
                fx = sum(h[0] for h in heads) / len(heads)
                fy = sum(h[1] for h in heads) / len(heads) + 70
            else:
                fx, fy = self.canvas[0] / 2, self.canvas[1] / 2
            cw, ch = self.canvas
            vw, vh = cw / zoom, ch / zoom
            pan = (local / dur - 0.5) * 46
            x0 = min(max(fx + pan - vw / 2, 0), cw - vw)
            y0 = min(max(fy - vh / 2, 0), ch - vh)
            im = im.crop((int(x0), int(y0), int(x0 + vw),
                          int(y0 + vh))).resize((cw, ch), Image.BILINEAR)
        return im

    def _card_position(self, shot, card, card_w, card_h, t):
        """Pick a card corner that does not cover faces.

        Candidates are scored by overlap with head boxes (including
        slide offset) and a mild preference for the side opposite
        the speaker / top corners."""
        layers = self._layers(shot)
        anchors = layers["anchors"]
        cw, ch = self.canvas
        margin = 54
        candidates = [
            (margin, 58),
            (cw - margin - card_w, 58),
            (margin, int(ch * 0.34)),
            (cw - margin - card_w, int(ch * 0.34)),
        ]
        if ch > cw:      # portrait: top corners only, heads are lower
            candidates = candidates[:2] + [(margin, 420),
                                           (cw - margin - card_w, 420)]
        head_boxes = []
        for p in shot["placed"]:
            anchor = anchors.get(p["name"])
            if not anchor:
                continue
            hx, hy = anchor["head"]
            hx += self._slide_dx(shot, p["name"], t)
            r = 175 * anchor.get("scale", 1.0)
            head_boxes.append((hx - r, hy - r, hx + r, hy + r))
        # Also avoid speech/thought bubbles active during the card
        # (approximate bubble box above the speaker's head).
        for b in self.tl.get("bubbles") or []:
            if b["shot_id"] != shot["shot_id"]:
                continue
            if b["end"] < card["start"] or b["start"] > card["end"]:
                continue
            anchor = anchors.get(b["speaker"])
            if not anchor:
                continue
            hx, hy = anchor["head"]
            hx += self._slide_dx(shot, b["speaker"], t)
            lift = 300 if ch > cw else 252
            head_boxes.append((hx - 340, hy - lift - 120,
                               hx + 340, hy - lift + 120))
        speaker = anchors.get(card.get("speaker"))
        best, best_score = candidates[0], None
        for idx, (x, y) in enumerate(candidates):
            score = idx * 9000          # prefer top corners
            for hx0, hy0, hx1, hy1 in head_boxes:
                ox = max(0, min(x + card_w, hx1) - max(x, hx0))
                oy = max(0, min(y + card_h, hy1) - max(y, hy0))
                score += ox * oy * 4
            if speaker:
                # prefer the side away from the speaker's face
                if (x + card_w / 2 < cw / 2) == \
                        (speaker["head"][0] < cw / 2):
                    score += 26000
            if best_score is None or score < best_score:
                best, best_score = (x, y), score
        return best

    def _draw_cards(self, im, shot, t):
        for card in self.tl.get("cards") or []:
            if card["shot_id"] != shot["shot_id"]:
                continue
            if not (card["start"] <= t <= card["end"]):
                continue
            portrait = self.canvas[1] > self.canvas[0]
            card_w = 400 if portrait else 372
            key = (card["icon"], card["card"], card["sub"],
                   card["index"] % 2, card_w)
            layer0 = self.card_cache.get(key)
            if layer0 is None:
                meta = dict(icon=card["icon"], card=card["card"],
                            sub=card["sub"], headline=card["card"],
                            index=card["index"])
                layer0 = b1mod.card_layer(meta, card_w, font_family="fredoka")
                self.card_cache[key] = layer0
            x, y = self._card_position(shot, card, card_w,
                                       layer0.height, t)
            # Float/slide in from the nearest edge with overshoot,
            # hold, then slide/fade out cleanly.
            p_in = _clamp01((t - card["start"]) / PACE_CARD_IN)
            p_out = _clamp01((card["end"] - t) / PACE_CARD_OUT)
            e = _ease_back(p_in)
            scale = 0.88 + 0.12 * e
            nw = max(8, int(card_w * scale))
            nh = max(8, int(layer0.height * scale))
            from_left = x + card_w / 2 < self.canvas[0] / 2
            slide_x = (-120 if from_left else 120) * (1 - _ease_out(p_in))
            slide_x += (120 if from_left else -120) * (1 - p_out) \
                if p_out < 1 else 0
            slide_y = 34 * (1 - e) + 20 * (1 - _ease_out(p_out))
            alpha = min(_clamp01(p_in / 0.6), _ease_out(p_out))
            if alpha <= 0.01:
                continue
            # Growing soft shadow under the card.
            if alpha > 0.03:
                shadow = Image.new("RGBA", (nw, nh), (0, 0, 0, 0))
                ImageDraw.Draw(shadow).rounded_rectangle(
                    [8, 12, nw - 8, nh - 2], radius=20,
                    fill=(54, 42, 28, int(76 * alpha)))
                shadow = shadow.filter(ImageFilter.GaussianBlur(9))
                im.paste(shadow,
                         (int(x + (card_w - nw) / 2 + slide_x),
                          int(y + (layer0.height - nh) / 2 + slide_y + 10)),
                         shadow)
            layer = layer0.resize((nw, nh), Image.BILINEAR)
            if alpha < 0.99:
                layer = textanim.fade(layer, round(alpha, 2))
            im.paste(layer,
                     (int(x + (card_w - nw) / 2 + slide_x),
                      int(y + (layer0.height - nh) / 2 + slide_y)),
                     layer)

    def frame(self, f):
        tl = self.tl
        t = f / FPS
        if tl.get("b1"):
            return b1mod.draw_frame(tl, t, tl["text_settings"])
        shot = self._shot(t)
        im = self._scene_frame(shot, t)
        # Smooth shot transition (slide/fade; "cut" in backend config
        # restores hard cuts).  UI layers below are not transitioned.
        mode = tl.get("transition") or "slide"
        idx = self._shot_index(shot)
        local = t - shot["start"]
        if mode != "cut" and idx > 0 and local < PACE_TRANSITION:
            prev = tl["shots"][idx - 1]
            prev_im = self._scene_frame(
                prev, max(prev["start"], prev["end"] - 1.0 / FPS))
            u = _ease_out(local / PACE_TRANSITION)
            cw, ch = self.canvas
            if mode == "fade":
                im = Image.blend(prev_im, im, u)
            else:
                # New scene slides in; old scene slides out the other
                # way, with a soft shadow seam between them.
                direction = 1 if idx % 2 == 1 else -1
                canvas = Image.new("RGB", self.canvas, (30, 30, 36))
                prev_x = int(-direction * cw * 0.34 * u)
                cur_x = int(direction * cw * (1 - u))
                canvas.paste(prev_im, (prev_x, 0))
                seam = Image.new("RGBA", (70, ch), (0, 0, 0, 0))
                sd = ImageDraw.Draw(seam)
                for i in range(70):
                    a = int(120 * (1 - i / 70))
                    sd.line([i, 0, i, ch], fill=(40, 32, 24, a))
                if direction > 0:
                    seam = seam.transpose(Image.FLIP_LEFT_RIGHT)
                    canvas.paste(seam, (cur_x - 70, 0), seam)
                else:
                    canvas.paste(seam, (cur_x + cw, 0), seam)
                canvas.paste(im, (cur_x, 0))
                im = canvas
        if shot["endcard"]:
            return im
        layers = self._layers(shot)
        anchors = layers["anchors"]
        # B1-style info cards at key beats (never over faces).
        self._draw_cards(im, shot, t)
        # Bubbles pop/slide in at their spoken moment, anchored at
        # the tail; bubble centre follows the speaker's slide.
        for b in tl["bubbles"]:
            if b["shot_id"] != shot["shot_id"]:
                continue
            if not (b["start"] <= t <= b["end"]):
                continue
            alpha = min(1.0, (t - b["start"]) / 0.30,
                        max(0.0, (b["end"] - t) / 0.45))
            if alpha <= 0.01:
                continue
            anchor = anchors.get(b["speaker"])
            if anchor:
                hx, hy = anchor["head"]
                hx += self._slide_dx(shot, b["speaker"], t)
                # Keep the bubble above the face; in portrait there is
                # room higher up, so lift it further from the head.
                lift = 300 if self.canvas[1] > self.canvas[0] else 252
                cx, cy, tail = hx, hy - lift, (hx, hy - 105)
            else:      # voice-only speaker (boss): top centre
                cx, cy, tail = (self.canvas[0] / 2, 170,
                                (self.canvas[0] / 2, 340))
            key = (b["kind"], b["text"], int(cx), int(cy),
                   self.canvas)
            cached = self.bubble_cache.get(key)
            if cached is None:
                cached = textanim.bubble_layer(
                    b["kind"], b["text"], cx, cy, tail,
                    canvas_w=self.canvas[0], canvas_h=self.canvas[1])
                if len(self.bubble_cache) > 300:
                    self.bubble_cache.clear()
                self.bubble_cache[key] = cached
            layer, offset = cached
            p = _clamp01((t - b["start"]) / PACE_BUBBLE_POP)
            if p < 1.0:
                scale = 0.72 + 0.28 * _ease_back(p, s=1.5)
                nw = max(8, int(layer.width * scale))
                nh = max(8, int(layer.height * scale))
                tx = (tail[0] - offset[0]) * scale
                ty = (tail[1] - offset[1]) * scale
                layer = layer.resize((nw, nh), Image.BILINEAR)
                offset = (int(tail[0] - tx),
                          int(tail[1] - ty + 16 * (1 - _ease_out(p))))
            if alpha < 0.99:
                layer = textanim.fade(layer, round(alpha, 2))
            im.paste(layer, offset, layer)
        # B1-design caption chunk (bottom-centre by default).
        self.animator.draw(im, t)
        return im


_worker = None


def _init_worker(tl):
    global _worker
    _worker = FrameRenderer(tl)


def _render_segment(task):
    """Render + encode one frame range to a silent mp4 segment."""
    start, end, seg_path, crf, preset, fps = task
    cw, ch = _worker.canvas
    cmd = ["ffmpeg", "-y", "-v", "error",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{cw}x{ch}",
           "-r", str(fps), "-i", "-",
           "-an", "-vf", "format=yuv420p", "-threads", "1",
           "-c:v", "libx264", "-crf", str(crf), "-preset", preset,
           "-g", str(max(1, end - start)),
           "-keyint_min", str(max(1, end - start)),
           "-sc_threshold", "0", seg_path]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                            stderr=subprocess.PIPE)
    for f in range(start, end):
        proc.stdin.write(_worker.frame(f).tobytes())
    proc.stdin.close()
    err = proc.stderr.read().decode(errors="replace")
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"segment encode failed: {err[-400:]}")
    return end - start


def render_video(tl, out_path, cfg, jobs=4, progress=None):
    """Render frames + encode. Returns timing dict."""
    progress = progress or (lambda *a: None)
    t0 = time.time()
    audio_path = out_path + ".audio.wav"
    pcm = np.clip(tl["combined"], -1, 1)
    with wave.open(audio_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(tl["sr"])
        wf.writeframes((pcm * 32767).astype(np.int16).tobytes())

    rcfg = cfg["render"]
    n = tl["n_frames"]
    fps = rcfg.get("fps", FPS)
    cw, ch = tl.get("canvas") or (W, H)
    scale = ""
    if (rcfg.get("width"), rcfg.get("height")) != (cw, ch):
        scale = f"scale={rcfg['width']}:{rcfg['height']},"

    if jobs > 1 and n > 600:
        # parallel segment encode, then concat-copy + audio mux
        seg_dir = out_path + ".segments"
        os.makedirs(seg_dir, exist_ok=True)
        bounds = [round(i * n / jobs) for i in range(jobs + 1)]
        tasks = [(bounds[i], bounds[i + 1],
                  os.path.join(seg_dir, f"seg{i}.mp4"),
                  rcfg.get("crf", 18), rcfg.get("preset", "veryfast"), fps)
                 for i in range(jobs) if bounds[i + 1] > bounds[i]]
        done = 0
        with Pool(jobs, initializer=_init_worker, initargs=(tl,)) as pool:
            for count in pool.imap_unordered(_render_segment, tasks):
                done += count
                progress("render", done, n, f"rendered {done}/{n} frames")
        list_path = os.path.join(seg_dir, "list.txt")
        with open(list_path, "w") as f:
            for _s, _e, seg_path, *_ in tasks:
                f.write(f"file '{os.path.abspath(seg_path)}'\n")
        cmd = ["ffmpeg", "-y", "-v", "error",
               "-f", "concat", "-safe", "0", "-i", list_path,
               "-i", audio_path,
               "-map", "0:v", "-map", "1:a"]
        if scale:
            cmd += ["-vf", f"{scale}format=yuv420p",
                    "-c:v", "libx264", "-crf", str(rcfg.get("crf", 18)),
                    "-preset", rcfg.get("preset", "veryfast")]
        else:
            cmd += ["-c:v", "copy"]
        cmd += ["-c:a", "aac", "-b:a", "160k",
                "-movflags", "+faststart",
                "-t", f"{tl['total']:.3f}", out_path]
        r = subprocess.run(cmd, capture_output=True, text=True)
        for _s, _e, seg_path, *_ in tasks:
            if os.path.exists(seg_path):
                os.remove(seg_path)
        os.remove(list_path)
        os.rmdir(seg_dir)
        if r.returncode != 0:
            raise RuntimeError(f"concat failed: {r.stderr[-500:]}")
    else:
        cmd = ["ffmpeg", "-y", "-v", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{cw}x{ch}",
               "-r", str(fps), "-i", "-",
               "-i", audio_path,
               "-map", "0:v", "-map", "1:a",
               "-vf", f"{scale}format=yuv420p",
               "-c:v", "libx264", "-crf", str(rcfg.get("crf", 18)),
               "-preset", rcfg.get("preset", "veryfast"),
               "-c:a", "aac", "-b:a", "160k",
               "-movflags", "+faststart",
               "-t", f"{tl['total']:.3f}", out_path]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE,
                                stderr=subprocess.PIPE)
        renderer = FrameRenderer(tl)
        for f in range(n):
            proc.stdin.write(renderer.frame(f).tobytes())
            if f % 150 == 0:
                progress("render", f, n, f"rendered {f}/{n} frames")
        proc.stdin.close()
        err = proc.stderr.read().decode(errors="replace")
        proc.wait()
        if proc.returncode != 0:
            raise RuntimeError(f"ffmpeg failed: {err[-500:]}")
        progress("render", n, n, f"rendered {n}/{n} frames")

    os.remove(audio_path)
    secs = time.time() - t0
    return dict(render_secs=secs, frames=n, fps=n / secs,
                bytes=os.path.getsize(out_path))
