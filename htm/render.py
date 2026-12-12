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
from . import expressions, fonts, packs, rig, scenes, textanim, timings
from .rig import W, H

FPS = 30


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
            tracks[name] = expressions.ExprTrack(
                name, presets=pack.expressions)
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
        for idx, ln in enumerate(lines):
            meta = b1mod.plan_line(ln, idx)
            b1_shots.append(dict(start=shots[idx]["start"],
                                 end=shots[idx]["end"], meta=meta))
            if not ln.endcard:
                b1_captions += b1mod.caption_chunks(
                    line_words[ln.id], starts[ln.id],
                    starts[ln.id] + durations[ln.id])
        b1_data = dict(shots=b1_shots, captions=b1_captions)

    timeline = dict(
        b1=b1_data, language=language,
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
        # bubbles
        for b in tl["bubbles"]:
            if b["shot_id"] != shot["shot_id"]:
                continue
            if not (b["start"] <= t <= b["end"]):
                continue
            alpha = min(1.0, (t - b["start"]) / 0.25,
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
            if alpha < 0.99:
                layer = textanim.fade(layer, round(alpha, 1))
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
