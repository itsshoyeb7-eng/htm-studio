"""Free AI scene art for the B1 pack (Cloudflare Workers AI).

Shoyeb's "shadhin tool" requirement: ANY script -> video, no fixed
scene-library limit. In AI/Auto mode each B1 line gets a freshly
generated scene illustration in the proven B1 style from Cloudflare
Workers AI (FLUX.1 schnell, free tier ~10,000 neurons/day, roughly
170 images/day at 1024px, no card). The bundled 72-scene library
(assets/b1-art/) stays as the offline mode and as the per-line
fallback: any API failure (429 quota, 503, timeout, auth) falls
back to the library pick for that line, so a build never fails
because the art API is down.

The Account ID + API token are created once by the user on
dash.cloudflare.com and pasted into the dashboard on their own PC;
they live only in the local, git-ignored config.json (or the
CLOUDFLARE_ACCOUNT_ID / CLOUDFLARE_API_TOKEN environment variables).
They are never logged, never shown back, never committed.

Generated art is cached by hash(prompt + seed) under
cache/b1-ai-art/ and processed exactly like library art (white
background -> transparent, trimmed, max 1200px, WebP), so the B1
layout code is reused unchanged.
"""
import base64
import hashlib
import io
import json
import os
import re
import time
import urllib.error
import urllib.request

from PIL import Image

TOOL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(TOOL_DIR, "cache", "b1-ai-art")
MODEL = "@cf/black-forest-labs/flux-1-schnell"
DAILY_IMAGE_ESTIMATE = 170          # free-tier FLUX schnell images/day
MODES = ("ai", "library", "auto")

# Fixed B1 style suffix — the proven look (crypto / Kagaku6 builds):
# ink stickman, round head, expressive face, action pose, one very
# large prop, off-white paper, minimal red/gold accents, doodles.
STYLE_SUFFIX = (
    "simple stick figure line drawing, black ink on plain off-white "
    "background, one round-head stickman character with dot eyes and "
    "an expressive face, thin stick arms and legs in an action pose, "
    "one very large prop, minimal red and gold color accents, small "
    "doodle sparkles, lots of white space, cartoon explainer "
    "illustration, no text, no letters, no words, no watermark")

# prop (from b1.plan_line keyword meta) -> English scene description.
# The narration line itself may be Japanese/Bangla/Spanish, so the
# prompt scene is described in English from the derived meta; a
# Latin-script line is appended as extra context for FLUX.
PROP_SCENES = {
    "phone": "the stickman trapped inside a giant smartphone, "
             "tapping the huge screen",
    "brain": "the stickman hugging a giant pink brain",
    "bell": "a giant notification bell pulling the stickman "
            "by a rope",
    "infinity": "the stickman scrolling an endless giant phone feed",
    "slot": "the stickman pulling the lever of a giant slot machine",
    "clock": "the stickman running late carrying a huge alarm clock",
    "moon": "the stickman asleep in bed under a big crescent moon",
    "book": "the stickman reading a giant open book",
    "door": "the stickman stepping through a giant glowing door",
    "key": "the stickman holding up a giant golden key",
    "cake": "the stickman tempted by a giant slice of cake",
    "mirror": "the stickman looking sadly into a tall mirror",
    "comment": "the stickman pointing at a giant speech bubble",
    "crowd": "the stickman anxious in front of a crowd of people",
    "gear": "the stickman turning giant gears of a machine",
    "loop": "the stickman walking in a circular habit loop of arrows",
    "coin": "the stickman carrying a huge gold coin",
    "cash": "the stickman sitting on a pile of money bags and coins",
    "chart": "the stickman shocked beside a crashing red chart board",
    "trophy": "the stickman celebrating with a giant golden trophy",
    "heart": "the stickman holding a giant red heart",
    "question": "the stickman thinking under a giant question mark",
    "sun": "the stickman happy under a big smiling sun",
    "ghost": "a cartoon ghost kicking the sad stickman",
    "star": "the stickman reaching for a giant golden star",
    "calendar": "the stickman pointing at a giant calendar page",
    "badge": "the stickman staring at a phone with a red "
             "notification badge",
    "finger": "a giant finger tapping the stickman's head",
    "check": "the stickman giving a thumbs up beside a giant "
             "green check mark",
    "cross": "the stickman beside a giant red cross mark",
}
EMOTION_FACES = {
    "happy": "joyful smiling face", "laughing": "laughing face",
    "hopeful": "hopeful face", "celebrate": "celebrating face",
    "sad": "sad face", "tearful": "tearful face",
    "worried": "worried anxious face", "shocked": "shocked face",
    "guilty": "guilty face", "tired": "tired sleepy face",
    "cold": "cold unimpressed face", "angry": "angry face",
    "neutral": "curious face",
}


