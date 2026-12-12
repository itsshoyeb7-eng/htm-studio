"""Local web dashboard for the HTM tool — front-end to the same backend.

Top of the page is the niche/template switcher: pick a template pack
(e.g. "Animated Family Drama"), paste any script, select a voice,
press Generate — the video is made in that pack's template.

    python3 htm.py serve            # http://127.0.0.1:8765

Single page, localhost only, no accounts. Exposes the real backend:
script input, voice backend + config status (booleans only, never
secrets), voice-cache status, scene templates, characters/poses,
expression presets, text-animation settings, render settings, Generate,
live per-stage progress, video preview and download. The only external
call the whole tool ever makes is the ElevenLabs API when that backend
is chosen and configured.
"""
import json
import os
import subprocess
import threading
import time
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

from . import b1_ai_art, fonts, packs, script_parse, voice, voice_upload

TOOL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
JOBS_DIR = os.path.join(TOOL_DIR, "jobs")
_jobs = {}
_jobs_lock = threading.Lock()

# The preloaded script comes from the selected pack
# (packs.FAMILY_DRAMA_SAMPLE for the built-in pack).
SAMPLE_SCRIPT = packs.FAMILY_DRAMA_SAMPLE


def _load_cli():
    """Load htm.py (CLI) as a module — distinct from the htm package."""
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "htm_cli", os.path.join(TOOL_DIR, "htm.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _save_ref_voice(info):
    """Store an uploaded voice sample as the local clone reference.

    The free MOSS/Chatterbox clones need a short sample of the voice
    to copy. It lives only as ref.wav in the tool folder on this
    machine (git-ignored, never committed or uploaded anywhere).
    Only the first 30 seconds are kept — that is all a clone needs,
    so a full-episode voice file works as the sample too.
    """
    src = info["path"]
    dest = os.path.join(TOOL_DIR, "ref.wav")
    tmp = dest + ".tmp.wav"
    r = subprocess.run(
        ["ffmpeg", "-y", "-v", "error", "-i", src, "-t", "30",
         "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", tmp],
        capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(tmp):
        raise ValueError("could not read that voice sample — "
                         "try an mp3 or wav file")
    os.replace(tmp, dest)
    return dict(filename=info["filename"],
                duration_secs=min(info["duration_secs"], 30),
                ref_ready=True)


def api_info(pack_id=None):
    cfg = voice.load_config()
    pack = packs.get_pack(pack_id, cfg=cfg)
    detail = pack.detail()
    return dict(
        packs=[p.summary() for p in packs.list_packs()],
        pack=detail,
        pack_errors=packs.pack_errors(),
        status=voice.config_status(cfg),
        defaults=dict(render=cfg["render"],
                      text=(cfg["text"] if "text" in cfg.get("_from_file", [])
                            else detail["text_style"]),
                      backend=cfg["voice"].get("backend", "auto")),
        font_choices=[dict(id=i, label=l)
                      for i, l in fonts.font_choices()],
        # selected pack's parts (reference panels)
        templates=detail["templates"],
        characters=detail["characters"],
        poses=detail["poses"],
        expressions=detail["expressions"],
        sample_script=detail["sample_script"],
    )


def analyze(script_text, backend_req=None, pack_id=None,
            voice_mode=None, language=None, scene_art=None):
    cfg = voice.load_config()
    pack = packs.get_pack(pack_id, cfg=cfg)
    parsed = script_parse.parse_script(script_text, pack=pack)
    lines = parsed["lines"]
    words = sum(len(l.text.split()) for l in lines)
    warning = None
    if not lines or not words:
        warning = ("No lines found — check the script format "
                   "(lines start with [NARRATION] / [DIALOGUE: Name] / "
                   "[THOUGHT: Name])")
    est_secs = round(words / 3.7 + len(lines) * 0.35, 1)
    art_mode = b1_ai_art.resolve_mode(cfg, scene_art)
    art_warning = (b1_ai_art.quota_warning(len(lines), art_mode)
                   if getattr(pack, "renderer", "family") == "b1"
                   else None)
    if voice_mode == "upload":
        return dict(pack=pack.id, pack_name=pack.name,
                    title=parsed["title"], scenes=parsed["scenes"],
                    lines=len(lines), words=words,
                    est_duration_secs=est_secs,
                    shots=len({l.shot_id for l in lines}),
                    backend="uploaded", voice_cached=len(lines),
                    voice_to_generate=0, warning=warning,
                    scene_art=art_mode, art_warning=art_warning)
    try:
        lang = voice.resolve_language(
            cfg, language, " ".join(l.text for l in lines))
        backend = voice.resolve_backend(cfg, backend_req, lang)
        voice.check_language_support(backend, lang)
    except RuntimeError as e:
        return dict(error=str(e), lines=len(lines))
    vid = voice.voice_id_for(cfg, backend)
    cached = 0
    for ln in lines:
        wav, _ = voice.cache_paths(
            voice.cache_key(backend, vid, ln.text, lang))
        if os.path.exists(wav):
            cached += 1
    return dict(pack=pack.id, pack_name=pack.name,
                title=parsed["title"], scenes=parsed["scenes"],
                lines=len(lines), words=words,
                est_duration_secs=est_secs,
                shots=len({l.shot_id for l in lines}),
                backend=backend, voice_cached=cached,
                voice_to_generate=len(lines) - cached, warning=warning,
                scene_art=art_mode, art_warning=art_warning)


def _run_job(job_id, payload):
    job = _jobs[job_id]

    def progress(stage, done, total, message):
        with _jobs_lock:
            job["stages"][stage] = dict(done=done, total=total)
            job["log"].append(f"[{stage}] {message}")
            job["log"] = job["log"][-80:]

    try:
        os.makedirs(os.path.join(JOBS_DIR, job_id), exist_ok=True)
        script_path = os.path.join(JOBS_DIR, job_id, "script.md")
        out_path = os.path.join(JOBS_DIR, job_id, "episode.mp4")
        with open(script_path, "w") as f:
            f.write(payload["script"])
        cli = _load_cli()
        args = SimpleNamespace(
            script=script_path, out=out_path,
            scene=payload.get("scene") or None,
            voice=payload.get("backend") or None,
            language=payload.get("language") or None,
            pack=payload.get("pack") or None,
            ratio=payload.get("ratio") or None,
            voice_file=(voice_upload.upload_path(
                payload.get("voice_upload_id"))
                if payload.get("voice_mode") == "upload" else None),
            no_verify=bool(payload.get("no_verify")),
            scene_art=payload.get("scene_art") or None,
            jobs=int(payload.get("jobs") or 4), config=None)
        overrides = {}
        if payload.get("text"):
            overrides["text"] = payload["text"]
        if payload.get("render"):
            overrides["render"] = payload["render"]
        report = cli.cmd_build(args, progress=progress,
                               cfg_overrides=overrides or None)
        with _jobs_lock:
            job["status"] = "done"
            job["report"] = report
            job["output_url"] = f"/output/{job_id}/episode.mp4"
    except Exception as e:
        with _jobs_lock:
            job["status"] = "error"
            job["error"] = f"{type(e).__name__}: {e}"
            job["log"].append(f"ERROR: {e}")


def _save_cloudflare(payload):
    """Save Cloudflare Account ID + API token to local config.json.

    The token is written only to the git-ignored config.json on this
    machine and never echoed back — the response is booleans only.
    Empty fields keep the existing value (so re-saving the account
    ID does not wipe a saved token)."""
    path = os.path.join(TOOL_DIR, "config.json")
    cfg = {}
    if os.path.exists(path):
        with open(path) as f:
            cfg = json.load(f)
    cf = dict(cfg.get("cloudflare") or {})
    account = str(payload.get("account_id") or "").strip()
    token = str(payload.get("api_token") or "").strip()
    if account:
        cf["account_id"] = account
    if token:
        cf["api_token"] = token
    cfg["cloudflare"] = cf
    if payload.get("scene_art") in b1_ai_art.MODES:
        b1cfg = dict(cfg.get("b1") or {})
        b1cfg["scene_art"] = payload["scene_art"]
        cfg["b1"] = b1cfg
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=1)
    os.replace(tmp, path)
    status = voice.config_status(voice.load_config())
    return dict(cloudflare=status["cloudflare"],
                b1_scene_art=status["b1_scene_art"])


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed_url = urlparse(self.path)
        path = parsed_url.path
        query = parse_qs(parsed_url.query)
        pack_id = (query.get("pack") or [None])[0]
        if path == "/":
            return self._send(200, PAGE_HTML, "text/html; charset=utf-8")
        if path == "/api/info":
            try:
                return self._send(200, api_info(pack_id))
            except ValueError as e:
                return self._send(400, dict(error=str(e)))
        if path == "/templates.png":
            try:
                sheet = self._contact_sheet(pack_id)
            except ValueError as e:
                return self._send(400, dict(error=str(e)))
            return self._serve_file(sheet, "image/png")
        if path.startswith("/api/job/"):
            job = _jobs.get(path.split("/")[-1])
            if not job:
                return self._send(404, dict(error="unknown job"))
            with _jobs_lock:
                return self._send(200, json.loads(json.dumps(job)))
        if path.startswith("/output/"):
            parts = path.split("/")
            fpath = os.path.join(JOBS_DIR, parts[2], parts[3])
            if os.path.exists(fpath):
                return self._serve_file(fpath, "video/mp4")
            return self._send(404, dict(error="not found"))
        return self._send(404, dict(error="not found"))

    def do_POST(self):
        path = urlparse(self.path).path
        length = int(self.headers.get("Content-Length") or 0)
        if path in ("/api/upload-voice", "/api/upload-ref-voice"):
            if length > voice_upload.MAX_UPLOAD_BYTES:
                return self._send(400, dict(
                    error="voice file too large (max 300 MB)"))
            data = self.rfile.read(length) if length else b""
            try:
                info = voice_upload.save_upload(
                    data, self.headers.get("X-Filename") or "voice.mp3")
                if path == "/api/upload-ref-voice":
                    info = _save_ref_voice(info)
            except ValueError as e:
                return self._send(400, dict(error=str(e)))
            info.pop("path", None)
            return self._send(200, info)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except Exception:
            return self._send(400, dict(error="bad json"))
        if path == "/api/analyze":
            try:
                return self._send(200, analyze(payload.get("script", ""),
                                               payload.get("backend"),
                                               payload.get("pack"),
                                               payload.get("voice_mode"),
                                               payload.get("language"),
                                               payload.get("scene_art")))
            except ValueError as e:
                return self._send(400, dict(error=str(e)))
        if path == "/api/save-cloudflare":
            try:
                return self._send(200, _save_cloudflare(payload))
            except Exception as e:
                return self._send(400, dict(error=str(e)))
        if path == "/api/generate":
            try:
                _pack = packs.get_pack(payload.get("pack"),
                                       cfg=voice.load_config())
                _parsed = script_parse.parse_script(
                    payload.get("script", ""), pack=_pack)
                if not _parsed["lines"]:
                    raise ValueError(
                        "No lines found — check the script format "
                        "(lines start with [NARRATION] / "
                        "[DIALOGUE: Name] / [THOUGHT: Name])")
                if payload.get("voice_mode") == "upload" and not \
                        voice_upload.upload_path(
                            payload.get("voice_upload_id")):
                    raise ValueError(
                        "Add-my-voice is selected but no voice file "
                        "was uploaded yet")
            except ValueError as e:
                return self._send(400, dict(error=str(e)))
            job_id = uuid.uuid4().hex[:10]
            with _jobs_lock:
                _jobs[job_id] = dict(id=job_id, status="running",
                                     stages={}, log=[], report=None,
                                     error=None, output_url=None,
                                     started=time.time())
            threading.Thread(target=_run_job, args=(job_id, payload),
                             daemon=True).start()
            return self._send(200, dict(job_id=job_id))
        return self._send(404, dict(error="not found"))

    def _contact_sheet(self, pack_id=None):
        pack = packs.get_pack(pack_id, cfg=voice.load_config())
        name = ("templates-contact-sheet.png"
                if pack.id == packs.DEFAULT_PACK_ID
                else f"templates-contact-sheet-{pack.id}.png")
        out = os.path.join(TOOL_DIR, name)
        if not os.path.exists(out):
            _load_cli().cmd_templates(SimpleNamespace(out=out,
                                                      pack=pack.id))
        return out

    def _serve_file(self, path, ctype):
        size = os.path.getsize(path)
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        if rng and rng.startswith("bytes="):
            a, _, b = rng[6:].partition("-")
            start = int(a) if a else 0
            end = int(b) if b else size - 1
            end = min(end, size - 1)
            self.send_response(206)
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        else:
            self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            remaining = end - start + 1
            while remaining > 0:
                chunk = f.read(min(1 << 20, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)


def serve(host="127.0.0.1", port=8765):
    os.makedirs(JOBS_DIR, exist_ok=True)
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"HTM dashboard: http://{host}:{port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


PAGE_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<title>HTM Studio — Family Drama Video Tool</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
:root{--bg:#14161c;--panel:#1e212b;--panel2:#262b38;--ink:#e8eaf2;--mut:#9aa3b8;
--acc:#ffb020;--acc2:#ff7847;--ok:#3ecf8e;--bad:#ff5c5c;--line:#333a4d}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:15px/1.5 system-ui,Segoe UI,Roboto,sans-serif}
header{display:flex;align-items:center;gap:16px;padding:10px 22px;
background:linear-gradient(90deg,#1b1e28,#232838);border-bottom:1px solid var(--line)}
header h1{font-size:20px;margin:0}header .sub{color:var(--mut);font-size:13px}
.badges{margin-left:auto;display:flex;gap:8px;flex-wrap:wrap}
.badge{padding:4px 10px;border-radius:999px;background:var(--panel2);
border:1px solid var(--line);font-size:12.5px}
.badge b{color:var(--ok)}.badge .off{color:var(--bad)}
main{display:grid;grid-template-columns:minmax(480px,1.15fr) 1fr;gap:12px;
padding:12px 22px;max-width:1680px;margin:0 auto}
@media(max-width:1000px){main{grid-template-columns:1fr}}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;
padding:12px 16px;margin-bottom:12px}
.card h2{margin:0 0 8px;font-size:15px;letter-spacing:.04em;text-transform:uppercase;
color:var(--acc)}
textarea{width:100%;height:212px;background:#12141a;color:var(--ink);
border:1px solid var(--line);border-radius:10px;padding:12px;
font:13.5px/1.55 ui-monospace,Consolas,monospace;resize:vertical}
label{display:block;font-size:13px;color:var(--mut);margin:8px 0 4px}
select,input[type=text],input[type=number],input[type=password]{background:#12141a;color:var(--ink);
border:1px solid var(--line);border-radius:8px;padding:7px 9px;font-size:14px}
.row{display:flex;gap:14px;flex-wrap:wrap}.row>div{flex:1;min-width:130px}
.radio{display:flex;gap:8px;flex-wrap:wrap}
.radio label{display:flex;align-items:center;gap:6px;background:var(--panel2);
border:1px solid var(--line);border-radius:10px;padding:7px 11px;cursor:pointer;
color:var(--ink);margin:0;font-size:14px}
.radio input{accent-color:var(--acc)}
.radio label small{color:var(--mut)}
input[type=file]{background:#12141a;color:var(--ink);border:1px dashed var(--line);
border-radius:10px;padding:9px;width:100%;font-size:14px}
button.gen{width:100%;margin-top:12px;padding:13px;border:0;border-radius:12px;
background:linear-gradient(90deg,var(--acc),var(--acc2));color:#1a1206;
font-size:17px;font-weight:700;cursor:pointer}
button.gen:disabled{opacity:.45;cursor:wait}
a.dl{display:inline-block;margin-top:10px;padding:10px 18px;border-radius:10px;
background:var(--ok);color:#06251a;font-weight:700;text-decoration:none}
.bar{height:10px;background:#12141a;border-radius:6px;overflow:hidden;margin:4px 0 10px}
.bar>div{height:100%;width:0;background:linear-gradient(90deg,var(--acc),var(--acc2));
transition:width .4s}
.stage{display:flex;justify-content:space-between;font-size:13px;color:var(--mut)}
#log{background:#0e1015;border:1px solid var(--line);border-radius:10px;
padding:10px 12px;height:118px;overflow:auto;font:12.5px ui-monospace,monospace;
color:#c8d2e8;white-space:pre-wrap}
video{width:100%;border-radius:12px;background:#000;aspect-ratio:16/9}
video.vert{aspect-ratio:9/16;max-height:640px;width:auto;margin:0 auto;display:block}
.chips{display:flex;flex-wrap:wrap;gap:6px}
.chip{background:var(--panel2);border:1px solid var(--line);border-radius:999px;
padding:3px 10px;font-size:12.5px;color:#cfd6ea}
.tpl{display:grid;grid-template-columns:1fr 1fr;gap:6px 14px;font-size:13px}
.tpl b{color:var(--ink)}.tpl span{color:var(--mut)}
img.sheet{width:100%;border-radius:10px;border:1px solid var(--line)}
.hint{color:var(--mut);font-size:12.5px;margin-top:6px}
.packs{display:grid;grid-template-columns:repeat(auto-fill,minmax(320px,1fr));gap:10px}
.tplrow{display:flex;gap:20px;align-items:flex-start;flex-wrap:wrap}
.tplrow .tplmain{flex:1;min-width:300px}
.tplrow .tplratio{flex:0 0 auto}
.tplrow .tplratio label{margin-top:0}
.pack{border:2px solid var(--line);border-radius:12px;padding:9px 12px;
background:var(--panel2);cursor:pointer;text-align:left;color:var(--ink);
font:inherit;width:100%}
.pack:hover{border-color:#4a5570}
.pack.sel{border-color:var(--acc);
background:linear-gradient(180deg,#2c2a20,#262b38);
box-shadow:0 0 0 1px var(--acc) inset}
.pack .niche{font-size:11.5px;letter-spacing:.09em;text-transform:uppercase;
color:var(--acc);font-weight:700}
.pack .pname{font-size:17px;font-weight:700;margin:2px 0 4px}
.pack .pdesc{font-size:12.5px;color:var(--mut)}
.pack .selmark{float:right;color:var(--acc);font-weight:700;font-size:13px}
details.adv summary{cursor:pointer;font-size:15px;letter-spacing:.04em;
text-transform:uppercase;color:var(--mut);font-weight:700;list-style:none}
details.adv summary::-webkit-details-marker{display:none}
details.adv summary::before{content:"▸ ";color:var(--acc)}
details.adv[open] summary::before{content:"▾ "}
details.adv .advbody{margin-top:14px}
details.adv h3{margin:18px 0 8px;font-size:13px;letter-spacing:.04em;
text-transform:uppercase;color:var(--acc)}
#analyze{font-size:13.5px;color:#cfd6ea;margin-top:8px}
#analyze.warn{color:#ffb3b3;background:#3a1f24;border:1px solid var(--bad);
border-radius:10px;padding:10px 12px;font-weight:600}
button.gen:disabled{cursor:not-allowed}
.subrow{display:flex;gap:14px;align-items:flex-start;margin-top:8px}
.subgrid{flex:1;min-width:0;display:grid;grid-template-columns:1fr 1fr;
gap:0 14px}
.subgrid label{margin-top:6px}
.subgrid select{width:100%}
@media(max-width:640px){.subrow{flex-direction:column}}
#subpreview{position:relative;width:250px;flex:0 0 auto;aspect-ratio:16/9;
border-radius:10px;border:1px solid var(--line);overflow:hidden;
cursor:crosshair;touch-action:none;
background:linear-gradient(180deg,#7ec8e3 0%,#bfe3f2 55%,#8a6f4d 56%,#6e573c 100%)}
#subpreview.vert{width:118px;aspect-ratio:9/16}
#subtext{position:absolute;transform:translate(-50%,-50%);white-space:nowrap;
font-weight:800;color:#25231f;background:rgba(255,250,238,.88);
padding:5px 12px 9px;border-radius:12px;box-shadow:0 4px 14px rgba(54,42,28,.25);
cursor:grab;user-select:none;touch-action:none}
#subhl{display:block;height:4px;border-radius:3px;background:#ec4338;
margin:3px 12% 0}
#subtext:active{cursor:grabbing}
input[type=color]{width:52px;height:38px;border:1px solid var(--line);
border-radius:8px;background:#12141a;padding:2px;cursor:pointer}
input[type=range]{width:100%;accent-color:var(--acc)}
</style></head><body>
<header>
  <div><h1>HTM Studio</h1>
  <div class="sub" id="packsub">Script in, finished episode out</div></div>
</header>
<main>
<section>
  <div class="card"><h2>Niche / Template</h2>
    <div class="tplrow"><div class="tplmain">
    <div class="packs" id="packs"></div>
    <div class="hint" id="packhint"></div>
    </div><div class="tplratio">
    <label>Ratio</label>
    <div class="radio" id="ratio">
      <label><input type="radio" name="ratio" value="16:9" checked>
        <span><b>16:9</b><br><small>YouTube long</small></span></label>
      <label><input type="radio" name="ratio" value="9:16">
        <span><b>9:16</b><br><small>Shorts / Reels</small></span></label>
    </div>
    </div></div>
  </div>
  <div class="card"><h2>1 · Script</h2>
    <textarea id="script" spellcheck="false"></textarea>
    <div id="analyze"></div>
  </div>
  <div class="card"><h2>2 · Voice</h2>
    <div class="radio" id="voicemode">
      <label><input type="radio" name="vm" value="auto" checked>
        <span><b>Auto voice</b><br><small>tool generates it</small></span></label>
      <label><input type="radio" name="vm" value="upload">
        <span><b>Add my voice</b><br><small>upload an audio file</small></span></label>
    </div>
    <div id="autovoice" style="margin-top:12px">
      <div class="radio" id="backend">
        <label><input type="radio" name="be" value="auto" checked> Auto</label>
        <label><input type="radio" name="be" value="elevenlabs"> ElevenLabs (fast)</label>
        <label><input type="radio" name="be" value="moss"> MOSS clone (free)</label>
        <label><input type="radio" name="be" value="chatterbox"> Chatterbox (slow fallback)</label>
      </div>
      <div style="margin-top:10px"><label>Voice language</label>
      <div class="radio" id="language">
        <label><input type="radio" name="lang" value="en" checked> English</label>
        <label><input type="radio" name="lang" value="ja"> Japanese</label>
        <label><input type="radio" name="lang" value="bn"> Bangla</label>
        <label><input type="radio" name="lang" value="es"> Spanish</label>
        <label><input type="radio" name="lang" value="auto"> Auto-detect</label>
      </div>
      <div class="hint">Free MOSS clone speaks English, Japanese and
        Spanish — not Bangla (Bangla needs ElevenLabs or Add-my-voice).
        Language also drives subtitle font + voice checking.</div></div>
      <div class="hint" id="voicehint"></div>
      <div style="margin-top:12px">
        <label for="reffile">Your voice sample — optional, to clone
          your own voice (Auto voice already works with the built-in
          voice; upload 10–30 seconds of your speech to replace it —
          a full voice file works too, only the first 30 seconds are
          kept)</label>
        <input type="file" id="reffile"
               accept="audio/*,.mp3,.wav,.m4a,.aac,.ogg,.opus,.flac,.webm">
        <div class="hint" id="refhint"></div>
      </div>
    </div>
    <div id="uploadvoice" style="margin-top:12px" hidden>
      <label for="voicefile">Your voice file — one full-episode audio
        (mp3, wav, m4a, ogg, flac)</label>
      <input type="file" id="voicefile"
             accept="audio/*,.mp3,.wav,.m4a,.aac,.ogg,.opus,.flac,.webm">
      <div class="hint" id="uploadhint">Generate the voice anywhere
        (e.g. ElevenLabs), upload it here, paste the script above —
        scenes, mouth and text sync to your voice.</div>
    </div>
    <div id="b1art" style="margin-top:14px" hidden>
      <label style="color:var(--ink);font-size:14px;margin-top:0">
        <b>B1 scene art</b> — ছবি কোথা থেকে আসবে</label>
      <div class="radio" id="sceneart">
        <label><input type="radio" name="sceneart" value="auto" checked>
          <span><b>Auto</b><br><small>AI first, library fallback</small></span></label>
        <label><input type="radio" name="sceneart" value="ai">
          <span><b>AI generate</b><br><small>free key, any script</small></span></label>
        <label><input type="radio" name="sceneart" value="library">
          <span><b>Library</b><br><small>72 scenes, offline</small></span></label>
      </div>
      <div class="hint" id="arthint"></div>
    </div>
    <button class="gen" id="gen">▶ Generate video</button>
  </div>
  <details class="card adv" id="advanced">
    <summary>Advanced — backend options</summary>
    <div class="advbody">
      <div class="badges" id="badges" style="margin:0 0 6px"></div>
      <h3>Text animation &amp; render</h3>
      <div class="row">
        <div><label>Words per caption chunk</label><input type="number" id="wpp" value="7" min="3" max="14"></div>
        <div><label>Shot transition</label>
          <select id="transition"><option value="cut">Hard cut (original)</option>
          <option value="slide">Slide (smooth)</option>
          <option value="fade">Fade</option></select></div>
      </div>
      <div class="row">
        <div><label>Quality</label>
          <select id="quality"><option value="full">Full HD</option>
          <option value="hd">HD (smaller file)</option></select></div>
        <div><label>FPS</label><input type="number" id="fps" value="30" min="12" max="60"></div>
        <div><label>Quality (CRF, lower=better)</label><input type="number" id="crf" value="18" min="12" max="32"></div>
        <div><label>Only scenes (blank = all)</label><input type="text" id="scene" placeholder="e.g. 15"></div>
      </div>
      <label><input type="checkbox" id="noverify"> Skip whisper verification of new voice lines</label>
      <div class="hint" style="margin-top:8px">Family Drama original style is the default (stills + push-in, bubbles, expressions). These extras are opt-in:</div>
      <label><input type="checkbox" id="optcards"> Info cards at narration beats</label>
      <label><input type="checkbox" id="optslide"> Slide repositioning by narration</label>
      <label><input type="checkbox" id="optoverlays"> Symbolic overlay icons</label>
      <label><input type="checkbox" id="optbubbles"> Dialogue/thought bubbles (off = subtitles only)</label>
      <h3>B1 AI scene art — free Cloudflare key</h3>
      <div class="hint">ফ্রি key পেতে: <b>dash.cloudflare.com</b> →
        <b>AI</b> → <b>Workers AI</b> → <b>Use REST API</b> →
        <b>Create token</b> (Workers AI Read + Edit)। Account ID আর
        token এখানে বসিয়ে Save চাপ — key শুধু তোর PC-তেই থাকবে,
        চ্যাটে পাঠাবি না। প্রতিদিন ~১৭০টা AI ছবি ফ্রি।</div>
      <div class="row">
        <div><label>Cloudflare Account ID</label>
          <input type="text" id="cfaccount" autocomplete="off"
                 placeholder="paste Account ID" style="width:100%"></div>
        <div><label>Cloudflare API token</label>
          <input type="password" id="cftoken" autocomplete="off"
                 placeholder="paste API token" style="width:100%"></div>
      </div>
      <button id="cfsave" style="margin-top:10px;padding:9px 18px;border:0;
        border-radius:10px;background:var(--panel2);color:var(--ink);
        border:1px solid var(--line);font-weight:700;cursor:pointer">
        Save key on this PC</button>
      <div class="hint" id="cfhint"></div>
      <h3>Script format</h3>
      <div class="hint">Format: <code>### Scene 15 — Title (evening, dining room)</code>,
      <code>[NARRATION]</code> / <code>[DIALOGUE: Daniel]</code> / <code>[THOUGHT: Sarah]</code>,
      emotion tags <code>{guilty}</code> <code>{Mia:tearful}</code>,
      <code>[CAST: mia:seated-table daniel:standing-phone]</code>,
      <code>[SHOT: hallway]</code> for a new shot mid-scene.</div>
      <h3>Scene templates in this pack</h3>
      <img class="sheet" src="/templates.png" alt="scene templates">
      <div class="tpl" id="templates" style="margin-top:10px"></div>
      <h3>Characters · poses · expressions</h3>
      <label>Characters</label><div class="chips" id="chars"></div>
      <label>Poses (use in [CAST: name:pose])</label><div class="chips" id="poses"></div>
      <label>Expression presets (use as {emotion} or {Name:emotion})</label>
      <div class="chips" id="exprs"></div>
    </div>
  </details>
</section>
<section>
  <div class="card"><h2>Progress</h2>
    <div id="stages"></div>
    <div id="log">Idle. Pick a template, paste a script, press Generate.</div>
  </div>
  <div class="card"><h2>Preview</h2>
    <video id="player" controls preload="metadata"></video>
    <div id="dl"></div>
    <div class="hint" id="report"></div>
  </div>
  <div class="card"><h2>Subtitle text</h2>
    <label style="color:var(--ink);font-size:14px;margin-top:0">
      <input type="checkbox" id="subenabled" checked>
      <b>Subtitle</b> — small italic white text, soft shadow, no background, no rule (reference style)
      <span class="hint">(off = no narration text; bubbles still
      show)</span></label>
    <div id="subcontrols"><div class="subrow">
      <div>
        <div id="subpreview"><div id="subtext">She missed this.<span id="subhl"></span></div></div>
        <div class="hint" id="subpos" style="max-width:250px"></div>
      </div>
      <div class="subgrid">
        <div><label>Text colour</label>
          <input type="color" id="textcolor" value="#ffffff"></div>
        <div><label>Accent colour</label>
          <input type="color" id="hlcolor" value="#ec4338"></div>
        <div><label>Font</label><select id="subfont"></select></div>
        <div><label>Size <span id="subsizeval"></span></label>
          <input type="range" id="subsize" min="24" max="96" value="36"></div>
      </div>
    </div></div>
  </div>
</section>
</main>
<script>
const $=id=>document.getElementById(id);
let INFO=null, pollTimer=null, currentPack=null, prevSample=null;
let voiceUploadId=null, voiceUploadName=null;
let scriptOk=false, jobRunning=false;
let subX=50, subY=91.5;
function hex(c){ if(!c) return '#ffffff'; if(typeof c==='string') return c;
  return '#'+c.map(v=>Math.round(v).toString(16).padStart(2,'0')).join(''); }
function subState(){ return {enabled:$('subenabled').checked,
  x_pct:Math.round(subX*10)/10, y_pct:Math.round(subY*10)/10,
  text_color:$('textcolor').value, spoken_color:$('hlcolor').value,
  font:$('subfont').value||'fredoka', font_size:+$('subsize').value,
  words_per_phrase:+$('wpp').value}; }
function drawSubPreview(){
  const pv=$('subpreview'), tx=$('subtext');
  pv.classList.toggle('vert', ratio()==='9:16');
  tx.style.left=subX+'%'; tx.style.top=subY+'%';
  tx.style.color=$('textcolor').value;
  $('subhl').style.display='none';  // no caption rule (Shoyeb)
  const pw=pv.clientWidth||250;
  tx.style.fontSize=Math.min(20,Math.max(9,
    $('subsize').value*pw/(ratio()==='9:16'?1080:1920)*1.8))+'px';
  tx.style.fontFamily={fredoka:"'Fredoka','Arial Rounded MT Bold',Arial,sans-serif",
    dejavu:"'DejaVu Sans',Arial,sans-serif",
    liberation:"Arial,'Liberation Sans',sans-serif",
    noto:"'Segoe UI','Noto Sans',sans-serif",
    serif:"Georgia,'DejaVu Serif',serif",
    mono:"Consolas,'DejaVu Sans Mono',monospace"}[$('subfont').value]||'sans-serif';
  $('subsizeval').textContent='('+$('subsize').value+')';
  $('subpos').textContent='Position: '+Math.round(subX)+'% across, '+
    Math.round(subY)+'% down — drag the text to move it.';
  $('subcontrols').style.opacity=$('subenabled').checked?'1':'0.45';
}
(function(){ const pv=$('subpreview'); let drag=false;
  function move(e){ const r=pv.getBoundingClientRect();
    subX=Math.min(98,Math.max(2,(e.clientX-r.left)/r.width*100));
    subY=Math.min(98,Math.max(2,(e.clientY-r.top)/r.height*100));
    drawSubPreview(); }
  pv.addEventListener('pointerdown',e=>{drag=true;
    pv.setPointerCapture(e.pointerId); move(e);});
  pv.addEventListener('pointermove',e=>{if(drag) move(e);});
  pv.addEventListener('pointerup',()=>drag=false);
})();
['subenabled','textcolor','hlcolor','subfont','subsize'].forEach(id=>
  $(id).addEventListener('input',drawSubPreview));
document.querySelectorAll('input[name=ratio]').forEach(el=>
  el.addEventListener('change',drawSubPreview));
async function loadInfo(packId){
  const url='/api/info'+(packId?('?pack='+encodeURIComponent(packId)):'');
  INFO=await (await fetch(url)).json();
  currentPack=INFO.pack.id;
  $('packsub').textContent=INFO.pack.niche+' · '+INFO.pack.name+
    ' — script in, finished episode out';
  $('packs').innerHTML=INFO.packs.map(p=>
    `<button class="pack${p.id===currentPack?' sel':''}" data-pack="${p.id}">`+
    (p.id===currentPack?'<span class="selmark">✓ selected</span>':'')+
    `<div class="niche">${p.niche}</div><div class="pname">${p.name}</div>`+
    `<div class="pdesc">${p.description||''}</div></button>`).join('');
  document.querySelectorAll('.pack').forEach(el=>
    el.addEventListener('click',()=>selectPack(el.dataset.pack)));
  $('packhint').textContent=
    'Pick a template, paste any script, select a voice, press Generate — '+
    'the video is made in this template.'+
    (INFO.pack_errors&&INFO.pack_errors.length
      ? ' ⚠ pack load errors: '+INFO.pack_errors.map(e=>e.file).join(', ')
      : '');
  document.querySelector('.sheet').src=
    '/templates.png?pack='+encodeURIComponent(currentPack);
  const s=INFO.status;
  if(s.language_setting){const el=document.querySelector(
    'input[name=lang][value="'+s.language_setting+'"]');
    if(el) el.checked=true;}
  $('badges').innerHTML=
    `<span class="badge">ElevenLabs: ${s.elevenlabs.ready?'<b>ready</b>':'<span class="off">not configured</span>'}</span>`+
    `<span class="badge">MOSS clone (free): ${s.moss&&s.moss.ready?'<b>ready</b>'+(s.moss.ref_source==='builtin'?' (built-in voice)':'')+(s.moss.models_downloaded?'':' (model downloads on first use)'):'<span class="off">missing ref</span>'}</span>`+
    `<span class="badge">Chatterbox: ${s.chatterbox.ready?'<b>ready</b>':'<span class="off">missing ref</span>'}</span>`+
    `<span class="badge">Voice cache: <b>${s.cache_lines} lines</b></span>`;
  $('voicehint').textContent = s.elevenlabs.ready
    ? 'ElevenLabs is configured — voice generates in seconds per line.'
    : 'Auto uses the free MOSS clone (~30 min voice per episode; model ~728 MB downloads on first use, peak RAM ~4.8 GB). ElevenLabs key/voice ID not configured yet.';
  $('b1art').hidden = INFO.pack.renderer!=='b1';
  if(s.b1_scene_art){const el=document.querySelector(
    'input[name=sceneart][value="'+s.b1_scene_art+'"]');
    if(el) el.checked=true;}
  artHint();
  $('refhint').textContent = (s.moss&&s.moss.ref_source==='user')
    ? '✓ Using your voice sample — the free clone speaks in your voice. Upload a new one anytime to replace it.'
    : (s.moss&&s.moss.ready)
    ? 'Using built-in voice — Auto voice works right away, no upload needed. Upload your sample above to clone your own voice instead.'
    : '⚠ No voice sample found — upload one above so the free clone can generate voice.';
  // load the pack's sample script only if the box still holds the
  // previous pack's sample (never clobber a script being edited)
  if(!$('script').value || $('script').value===prevSample)
    $('script').value=INFO.sample_script;
  prevSample=INFO.sample_script;
  const ts=(INFO.defaults&&INFO.defaults.text)||INFO.pack.text_style||{};
  if(ts.words_per_phrase) $('wpp').value=ts.words_per_phrase;
  $('subfont').innerHTML=(INFO.font_choices||[]).map(f=>
    `<option value="${f.id}">${f.label}</option>`).join('');
  $('subenabled').checked=ts.enabled!==false;
  if(ts.font_size) $('subsize').value=ts.font_size;
  if(ts.x_pct!==undefined) subX=ts.x_pct;
  if(ts.y_pct!==undefined) subY=ts.y_pct;
  $('textcolor').value=hex(ts.text_color);
  $('hlcolor').value=hex(ts.spoken_color);
  if(ts.font) $('subfont').value=ts.font;
  drawSubPreview();
  $('templates').innerHTML=INFO.templates.map(t=>
    `<div><b>${t.name}</b> <span>${t.label} — slots: ${t.slots.join(', ')||'—'}</span></div>`).join('');
  $('chars').innerHTML=INFO.characters.map(c=>`<span class="chip">${c}</span>`).join('');
  $('poses').innerHTML=INFO.poses.map(c=>`<span class="chip">${c}</span>`).join('');
  $('exprs').innerHTML=INFO.expressions.map(c=>`<span class="chip">{${c}}</span>`).join('');
  analyze();
}
function backend(){return document.querySelector('input[name=be]:checked').value}
function language(){return document.querySelector('input[name=lang]:checked').value}
function voiceMode(){return document.querySelector('input[name=vm]:checked').value}
function ratio(){return document.querySelector('input[name=ratio]:checked').value}
function sceneArt(){const el=document.querySelector('input[name=sceneart]:checked');
  return el?el.value:'auto'}
function artHint(){
  const s=INFO&&INFO.status, cf=(s&&s.cloudflare)||{};
  const ready=cf.account_configured&&cf.token_configured;
  $('arthint').textContent = sceneArt()==='library'
    ? 'Library mode: bundled 72 scenes, works offline, no key needed.'
    : ready
    ? '✓ Free Cloudflare key saved — AI draws a fresh B1 scene for every line (any script). Library fills any line the AI misses.'
    : '⚠ No free key yet — library scenes will be used. ফ্রি key: dash.cloudflare.com → AI → Workers AI → Use REST API → Create token, তারপর Advanced-এ Account ID + token বসিয়ে Save কর।';
  $('cfhint').textContent = ready
    ? '✓ Key saved on this PC (Account ID + token). Paste new values + Save to replace.'
    : 'No key saved yet — B1 uses the library until you save one.';
}
function fmtDur(secs){
  const m=Math.floor(secs/60), s2=Math.round(secs%60);
  return m>0 ? (m+' min '+(s2? s2+' s':'')) : (s2+' s');
}
document.querySelectorAll('input[name=vm]').forEach(el=>
  el.addEventListener('change',()=>{
    const up=voiceMode()==='upload';
    $('uploadvoice').hidden=!up;
    $('autovoice').hidden=up;
    analyze();
  }));
$('voicefile').addEventListener('change',async()=>{
  const f=$('voicefile').files[0];
  voiceUploadId=null;
  if(!f) return;
  $('uploadhint').textContent='Uploading '+f.name+' …';
  try{
    const r=await fetch('/api/upload-voice',{method:'POST',
      headers:{'X-Filename':f.name},body:f});
    const info=await r.json();
    if(!r.ok) throw new Error(info.error||('HTTP '+r.status));
    voiceUploadId=info.upload_id; voiceUploadName=info.filename;
    $('uploadhint').textContent='✓ '+info.filename+' · '+
      info.duration_secs+'s — ready, the video will sync to this voice.';
  }catch(e){
    $('uploadhint').textContent='⚠ '+e.message;
  }
});
$('reffile').addEventListener('change',async()=>{
  const f=$('reffile').files[0];
  if(!f) return;
  $('refhint').textContent='Saving '+f.name+' …';
  try{
    const r=await fetch('/api/upload-ref-voice',{method:'POST',
      headers:{'X-Filename':f.name},body:f});
    const info=await r.json();
    if(!r.ok) throw new Error(info.error||('HTTP '+r.status));
    $('refhint').textContent='✓ Voice sample saved ('+info.duration_secs+
      's) — the free clone will now speak in this voice.';
    await loadInfo(currentPack);
  }catch(e){
    $('refhint').textContent='⚠ '+e.message;
  }
});
async function selectPack(id){
  if(id===currentPack) return;
  await loadInfo(id);
}
let analyzeTimer=null;
async function analyze(){
  const r=await (await fetch('/api/analyze',{method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({script:$('script').value,backend:backend(),pack:currentPack,voice_mode:voiceMode(),language:language(),scene_art:sceneArt()})})).json();
  scriptOk=!r.error && !r.warning && r.lines>0 && r.words>0;
  $('analyze').className=scriptOk?'':'warn';
  $('analyze').textContent = r.error ? '⚠ '+r.error :
    r.warning ? '⚠ '+r.warning :
    `${r.scenes.length} scene(s) · ${r.shots} shot(s) · ${r.lines} lines · ${r.words} words · `+
    `estimated length ≈ ${fmtDur(r.est_duration_secs)} (from script + voice)`+
    (r.art_warning ? ' · '+r.art_warning : '');
  $('gen').disabled=!scriptOk||jobRunning;
}
$('script').addEventListener('input',()=>{clearTimeout(analyzeTimer);
  analyzeTimer=setTimeout(analyze,500)});
document.querySelectorAll('input[name=be]').forEach(el=>
  el.addEventListener('change',analyze));
document.querySelectorAll('input[name=lang]').forEach(el=>
  el.addEventListener('change',analyze));
document.querySelectorAll('input[name=sceneart]').forEach(el=>
  el.addEventListener('change',()=>{artHint(); analyze();}));
$('cfsave').addEventListener('click',async()=>{
  $('cfhint').textContent='Saving …';
  try{
    const r=await fetch('/api/save-cloudflare',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({account_id:$('cfaccount').value.trim(),
        api_token:$('cftoken').value.trim(),scene_art:sceneArt()})});
    const info=await r.json();
    if(!r.ok) throw new Error(info.error||('HTTP '+r.status));
    $('cftoken').value='';
    await loadInfo(currentPack);
  }catch(e){ $('cfhint').textContent='⚠ '+e.message; }
});
const STAGE_LABEL={voice:'Voice generation',verify:'Voice verification',
  timings:'Word timings',scene_art:'Scene art',render:'Render + encode'};
function showJob(job){
  const order=['voice','verify','timings','scene_art','render'];
  $('stages').innerHTML=order.map(st=>{
    const s=job.stages[st]; if(!s) return '';
    const pct=s.total?Math.round(100*s.done/s.total):0;
    return `<div class="stage"><span>${STAGE_LABEL[st]||st}</span>
      <span>${s.done}/${s.total} · ${pct}%</span></div>
      <div class="bar"><div style="width:${pct}%"></div></div>`}).join('');
  $('log').textContent=job.log.join('\n')||'…';
  $('log').scrollTop=1e9;
  if(job.status==='done'){
    clearInterval(pollTimer); jobRunning=false; $('gen').disabled=!scriptOk;
    $('player').src=job.output_url;
    $('player').className=(job.report&&job.report.ratio==='9:16')?'vert':'';
    $('dl').innerHTML=`<a class="dl" href="${job.output_url}" download>⬇ Download episode.mp4</a>`;
    const r=job.report;
    $('report').textContent=
      `${r.pack_name||r.pack} · ${r.duration_secs}s video · ${r.shots} shots · voice ${r.voice.backend} `+
      (r.voice.backend==='uploaded'
        ? `(${r.voice.file}, ${Math.round(100*r.voice.match_ratio)}% word match) · `
        : `(${r.voice.cached} cached, ${r.voice.generated} generated) · `)+
      (r.scene_art?`scene art ${r.scene_art.ai} AI / ${r.scene_art.library} library · `:'')+
      `built in ${r.total_secs}s (render ${r.render_fps} fps)`;
    loadInfo(currentPack);
  }else if(job.status==='error'){
    clearInterval(pollTimer); jobRunning=false; $('gen').disabled=!scriptOk;
    $('log').textContent+='\nERROR: '+job.error;
  }
}
$('gen').addEventListener('click',async()=>{
  if(!scriptOk){ $('log').textContent=
    '⚠ No lines found — check the script format first.'; return; }
  if(voiceMode()==='upload' && !voiceUploadId){
    $('log').textContent='⚠ Add-my-voice is selected — upload your voice file first.';
    return;
  }
  jobRunning=true;
  $('gen').disabled=true; $('dl').innerHTML=''; $('report').textContent='';
  const vertical=ratio()==='9:16';
  const full=$('quality').value==='full';
  const [w,h]=vertical ? (full?[1080,1920]:[720,1280])
                       : (full?[1920,1080]:[1280,720]);
  const payload={script:$('script').value,backend:backend(),language:language(),pack:currentPack,
    voice_mode:voiceMode(),voice_upload_id:voiceUploadId,ratio:ratio(),
    scene_art:sceneArt(),
    scene:$('scene').value.trim()||null,no_verify:$('noverify').checked,
    text:subState(),
    render:{width:w,height:h,fps:+$('fps').value,crf:+$('crf').value,transition:$('transition').value,cards:$('optcards').checked,slide:$('optslide').checked,overlays:$('optoverlays').checked,bubbles:$('optbubbles').checked}};
  const r=await (await fetch('/api/generate',{method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify(payload)})).json();
  pollTimer=setInterval(async()=>{
    const job=await (await fetch('/api/job/'+r.job_id)).json();
    showJob(job);
  },700);
});
loadInfo(new URLSearchParams(location.search).get('pack')||undefined);
</script></body></html>
"""
