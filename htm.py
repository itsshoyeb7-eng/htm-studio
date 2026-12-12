#!/usr/bin/env python3
"""HTM — HalfTheMan family-drama automation tool (CLI).

  python3 htm.py build script.md --out episode.mp4 [--pack animated-family-drama]
  python3 htm.py build script.md --out scene15.mp4 --scene 15
  python3 htm.py parse script.md [--pack <id>]
  python3 htm.py packs                   # niche/template packs in the switcher
  python3 htm.py import-voice ~/workspace/half-the-man/part1
  python3 htm.py templates [--pack <id>]
  python3 htm.py doctor [--pack <id>]
  python3 htm.py serve [--port 8765]     # web dashboard (localhost)

--pack selects the niche/template pack (scene templates, characters,
expressions, text style, end card). Default: config template.pack,
else the built-in "Animated Family Drama" pack.

Script in -> finished 1920x1080 episode out: voice generation
(ElevenLabs API, local MOSS clone or Chatterbox fallback) OR an uploaded voice file
(--voice-file, one full-episode track synced to the script), whisper
word timings, smooth template scenes, facial expressions,
B1-style caption chunks + info cards, narration-beat slide animation. See README.md for the script format and configuration.
"""
import argparse
import json
import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from htm import b1_ai_art, packs, render, scenes, script_parse, voice, voice_upload  # noqa: E402

TOOL_DIR = os.path.dirname(os.path.abspath(__file__))


def _progress(stage, done, total, message):
    print(f"[{stage}] {done}/{total} {message}", flush=True)


def cmd_parse(args):
    pack = packs.get_pack(getattr(args, "pack", None),
                          cfg=voice.load_config())
    text = open(args.script).read()
    parsed = script_parse.parse_script(text, pack=pack)
    print(f"pack: {pack.id} ({pack.name} — {pack.niche})")
    lines = parsed["lines"]
    shots = sorted({l.shot_id for l in lines})
    words = sum(len(l.text.split()) for l in lines)
    print(f"title: {parsed['title']}")
    print(f"scenes: {len(parsed['scenes'])} {parsed['scenes']}")
    print(f"shots: {len(shots)}  lines: {len(lines)}  spoken words: {words}")
    for l in lines:
        emo = f" emo={l.emotions}" if l.emotions else ""
        print(f"  {l.id} scene {l.scene_no} shot {l.shot_id} "
              f"[{l.template}/{l.time_of_day}] {l.kind} {l.speaker}: "
              f"{l.text[:70]}{emo}")
    return 0