def scene_prompt(meta):
    """B1 scene prompt for one planned line (meta from b1.plan_line)."""
    scene = PROP_SCENES.get(meta.get("prop") or meta.get("icon"),
                            PROP_SCENES["question"])
    face = EMOTION_FACES.get(meta.get("emotion") or "neutral",
                             "expressive face")
    prompt = f"{scene}, {face}"
    text = (meta.get("text") or "").strip()
    # Latin-script narration is useful context for FLUX; JA/BN lines
    # are carried by the English scene description above instead.
    if text and re.fullmatch(r"[\x00-\x7fÀ-ÿ\s\.,!?;:'\"\-]+", text):
        prompt += f'. Scene idea: "{text[:160]}"'
    return f"{prompt}. {STYLE_SUFFIX}"


def resolve_mode(cfg, requested=None):
    mode = str(requested or (cfg.get("b1") or {}).get("scene_art")
               or "auto").lower()
    return mode if mode in MODES else "auto"


def credentials(cfg):
    """(account_id, api_token) from env or local config; '' if unset."""
    cf = cfg.get("cloudflare") or {}
    account = (os.environ.get(cf.get("account_id_env")
                              or "CLOUDFLARE_ACCOUNT_ID")
               or cf.get("account_id") or "").strip()
    token = (os.environ.get(cf.get("api_token_env")
                            or "CLOUDFLARE_API_TOKEN")
             or cf.get("api_token") or "").strip()
    return account, token


def configured(cfg):
    account, token = credentials(cfg)
    return bool(account and token)


def quota_warning(line_count, mode):
    """Plain warning when a script is large vs the free daily quota."""
    if mode == "library" or line_count <= 120:
        return None
    if line_count > DAILY_IMAGE_ESTIMATE:
        return (f"⚠ {line_count} lines need up to {line_count} AI "
                f"scene images — more than the free Cloudflare quota "
                f"(~{DAILY_IMAGE_ESTIMATE}/day). Cached scenes are "
                f"free; extra lines will fall back to the library.")
    return (f"⚠ {line_count} lines — close to the free Cloudflare "
            f"quota (~{DAILY_IMAGE_ESTIMATE} AI images/day). Cached "
            f"scenes don't count; overflow falls back to the library.")


def cache_path(prompt, seed):
    digest = hashlib.sha1(f"{seed}\n{prompt}".encode()).hexdigest()
    return os.path.join(CACHE_DIR, digest + ".webp")


def process_image(data):
    """Generated image bytes -> library-style RGBA art: white
    background made transparent (feathered), trimmed, max 1200px."""
    im = Image.open(io.BytesIO(data)).convert("RGB")
    if max(im.size) > 1200:
        im.thumbnail((1200, 1200), Image.LANCZOS)
    # alpha from distance to white: pure white -> 0, ink -> 255
    grey = im.convert("L")
    alpha = grey.point(lambda v: 0 if v >= 248 else
                       255 if v <= 215 else
                       int(255 * (248 - v) / 33))
    out = im.convert("RGBA")
    out.putalpha(alpha)
    bbox = alpha.getbbox()
    if bbox:
        pad = 12
        bbox = (max(0, bbox[0] - pad), max(0, bbox[1] - pad),
                min(out.width, bbox[2] + pad),
                min(out.height, bbox[3] + pad))
        out = out.crop(bbox)
    return out


