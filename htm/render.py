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
from PIL import Image, ImageDraw, ImageFont

from . import b1 as b1mod
from . import b1_ai_art
from . import expressions, fonts, packs, rig, scenes, textanim, timings
from .rig import W, H

FPS = 30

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


def _clamp01(x):
    return min(1.0, max(0.0, x))


def _ease_out(x):
    x = _clamp01(x)
    return 1.0 - (1.0 - x) ** 3


def _ease_back(x, s=1.9):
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
                              endcard=ln.endcard,
                              endcard_text=ln.text if ln.endcard else None))
    for i, shot in enumerate(shots):
        shot["end"] = shots[i + 1]["start"] if i + 1 < len(shots) else total

    # ---- expression tracks
    tracks = {}

    def track(name):
        name = name.strip().lower()
        if name not in tracks:
            # 0.45s blend: expression visibly lands on its narration
            # beat instead of drifting in over a second
            tracks[name] = expressions.ExprTrack(
                name, transition=0.45, presets=pack.expressions)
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
    for ln in ([] if is_b1 else lines):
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
                                start=w0 - 0.05,
                                end=w1 + (0.7 if seg["kind"] == "thought"
                                          else 0.25),
                                shot_id=ln.shot_id))

    # ---- narration text phrases
    eff_text = dict(text_settings if text_settings is not None
                    else pack.text_style)
    eff_text["canvas_w"], eff_text["canvas_h"] = canvas
    if canvas[1] > canvas[0]:        # 9:16: fit text to portrait frame
        eff_text["max_width"] = min(eff_text.get("max_width", 1520),
                                    canvas[0] - 140)
        if "y_pct" not in (text_settings or {}):
            eff_text["y_pct"] = 100.0 * (canvas[1] - 120) / canvas[1]
        eff_text["words_per_phrase"] = min(
            eff_text.get("words_per_phrase", 8), 5)
    animator = textanim.TextAnimator(eff_text)
    for i, ln in enumerate([] if is_b1 else lines):
        if ln.kind != "narration" or ln.endcard:
            continue
        nxt = starts[lines[i + 1].id] if i + 1 < len(lines) else None
        animator.add_line(line_words[ln.id], starts[ln.id] + durations[ln.id], nxt)
    phrase_data = []
    for ph, (fnt, size, rows), end in animator.phrases:
        phrase_data.append(dict(
            words=[dict(text=w["text"], start=w["start"], end=w["end"])
                   for w in ph],
            size=size, end=end,
            rows=[[(w["text"], x, ww) for (w, x, ww) in row] for row in rows]))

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
    if not is_b1:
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
                    kind=hit[0], start=hit[1],
                    end=min(hit[1] + 1.7,
                            starts[ln.id] + durations[ln.id] + 0.5),
                    speaker=ln.speaker.strip().lower(),
                    shot_id=ln.shot_id))

    timeline = dict(
        b1=b1_data, language=language, overlays=overlays,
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
        self.base_cache = {}
        self.head_cache = {}
        self.bubble_cache = {}
        self.text_cache = {}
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
            fnt = fonts.load_font(ph["size"],
                                  tl["text_settings"].get("font"))
            rows = [[(dict(text=txt, start=0, end=0), x, ww)
                     for (txt, x, ww) in row] for row in ph["rows"]]
            # restore real word times into row word dicts
            flat = [w for row in rows for (w, x, ww) in row]
            for wdict, src in zip(flat, ph["words"]):
                wdict["start"], wdict["end"] = src["start"], src["end"]
            self.animator.phrases.append(
                (ph["words"], (fnt, ph["size"], rows), ph["end"]))

    def _shot(self, t):
        for shot in self.tl["shots"]:
            if shot["start"] <= t < shot["end"]:
                return shot
        return self.tl["shots"][-1]

    def _base(self, shot):
        key = shot["shot_id"]
        if key not in self.base_cache:
            im, anchors = scenes.make_base(
                shot["template"], shot["tod"], shot["placed"],
                templates=self.pack.templates,
                characters=self.pack.characters,
                canvas=self.canvas)
            if shot["endcard"]:
                style = self.pack.end_card
                d = ImageDraw.Draw(im)
                d.rectangle([0, 0, self.canvas[0], self.canvas[1]],
                            fill=tuple(style["bg"]))
                fnt = fonts.load_font(style["font_size"])
                d.text((self.canvas[0] / 2, self.canvas[1] / 2),
                       shot["endcard_text"] or style["default_text"],
                       font=fnt, fill=tuple(style["fg"]), anchor="mm")
            self.base_cache[key] = (im, anchors)
        return self.base_cache[key]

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
            layer = layer.resize((size, size), Image.BILINEAR)
            if len(self.head_cache) > 4000:
                self.head_cache.clear()
            self.head_cache[key] = layer
        return layer

    def frame(self, f):
        tl = self.tl
        t = f / FPS
        if tl.get("b1"):
            return b1mod.draw_frame(tl, t, tl["text_settings"])
        shot = self._shot(t)
        base, anchors = self._base(shot)
        im = base.copy()
        if shot["endcard"]:
            return im
        # current mouth speaker
        mouth_name = None
        for span in tl["line_spans"]:
            if span["start"] <= t <= span["end"]:
                mouth_name = span["mouth"]
                break
        env = float(tl["env"][f]) if f < len(tl["env"]) else 0.0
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
                layer = layer.resize((size, size), Image.BILINEAR)
            hx, hy = anchor["head"]
            im.paste(layer, (int(hx - size / 2),
                             int(hy + params["dy"] - size / 2)), layer)
        # symbolic overlays pop in at their spoken keyword moment,
        # beside the speaker's head (zoom with the scene layer)
        for ov in tl.get("overlays") or []:
            if ov["shot_id"] != shot["shot_id"]:
                continue
            if not (ov["start"] <= t <= ov["end"]):
                continue
            anchor = anchors.get(ov["speaker"])
            if not anchor:
                continue
            hx, hy = anchor["head"]
            side = 1 if hx < self.canvas[0] / 2 else -1
            ox, oy = hx + side * 215, hy - 175
            p = _clamp01((t - ov["start"]) / 0.35)
            scale = 0.45 + 0.55 * _ease_back(p, s=2.2)
            alpha = min(_clamp01(p / 0.45),
                        _clamp01((ov["end"] - t) / 0.3))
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
            rise = 26 * (1 - _ease_out(p))
            im.paste(layer, (int(ox - nw / 2), int(oy - nw / 2 - rise)),
                     layer)
        # gentle camera push-in over the shot (scene layer only;
        # bubbles + narration text stay fixed). Hard cuts between
        # shots stay — zoom resets each shot.
        local = t - shot["start"]
        dur = max(0.1, shot["end"] - shot["start"])
        zoom = 1.0 + 0.07 * _ease_out(local / dur)
        if zoom > 1.002:
            heads = [anchors[p["name"]]["head"] for p in shot["placed"]
                     if p["name"] in anchors]
            if heads:
                fx = sum(h[0] for h in heads) / len(heads)
                fy = sum(h[1] for h in heads) / len(heads) + 60
            else:
                fx, fy = self.canvas[0] / 2, self.canvas[1] / 2
            cw, ch = self.canvas
            vw, vh = cw / zoom, ch / zoom
            x0 = min(max(fx - vw / 2, 0), cw - vw)
            y0 = min(max(fy - vh / 2, 0), ch - vh)
            im = im.crop((int(x0), int(y0), int(x0 + vw),
                          int(y0 + vh))).resize((cw, ch), Image.BILINEAR)
        # bubbles POP IN at their spoken moment (overshoot scale
        # anchored at the tail), then hold, then fade
        for b in tl["bubbles"]:
            if b["shot_id"] != shot["shot_id"]:
                continue
            if not (b["start"] <= t <= b["end"]):
                continue
            alpha = min(1.0, (t - b["start"]) / 0.12,
                        max(0.0, (b["end"] - t) / 0.3))
            if alpha <= 0.01:
                continue
            anchor = anchors.get(b["speaker"])
            if anchor:
                hx, hy = anchor["head"]
                cx, cy, tail = hx, hy - 235, (hx, hy - 95)
            else:      # voice-only speaker (boss): top centre
                cx, cy, tail = (self.canvas[0] / 2, 150,
                                (self.canvas[0] / 2, 320))
            key = (b["kind"], b["text"], int(cx), int(cy))
            cached = self.bubble_cache.get(key)
            if cached is None:
                cached = textanim.bubble_layer(
                    b["kind"], b["text"], cx, cy, tail,
                    canvas_w=self.canvas[0], canvas_h=self.canvas[1])
                self.bubble_cache[key] = cached
            layer, offset = cached
            p = _clamp01((t - b["start"]) / 0.3)
            if p < 1.0:
                scale = 0.55 + 0.45 * _ease_back(p, s=2.0)
                nw = max(8, int(layer.width * scale))
                nh = max(8, int(layer.height * scale))
                # anchor the pop at the tail point inside the layer
                tx = (tail[0] - offset[0]) * scale
                ty = (tail[1] - offset[1]) * scale
                layer = layer.resize((nw, nh), Image.BILINEAR)
                offset = (int(tail[0] - tx), int(tail[1] - ty))
            if alpha < 0.99:
                layer = textanim.fade(layer, round(alpha, 2))
            im.paste(layer, offset, layer)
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