def cmd_build(args, progress=_progress, cfg_overrides=None):
    cfg = voice.load_config(args.config)
    pack = packs.get_pack(getattr(args, "pack", None), cfg=cfg)
    if getattr(args, "ratio", None):
        cfg["render"]["ratio"] = args.ratio
        # keep encode size in the same aspect as the chosen ratio
        w, h = cfg["render"].get("width", 1920), cfg["render"].get("height", 1080)
        if (args.ratio == "9:16") != (h > w):
            cfg["render"]["width"], cfg["render"]["height"] = (
                (1080, 1920) if args.ratio == "9:16" else (1920, 1080))
    # Text style precedence: pack defaults < config.json "text" section
    # (only if the user actually set it) < dashboard overrides.
    text_settings = dict(pack.text_style)
    if "text" in cfg.get("_from_file", []):
        text_settings.update(cfg.get("text") or {})
    # CLI subtitle flags (dashboard passes cfg_overrides instead)
    for attr, key in (("no_text", "enabled"), ("text_x", "x_pct"),
                      ("text_y", "y_pct"), ("text_color", "text_color"),
                      ("highlight_color", "spoken_color"),
                      ("font", "font"), ("font_size", "font_size")):
        val = getattr(args, attr, None)
        if val is not None and val is not False:
            text_settings[key] = False if attr == "no_text" else val
    if cfg_overrides:
        for section, vals in cfg_overrides.items():
            if section == "text":
                text_settings.update(vals)
            else:
                cfg.setdefault(section, {}).update(vals)
    text = open(args.script).read()
    parsed = script_parse.parse_script(text, pack=pack)
    lines = parsed["lines"]
    if not lines:
        raise SystemExit(
            "No lines found — check the script format "
            "(lines start with [NARRATION] / [DIALOGUE: Name] / "
            "[THOUGHT: Name], scenes with '## Scene 1 — kitchen')")
    if args.scene:
        wanted = {int(s) for s in str(args.scene).split(",")}
        lines = [l for l in lines if l.scene_no in wanted]
        if not lines:
            raise SystemExit(f"no lines found for scene(s) {wanted}")
    if getattr(args, "scene_art", None):
        cfg.setdefault("b1", {})["scene_art"] = args.scene_art
    if getattr(args, "transition", None):
        cfg.setdefault("render", {})["transition"] = args.transition
    for _flag in ("cards", "slide", "overlays"):
        if getattr(args, _flag, None):
            cfg.setdefault("render", {})[_flag] = True
    language = voice.resolve_language(
        cfg, getattr(args, "language", None),
        " ".join(l.text for l in lines))
    if getattr(pack, "renderer", "family") == "b1":
        warn = b1_ai_art.quota_warning(
            len(lines), b1_ai_art.resolve_mode(cfg))
        if warn:
            print(warn)
    report = dict(script=args.script, title=parsed["title"],
                  language=language,
                  pack=pack.id, pack_name=pack.name, niche=pack.niche,
                  ratio=cfg["render"].get("ratio", "16:9"),
                  scenes=sorted({l.scene_no for l in lines}),
                  lines=len(lines),
                  words=sum(len(l.text.split()) for l in lines),
                  stages={})
    t_all = time.time()

    t0 = time.time()
    uploaded = None
    paths = {}
    if getattr(args, "voice_file", None):
        # Add-my-voice: one uploaded track, aligned to the script.
        uploaded = voice_upload.prepare(lines, args.voice_file,
                                        progress=progress,
                                        language=language)
        vrep = dict(uploaded["stats"], total=len(lines), cached=0,
                    generated=0, regenerated=0, flagged=[])
        if vrep["match_ratio"] < 0.7:
            print(f"WARNING: uploaded voice word match is only "
                  f"{vrep['match_ratio']:.0%} — check it is this script")
    else:
        paths, vrep = voice.ensure_voice(
            lines, cfg, backend=args.voice, verify=not args.no_verify,
            progress=progress, language=language)
        if vrep["flagged"]:
            print(f"WARNING: {len(vrep['flagged'])} line(s) flagged after "
                  f"regeneration: {[f['line'] for f in vrep['flagged']]}")
    report["voice"] = vrep
    report["stages"]["voice_secs"] = round(time.time() - t0, 2)

    tl, trep = render.build_timeline(lines, paths, cfg,
                                     narrator=parsed["narrator"],
                                     progress=progress, pack=pack,
                                     text_settings=text_settings,
                                     uploaded=uploaded,
                                     language=language)
    report["stages"]["timings_secs"] = round(trep["timings_secs"], 2)
    if tl.get("b1"):
        report["scene_art"] = tl["b1"].get("art_stats")
    report["duration_secs"] = round(tl["total"], 2)
    report["shots"] = len(tl["shots"])
    report["transition"] = tl.get("transition")
    report["cards"] = len(tl.get("cards") or [])

    rrep = render.render_video(tl, args.out, cfg, jobs=args.jobs,
                               progress=progress)
    report["stages"]["render_secs"] = round(rrep["render_secs"], 2)
    report["render_fps"] = round(rrep["fps"], 1)
    report["output"] = args.out
    report["output_bytes"] = rrep["bytes"]
    report["total_secs"] = round(time.time() - t_all, 2)
    with open(args.out + ".report.json", "w") as f:
        json.dump(report, f, indent=1)
    print(json.dumps(report, indent=1))
    return report


def cmd_import_voice(args):
    rep = voice.import_voice(os.path.expanduser(args.dir))
    print(f"imported {rep['imported']} lines, skipped {rep['skipped']} "
          f"(already cached or missing), total {rep['total']}")
    return 0