class ArtAPIError(RuntimeError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


def _call_cloudflare(cfg, prompt, seed, timeout=90):
    """One FLUX schnell generation -> raw image bytes.

    Raises ArtAPIError on any failure (auth/quota/5xx/timeout/bad
    payload) so the caller can fall back to library art per line.
    The token is only ever sent to api.cloudflare.com."""
    account, token = credentials(cfg)
    if not (account and token):
        raise ArtAPIError("Cloudflare key not configured")
    cf = cfg.get("cloudflare") or {}
    model = cf.get("model") or MODEL
    url = (f"https://api.cloudflare.com/client/v4/accounts/"
           f"{account}/ai/run/{model}")
    body = {"prompt": prompt[:2048], "seed": int(seed),
            "steps": int(cf.get("steps") or 4),
            "width": 1024, "height": 768}
    for attempt in range(2):
        req = urllib.request.Request(
            url, data=json.dumps(body).encode(), method="POST",
            headers={"Authorization": f"Bearer {token}",
                     "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                raw = resp.read()
                declared = resp.headers.get("Content-Length")
            if declared and len(raw) < int(declared):
                raise ArtAPIError("truncated download from Cloudflare")
        except urllib.error.HTTPError as e:
            detail = ""
            try:
                detail = e.read().decode("utf-8", "replace")[:300]
            except Exception:
                pass
            # Some Workers AI schemas reject unknown fields: retry
            # once with the minimal documented body before failing.
            if e.code == 400 and "width" in body:
                body = {"prompt": body["prompt"], "seed": body["seed"],
                        "steps": body["steps"]}
                continue
            raise ArtAPIError(
                f"Cloudflare HTTP {e.code}: {detail}".strip(),
                status=e.code)
        except Exception as e:      # timeout / DNS / connection
            raise ArtAPIError(f"Cloudflare request failed: {e}")
        break
    # Response is JSON with a base64 image (result.image or image);
    # tolerate a raw image body too.
    try:
        payload = json.loads(raw)
    except Exception:
        return raw
    result = payload.get("result") or payload
    b64 = result.get("image") if isinstance(result, dict) else None
    if not b64:
        errors = payload.get("errors") or result
        raise ArtAPIError(f"Cloudflare returned no image: {errors}")
    try:
        return base64.b64decode(b64)
    except Exception:
        raise ArtAPIError("Cloudflare image was not valid base64")


def generate_scene(cfg, prompt, seed, retries=2, backoff=2.0,
                   _call=None):
    """Generate (or reuse cached) AI art for one prompt.

    Returns (webp_path, from_cache). Raises ArtAPIError after
    `retries` retries with backoff — caller falls back to library."""
    path = cache_path(prompt, seed)
    if os.path.isfile(path) and os.path.getsize(path) > 0:
        return path, True
    call = _call or _call_cloudflare
    last = None
    for attempt in range(retries + 1):
        try:
            data = call(cfg, prompt, seed)
            art = process_image(data)
            os.makedirs(CACHE_DIR, exist_ok=True)
            tmp = path + ".tmp.webp"
            art.save(tmp, "WEBP", quality=88)
            os.replace(tmp, path)
            return path, False
        except Exception as e:
            last = e if isinstance(e, ArtAPIError) \
                else ArtAPIError(str(e))
            # Auth/quota will not heal inside one build: don't burn
            # retries (and time) on every remaining line.
            if last.status in (401, 403, 429):
                break
            if attempt < retries:
                time.sleep(backoff * (attempt + 1))
    raise last


def prepare_scene_art(metas, cfg, mode=None, progress=None,
                      _call=None):
    """Resolve scene art for every B1 line meta, in place.

    Sets meta['art_path'] + meta['art_source'] ('ai' | 'library').
    Library mode (and Auto/AI without a key) keeps the existing
    keyword-picked library art untouched. AI failures fall back to
    the library pick per line — the build never fails on art.
    Returns stats dict for the build report/log."""
    progress = progress or (lambda *a: None)
    mode = resolve_mode(cfg, mode)
    seed = int((cfg.get("b1") or {}).get("seed") or 42)
    stats = dict(mode=mode, ai=0, ai_cached=0, library=0,
                 fallback=0, key_configured=configured(cfg),
                 seed=seed)
    total = len(metas)
    if mode == "library":
        for meta in metas:
            meta["art_path"] = None
            meta["art_source"] = "library"
        stats["library"] = total
        progress("scene_art", total, total,
                 f"Scene art: library ({total} scenes, offline)")
        return stats
    if not stats["key_configured"]:
        for meta in metas:
            meta["art_path"] = None
            meta["art_source"] = "library"
        stats["library"] = total
        stats["fallback"] = total
        progress("scene_art", total, total,
                 "Scene art: no Cloudflare key yet — using the "
                 "72-scene library (add the free key in Advanced "
                 "for AI scenes on any script)")
        return stats
    warn = quota_warning(total, mode)
    if warn:
        progress("scene_art", 0, total, warn)
    api_dead = None       # auth/quota error: stop calling, fall back
    for i, meta in enumerate(metas):
        if meta.get("endcard"):
            meta["art_path"] = None
            meta["art_source"] = "library"
            continue
        if api_dead is not None:
            meta["art_path"] = None
            meta["art_source"] = "library"
            stats["library"] += 1
            stats["fallback"] += 1
            progress("scene_art", i + 1, total,
                     f"Scene art {i + 1}/{total}: library "
                     f"(AI unavailable: {api_dead})")
            continue
        prompt = scene_prompt(meta)
        try:
            path, from_cache = generate_scene(
                cfg, prompt, seed, _call=_call)
            meta["art_path"] = path
            meta["art_source"] = "ai"
            stats["ai"] += 1
            stats["ai_cached"] += 1 if from_cache else 0
            progress("scene_art", i + 1, total,
                     f"Scene art {i + 1}/{total}: "
                     f"{'AI (cached)' if from_cache else 'AI generated'}")
        except ArtAPIError as e:
            meta["art_path"] = None
            meta["art_source"] = "library"
            stats["library"] += 1
            stats["fallback"] += 1
            if e.status in (401, 403, 429):
                api_dead = str(e)[:160]
            progress("scene_art", i + 1, total,
                     f"Scene art {i + 1}/{total}: library fallback "
                     f"({str(e)[:120]})")
    progress("scene_art", total, total,
             f"Scene art done: {stats['ai']} AI "
             f"({stats['ai_cached']} cached), "
             f"{stats['library']} library"
             + (f", {stats['fallback']} fallback"
                if stats["fallback"] else ""))
    return stats
