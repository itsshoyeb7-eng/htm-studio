"""Voice generation engine: pluggable backends + line cache + verification.

Backends:
  elevenlabs  ElevenLabs API (fast, seconds per line). Key from the
              ELEVENLABS_API_KEY environment variable or config.json
              ("elevenlabs.api_key") — supplied through the secure flow,
              never hardcoded, never logged, never shown in the dashboard.
  moss        Local MOSS-TTS-Nano clone (free, DEFAULT free backend:
              ~3.4x real-time, ~30 min voice per episode, peak RAM
              ~4.8 GB, sequential). Same local reference voice; model
              weights (~728 MB) download once, never committed.
  chatterbox  Local Chatterbox clone (free, slow fallback: ~30x
              real-time). Reference: ref.wav in the tool folder (local only).

Every line is cached by hash(backend + voice_id + text), so re-runs only
generate changed lines. New lines are verified with faster-whisper
(word-for-word); a mismatch is regenerated once, then flagged.
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

TOOL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(TOOL_DIR, "cache", "voice")
# Compatibility with the original Linux workspace; no-op elsewhere.
USER_SITE = os.path.expanduser("~/.local/lib/python3.12/site-packages")

DEFAULT_CONFIG = {
    "voice": {"backend": "auto", "language": "en"},
    "elevenlabs": {
        "api_key_env": "ELEVENLABS_API_KEY",
        "api_key": "",
        "voice_id": "",
        "model_id": "eleven_multilingual_v2",
        "stability": 0.5,
        "similarity_boost": 0.75,
    },
    "moss": {
        "ref_wav": "",          # empty = reuse chatterbox.ref_wav
        "model_dir": "models/moss",
        "threads": 2,
    },
    "chatterbox": {
        # Relative paths resolve against the tool folder. ref.wav is a
        # local voice reference, git-ignored, never committed.
        "ref_wav": "ref.wav",
        "hf_home": ".cache/huggingface",
    },
    "render": {"width": 1920, "height": 1080, "fps": 30, "crf": 18,
               "preset": "veryfast", "gap": 0.35, "tail": 0.8},
    "text": {"enabled": True, "font_size": 58, "words_per_phrase": 8,
             "x_pct": 50.0, "y_pct": 92.8, "text_color": "#ffffff",
             "spoken_color": "#ffd500", "font": "dejavu"},
}


def load_config(path=None):
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    path = path or os.path.join(TOOL_DIR, "config.json")
    cfg["_from_file"] = []      # sections the user actually set (provenance)
    if os.path.exists(path):
        with open(path) as f:
            user = json.load(f)
        cfg["_from_file"] = list(user)
        for section, vals in user.items():
            if isinstance(vals, dict) and section in cfg:
                cfg[section].update(vals)
            else:
                cfg[section] = vals
    # Resolve local-clone paths relative to the tool folder so the same
    # config works when cloned to another machine.
    chatterbox = cfg.setdefault("chatterbox", {})
    for key in ("ref_wav", "hf_home"):
        value = chatterbox.get(key)
        if value:
            value = os.path.expandvars(os.path.expanduser(str(value)))
            if not os.path.isabs(value):
                value = os.path.join(TOOL_DIR, value)
            chatterbox[key] = value
    return cfg


def _resolve_tool_path(value):
    value = os.path.expandvars(os.path.expanduser(str(value)))
    return value if os.path.isabs(value) else os.path.join(TOOL_DIR, value)


def moss_ref_wav(cfg):
    return _resolve_tool_path(cfg.get("moss", {}).get("ref_wav")
                              or cfg["chatterbox"]["ref_wav"])


def moss_model_dir(cfg):
    return _resolve_tool_path(cfg.get("moss", {}).get("model_dir")
                              or "models/moss")


def moss_models_present(cfg):
    return os.path.isfile(os.path.join(
        moss_model_dir(cfg), "MOSS-TTS-Nano-100M-ONNX",
        "browser_poc_manifest.json"))


def elevenlabs_key(cfg):
    env_name = cfg["elevenlabs"].get("api_key_env") or "ELEVENLABS_API_KEY"
    return os.environ.get(env_name) or cfg["elevenlabs"].get("api_key") or ""


def config_status(cfg):
    """Dashboard-safe status: booleans only, never secret values."""
    key = elevenlabs_key(cfg)
    ref = cfg["chatterbox"]["ref_wav"]
    cached = 0
    if os.path.isdir(CACHE_DIR):
        cached = len([f for f in os.listdir(CACHE_DIR) if f.endswith(".wav")])
    return {
        "elevenlabs": {
            "key_configured": bool(key),
            "voice_id_configured": bool(cfg["elevenlabs"].get("voice_id")),
            "model_id": cfg["elevenlabs"].get("model_id"),
            "ready": bool(key and cfg["elevenlabs"].get("voice_id")),
        },
        "moss": {
            "ref_wav_exists": os.path.exists(moss_ref_wav(cfg)),
            "models_downloaded": moss_models_present(cfg),
            "ready": os.path.exists(moss_ref_wav(cfg)),
        },
        "chatterbox": {
            "ref_wav_exists": os.path.exists(ref),
            "ready": os.path.exists(ref),
        },
        "cache_lines": cached,
        "backend_setting": cfg["voice"].get("backend", "auto"),
        "language_setting": cfg["voice"].get("language", "en"),
        "languages": LANGUAGES,
        "backend_languages": {k: sorted(v)
                              for k, v in BACKEND_LANGUAGES.items()},
    }


def resolve_backend(cfg, requested=None):
    want = requested or cfg["voice"].get("backend", "auto")
    st = config_status(cfg)
    if want == "elevenlabs":
        if not st["elevenlabs"]["ready"]:
            raise RuntimeError(
                "ElevenLabs selected but not configured: set the API key "
                "(ELEVENLABS_API_KEY env or config.json elevenlabs.api_key, "
                "via the secure flow) and elevenlabs.voice_id (Shoyeb's "
                "cloned voice ID). No key was found; nothing was sent.")
        return "elevenlabs"
    if want == "moss":
        if not st["moss"]["ready"]:
            raise RuntimeError(
                f"MOSS clone reference voice not found: "
                f"{moss_ref_wav(cfg)} (set moss.ref_wav or "
                f"chatterbox.ref_wav in config.json; local file only)")
        return "moss"
    if want == "chatterbox":
        if not st["chatterbox"]["ready"]:
            raise RuntimeError(
                f"Local clone reference voice not found: "
                f"{cfg['chatterbox']['ref_wav']}")
        return "chatterbox"
    # auto: ElevenLabs when configured, else MOSS (free default),
    # else the slow Chatterbox fallback
    if st["elevenlabs"]["ready"]:
        return "elevenlabs"
    if st["moss"]["ready"]:
        return "moss"
    return "chatterbox"


def voice_id_for(cfg, backend):
    if backend == "elevenlabs":
        return cfg["elevenlabs"]["voice_id"]
    if backend == "moss":
        return "moss-clone"
    return "local-clone"


# ------------------------------------------------------------- languages
# Auto-voice language selector. Support is honest per backend:
#   moss        20 languages incl. English/Japanese/Spanish — NOT
#               Bangla (OpenMOSS MOSS-TTS-Nano language list); the
#               language is inferred from the text, no code parameter.
#   elevenlabs  multilingual model: en/ja/bn/es, language_code sent.
#   chatterbox  English clone only.
LANGUAGES = {
    "auto": "Auto-detect from script",
    "en": "English",
    "ja": "Japanese",
    "bn": "Bangla",
    "es": "Spanish",
}
BACKEND_LANGUAGES = {
    "moss": {"en", "ja", "es"},
    "elevenlabs": {"en", "ja", "bn", "es"},
    "chatterbox": {"en"},
}


def detect_language(text):
    """Script-based detection: kana/kanji -> ja, Bengali -> bn,
    Spanish markers -> es, else en."""
    if any("\u3040" <= c <= "\u30ff" or "\u4e00" <= c <= "\u9fff"
           for c in text):
        return "ja"
    if any("\u0980" <= c <= "\u09ff" for c in text):
        return "bn"
    low = " " + text.lower() + " "
    if any(c in text for c in "ñ¡¿áéíóúÁÉÍÓÚ") or sum(
            w in low for w in (" el ", " la ", " los ", " las ", " de ",
                               " que ", " es ", " una ", " por ",
                               " para ", " con ")) >= 3:
        return "es"
    return "en"


def resolve_language(cfg, requested=None, script_text=""):
    """Selected language (default English = previous behaviour)."""
    lang = (requested or cfg.get("voice", {}).get("language")
            or "en").lower()
    if lang not in LANGUAGES:
        raise RuntimeError(
            f"unknown language {lang!r} (choose from {sorted(LANGUAGES)})")
    if lang == "auto":
        lang = detect_language(script_text)
    return lang


def check_language_support(backend, language):
    """Raise a clear error instead of silently wrong speech."""
    if language in BACKEND_LANGUAGES.get(backend, set()):
        return
    names = {"bn": "Bangla", "ja": "Japanese", "es": "Spanish",
             "en": "English"}
    if backend == "moss":
        raise RuntimeError(
            f"MOSS free clone does not support {names.get(language, language)} "
            "(its 20 languages include English, Japanese and Spanish, "
            "but not Bangla). Use ElevenLabs or Add-my-voice for Bangla.")
    raise RuntimeError(
        f"{backend} voice does not support "
        f"{names.get(language, language)} (English only). "
        "Use MOSS (free) or ElevenLabs, or Add-my-voice.")


def cache_key(backend, voice_id, text, language="en"):
    # English keeps the original key so existing caches stay valid.
    seed = f"{backend}|{voice_id}|{text}" if language == "en" \
        else f"{backend}|{voice_id}|{language}|{text}"
    return hashlib.sha1(seed.encode()).hexdigest()[:24]


def cache_paths(key):
    return (os.path.join(CACHE_DIR, key + ".wav"),
            os.path.join(CACHE_DIR, key + ".json"))


def wav_duration(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", path], capture_output=True, text=True)
    return float(r.stdout.strip())


def _save_meta(key, meta):
    _, mp = cache_paths(key)
    with open(mp, "w") as f:
        json.dump(meta, f, indent=1)


def import_voice(src_dir, backend="chatterbox", voice_id="local-clone"):
    """Seed the cache from an existing build folder with lines.json + wavs.

    Lets a re-render reuse already-generated voice (e.g. Part 1's 93 lines)
    instead of regenerating. Reads only; never modifies the source folder.
    """
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(os.path.join(src_dir, "lines.json")) as f:
        entries = json.load(f)
    imported = skipped = 0
    for e in entries:
        src = os.path.join(src_dir, e["wav"])
        if not os.path.exists(src):
            skipped += 1
            continue
        key = cache_key(backend, voice_id, e["text"])
        dst, _ = cache_paths(key)
        if not os.path.exists(dst):
            shutil.copyfile(src, dst)
            _save_meta(key, dict(text=e["text"], backend=backend,
                                 voice_id=voice_id, dur=e.get("dur"),
                                 verify=e.get("verify") or "imported",
                                 source=src))
            imported += 1
        else:
            skipped += 1
    return dict(imported=imported, skipped=skipped, total=len(entries))


# ------------------------------------------------------------------ backends
def _elevenlabs_one(cfg, text, out_wav, language="en"):
    key = elevenlabs_key(cfg)
    voice_id = cfg["elevenlabs"]["voice_id"]
    url = (f"https://api.elevenlabs.io/v1/text-to-speech/{voice_id}"
           f"?output_format=mp3_44100_128")
    body = json.dumps({
        "text": text,
        "language_code": language,
        "model_id": cfg["elevenlabs"].get("model_id", "eleven_multilingual_v2"),
        "voice_settings": {
            "stability": cfg["elevenlabs"].get("stability", 0.5),
            "similarity_boost": cfg["elevenlabs"].get("similarity_boost", 0.75),
        },
    }).encode()
    last_err = None
    for attempt in range(3):
        try:
            req = urllib.request.Request(
                url, data=body, method="POST",
                headers={"xi-api-key": key,
                         "Content-Type": "application/json",
                         "Accept": "audio/mpeg"})
            with urllib.request.urlopen(req, timeout=120) as resp:
                mp3 = resp.read()
            tmp = out_wav + ".mp3"
            with open(tmp, "wb") as f:
                f.write(mp3)
            subprocess.run(
                ["ffmpeg", "-y", "-v", "error", "-i", tmp,
                 "-ac", "1", "-ar", "24000", out_wav],
                check=True, capture_output=True)
            os.remove(tmp)
            return
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:300]
            last_err = RuntimeError(f"ElevenLabs HTTP {e.code}: {detail}")
            if e.code in (400, 401, 403, 404, 422):
                break                      # config problem: do not retry
            time.sleep(2 * (attempt + 1))
        except Exception as e:             # network etc.
            last_err = e
            time.sleep(2 * (attempt + 1))
    raise last_err


def _chatterbox_batch(cfg, jobs, progress):
    """jobs: list of (text, out_wav). One model load for the whole batch."""
    job_file = os.path.join(CACHE_DIR, "_chatterbox_jobs.json")
    with open(job_file, "w") as f:
        json.dump([dict(text=t, out=o) for t, o in jobs], f)
    env = dict(os.environ)
    env["PYTHONPATH"] = USER_SITE + os.pathsep + env.get("PYTHONPATH", "")
    hf_home = cfg["chatterbox"].get("hf_home")
    if hf_home and os.path.isdir(hf_home):
        env["HF_HOME"] = hf_home
    # bracketed IPv6 entries in NO_PROXY break httpx (voice_clone skill)
    if "NO_PROXY" in env:
        env["NO_PROXY"] = ",".join(
            p for p in env["NO_PROXY"].split(",") if "[" not in p)
    worker = os.path.join(TOOL_DIR, "htm", "chatterbox_worker.py")
    proc = subprocess.Popen(
        [sys.executable, worker, job_file, cfg["chatterbox"]["ref_wav"]],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    done = 0
    for line in proc.stdout:
        line = line.strip()
        if line.startswith("DONE "):
            done += 1
            progress("voice", done, len(jobs),
                     f"local clone line {done}/{len(jobs)}")
        elif line:
            print(f"  [chatterbox] {line}", flush=True)
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError(f"chatterbox worker failed (exit {proc.returncode})")


def _moss_batch(cfg, jobs, progress):
    """jobs: list of (text, out_wav). Sequential (peak RAM ~4.8 GB)."""
    job_file = os.path.join(CACHE_DIR, "_moss_jobs.json")
    with open(job_file, "w") as f:
        json.dump([dict(text=t, out=o) for t, o in jobs], f)
    env = dict(os.environ)
    extra = [d for d in (USER_SITE,
                         os.path.join(TOOL_DIR, "voice-test", "pylibs"))
             if os.path.isdir(d)]
    if extra:
        env["PYTHONPATH"] = os.pathsep.join(
            extra + [env.get("PYTHONPATH", "")])
    if "NO_PROXY" in env:
        env["NO_PROXY"] = ",".join(
            p for p in env["NO_PROXY"].split(",") if "[" not in p)
    worker = os.path.join(TOOL_DIR, "htm", "moss_worker.py")
    proc = subprocess.Popen(
        [sys.executable, worker, job_file, moss_ref_wav(cfg),
         moss_model_dir(cfg), str(cfg.get("moss", {}).get("threads", 2))],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env)
    done, tail = 0, []
    for line in proc.stdout:
        line = line.strip()
        if line.startswith("DONE "):
            done += 1
            progress("voice", done, len(jobs),
                     f"MOSS clone line {done}/{len(jobs)}")
        elif line.startswith("DOWNLOADING"):
            progress("voice", done, len(jobs), line)
        elif line:
            tail.append(line)
            print(f"  [moss] {line}", flush=True)
    proc.wait()
    if proc.returncode != 0:
        raise RuntimeError("MOSS worker failed "
                           f"(exit {proc.returncode}): "
                           + " | ".join(tail[-3:]))


# ------------------------------------------------------------------ main API
def ensure_voice(lines, cfg, backend=None, verify=True, progress=None,
                 language=None):
    """Make sure every line has a cached wav. Returns (paths, report).

    lines: parser Line objects (uses .id and .text).
    progress(stage, done, total, message) called as work completes.
    """
    progress = progress or (lambda *a: None)
    os.makedirs(CACHE_DIR, exist_ok=True)
    backend = resolve_backend(cfg, backend)
    language = resolve_language(
        cfg, language, " ".join(ln.text for ln in lines))
    check_language_support(backend, language)
    vid = voice_id_for(cfg, backend)

    paths, todo = {}, []
    for ln in lines:
        key = cache_key(backend, vid, ln.text, language)
        wav, _ = cache_paths(key)
        if os.path.exists(wav):
            paths[ln.id] = wav
        else:
            todo.append((ln, key, wav))
    report = dict(backend=backend, language=language, total=len(lines),
                  cached=len(lines) - len(todo), generated=0,
                  regenerated=0, flagged=[])
    progress("voice", report["cached"], len(lines),
             f"{report['cached']}/{len(lines)} lines from cache "
             f"({backend})")

    def generate(jobs):
        """jobs: list of (line, key, wav)."""
        if not jobs:
            return
        if backend == "elevenlabs":
            done = [0]

            def one(job):
                ln, key, wav = job
                _elevenlabs_one(cfg, ln.text, wav, language)
                done[0] += 1
                progress("voice", report["cached"] + done[0], len(lines),
                         f"ElevenLabs line {ln.id}")
                return job

            with ThreadPoolExecutor(max_workers=6) as ex:
                list(ex.map(one, jobs))
        elif backend == "moss":
            base = report["cached"]
            _moss_batch(
                cfg, [(ln.text, wav) for ln, key, wav in jobs],
                lambda s, d, t, m: progress("voice", base + d, len(lines), m))
        else:
            base = report["cached"]
            _chatterbox_batch(
                cfg, [(ln.text, wav) for ln, key, wav in jobs],
                lambda s, d, t, m: progress("voice", base + d, len(lines), m))
        for ln, key, wav in jobs:
            paths[ln.id] = wav
            _save_meta(key, dict(text=ln.text, backend=backend, voice_id=vid,
                                 language=language,
                                 dur=wav_duration(wav), verify=None))
            report["generated"] += 1

    generate(todo)

    if verify:
        from . import timings
        bad = []
        checked = 0
        for ln in lines:
            key = cache_key(backend, vid, ln.text, language)
            wav, mp = cache_paths(key)
            meta = {}
            if os.path.exists(mp):
                with open(mp) as f:
                    meta = json.load(f)
            if meta.get("verify") in ("match", "imported") or \
                    (meta.get("verify") and "MATCH" in str(meta["verify"])):
                continue
            ok, transcript = timings.verify_line(ln.text, wav, language)
            checked += 1
            progress("verify", checked, len(lines),
                     f"verified {ln.id}: {'match' if ok else 'MISMATCH'}")
            if ok:
                meta.update(text=ln.text, backend=backend, voice_id=vid,
                            dur=wav_duration(wav), verify="match")
                _save_meta(key, meta)
            else:
                bad.append((ln, key, wav, transcript))
        if bad:
            # regenerate mismatches once, then flag what still fails
            for ln, key, wav, _tr in bad:
                if os.path.exists(wav):
                    os.remove(wav)
            report["generated"] -= len(bad)
            generate([(ln, key, wav) for ln, key, wav, _tr in bad])
            report["regenerated"] = len(bad)
            for ln, key, wav, _tr in bad:
                ok, transcript = timings.verify_line(ln.text, wav, language)
                meta = dict(text=ln.text, backend=backend, voice_id=vid,
                            dur=wav_duration(wav),
                            verify="match" if ok else f"flagged: {transcript}")
                _save_meta(key, meta)
                if not ok:
                    report["flagged"].append(
                        dict(line=ln.id, script=ln.text, heard=transcript))
    progress("voice", len(lines), len(lines), "voice complete")
    return paths, report