def cmd_templates(args):
    from PIL import Image, ImageDraw, ImageFont
    pack = packs.get_pack(getattr(args, "pack", None),
                          cfg=voice.load_config())
    names = [n for n in pack.templates if n != "endcard"]
    cols, tw, th = 3, 640, 360
    rows = (len(names) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * (th + 34)), (30, 30, 36))
    d = ImageDraw.Draw(sheet)
    fnt = ImageFont.truetype(
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 24)
    # neutral expression heads so templates read as finished scenes
    neutral = dict(pack.expressions.get(
        "soft", pack.expressions["neutral"]))
    for i, name in enumerate(names):
        tpl = pack.templates[name]
        placed = scenes.resolve_cast(name, None,
                                    templates=pack.templates,
                                    characters=pack.characters)
        im, anchors = scenes.make_base(name, "evening", placed,
                                      templates=pack.templates,
                                      characters=pack.characters)
        for p in placed:
            from htm import rig
            ch = rig.character(p["name"], pack.characters)
            layer = rig.draw_head_layer(ch["rx"], ch["ry"], ch["hair"],
                                        ch["female"], neutral, 0.0, 0.0,
                                        bow=ch["bow"])
            size = ch["head_scale"]
            layer = layer.resize((size, size), Image.LANCZOS)
            hx, hy = anchors[p["name"]]["head"]
            im.paste(layer, (int(hx - size / 2), int(hy - size / 2)), layer)
        thumb = im.resize((tw, th), Image.LANCZOS)
        x, y = (i % cols) * tw, (i // cols) * (th + 34)
        sheet.paste(thumb, (x, y))
        d.text((x + 12, y + th + 5), f"{name} — {tpl.label}",
               font=fnt, fill=(255, 255, 255))
    default_sheet = ("templates-contact-sheet.png"
                     if pack.id == packs.DEFAULT_PACK_ID
                     else f"templates-contact-sheet-{pack.id}.png")
    out = args.out or os.path.join(TOOL_DIR, default_sheet)
    sheet.save(out)
    print(f"pack: {pack.id} ({pack.name} — {pack.niche})")
    print(f"wrote {out}")
    for name, tpl in pack.templates.items():
        print(f"  {name}: {tpl.label} — {tpl.description}; "
              f"slots={list(tpl.slots)} default_cast={tpl.default_cast}")
    return 0


def cmd_packs(args):
    for pack in packs.list_packs():
        mark = " (default)" if pack.id == packs.DEFAULT_PACK_ID else ""
        print(f"{pack.id}{mark}")
        print(f"  name: {pack.name}   niche: {pack.niche}")
        print(f"  {pack.description}")
        print(f"  templates: {list(pack.templates)}")
        print(f"  characters: {list(pack.characters)}")
        print(f"  source: {pack.source}")
    for err in packs.pack_errors():
        print(f"ERROR loading {err['file']}: {err['error']}")
    return 0


def cmd_doctor(args):
    cfg = voice.load_config(args.config)
    pack = packs.get_pack(getattr(args, "pack", None), cfg=cfg)
    if getattr(args, "ratio", None):
        cfg["render"]["ratio"] = args.ratio
        # keep encode size in the same aspect as the chosen ratio
        w, h = cfg["render"].get("width", 1920), cfg["render"].get("height", 1080)
        if (args.ratio == "9:16") != (h > w):
            cfg["render"]["width"], cfg["render"]["height"] = (
                (1080, 1920) if args.ratio == "9:16" else (1920, 1080))
    st = voice.config_status(cfg)
    print(json.dumps(st, indent=1))
    print(f"pack: {pack.id} ({pack.name} — {pack.niche})")
    print(f"packs available: {[p.id for p in packs.list_packs()]}")
    for err in packs.pack_errors():
        print(f"pack load error {err['file']}: {err['error']}")
    print(f"templates: {list(pack.templates)}")
    print(f"expressions: {sorted(pack.expressions)}")
    print(f"characters: {list(pack.characters)}")
    print(f"poses: {pack.poses}")
    return 0


def main():
    ap = argparse.ArgumentParser(prog="htm", description=__doc__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    b = sub.add_parser("build", help="script -> finished mp4")
    b.add_argument("script")
    b.add_argument("--out", required=True)
    b.add_argument("--scene", help="only these scene numbers, e.g. 15 or 14,15")
    b.add_argument("--voice", choices=["auto", "elevenlabs", "moss", "chatterbox"])
    b.add_argument("--language", choices=["auto", "en", "ja", "bn", "es"],
                   help="voice language: auto-detect, English, Japanese, "
                        "Bangla, Spanish (default: config voice.language, "
                        "else English). MOSS free clone: en/ja/es, no Bangla")
    b.add_argument("--no-verify", action="store_true")
    b.add_argument("--jobs", type=int, default=4)
    b.add_argument("--config")
    b.add_argument("--pack", help="niche/template pack id "
                                  "(see: htm.py packs)")
    b.add_argument("--ratio", choices=["16:9", "9:16"],
                   help="16:9 YouTube long or 9:16 Shorts/Reels "
                        "(true vertical composition)")
    b.add_argument("--no-text", action="store_true",
                   help="no narration subtitle text (bubbles still show)")
    b.add_argument("--text-x", type=float,
                   help="subtitle anchor x, %% of frame width (default 50)")
    b.add_argument("--text-y", type=float,
                   help="subtitle anchor y, %% of frame height (default 92.8)")
    b.add_argument("--text-color", help="subtitle colour #rrggbb")
    b.add_argument("--highlight-color",
                   help="caption accent colour #rrggbb (legacy; captions have no rule)")
    b.add_argument("--font", help="subtitle font id (dejavu, liberation, "
                                  "noto, serif, mono)")
    b.add_argument("--font-size", type=int, help="subtitle font size")
    b.add_argument("--voice-file",
                   help="uploaded voice file (one full-episode track) "
                        "instead of generated voice")
    b.add_argument("--transition", choices=["slide", "fade", "cut"],
                   help="Family Drama shot transition (default cut = "
                        "original hard cuts)")
    b.add_argument("--cards", action="store_true",
                   help="opt-in: info cards at narration beats "
                        "(off by default, original style)")
    b.add_argument("--slide", action="store_true",
                   help="opt-in: slide repositioning by narration "
                        "(off by default)")
    b.add_argument("--overlays", action="store_true",
                   help="opt-in: symbolic overlay icons (off by default)")
    b.add_argument("--scene-art", choices=["ai", "library", "auto"],
                   help="B1 scene art: ai = free Cloudflare FLUX scenes "
                        "per line (key in config.json cloudflare.*), "
                        "library = bundled 72 scenes (offline), auto = "
                        "AI when key configured, library fallback "
                        "(default: config b1.scene_art, else auto)")

    p = sub.add_parser("parse", help="dry-run parse report")
    p.add_argument("script")
    p.add_argument("--pack", help="niche/template pack id")

    sub.add_parser("packs", help="list niche/template packs")

    iv = sub.add_parser("import-voice", help="seed voice cache from a build folder")
    iv.add_argument("dir")

    tp = sub.add_parser("templates", help="render template contact sheet")
    tp.add_argument("--out")
    tp.add_argument("--pack", help="niche/template pack id")

    dc = sub.add_parser("doctor", help="config/backend status (no secrets)")
    dc.add_argument("--config")
    dc.add_argument("--pack", help="niche/template pack id")

    sv = sub.add_parser("serve", help="web dashboard (localhost)")
    sv.add_argument("--port", type=int, default=8765)
    sv.add_argument("--host", default="127.0.0.1")

    args = ap.parse_args()
    try:
        return _dispatch(args)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


def _dispatch(args):
    if args.cmd == "build":
        cmd_build(args)
    elif args.cmd == "parse":
        return cmd_parse(args)
    elif args.cmd == "packs":
        return cmd_packs(args)
    elif args.cmd == "import-voice":
        return cmd_import_voice(args)
    elif args.cmd == "templates":
        return cmd_templates(args)
    elif args.cmd == "doctor":
        return cmd_doctor(args)
    elif args.cmd == "serve":
        from htm import dashboard
        dashboard.serve(args.host, args.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
