"""Word timings + voice verification via faster-whisper (small, CPU).

Timings are cached by wav content hash. Whisper words are aligned to the
script words so the text animation highlights exactly the spoken word.
"""
import difflib
import hashlib
import json
import os
import re
import subprocess
import sys

TOOL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE_DIR = os.path.join(TOOL_DIR, "cache", "timings")
USER_SITE = "/home/hatch/.local/lib/python3.12/site-packages"
if USER_SITE not in sys.path:
    sys.path.insert(0, USER_SITE)

_model = None


def whisper_model_name():
    name = os.environ.get("HTM_WHISPER_MODEL", "small")
    try:
        from . import voice as _voice
        name = _voice.load_config().get("timings", {}).get("model", name)
    except Exception:
        pass
    return name


def whisper_needs_download():
    """True if the faster-whisper model is not in the local HF cache yet
    (first run downloads it — the dashboard log must say so, otherwise
    the transcription stage looks stuck)."""
    if _model is not None:
        return False
    name = whisper_model_name()
    if os.path.isdir(name):            # local path configured
        return False
    roots = [os.environ.get("HF_HOME"),
             os.path.join(os.path.expanduser("~"), ".cache",
                          "huggingface")]
    for root in roots:
        if not root:
            continue
        hub = os.path.join(root, "hub")
        for cand in (f"models--Systran--faster-whisper-{name}",
                     f"models--mobiuslabsgmbh--faster-whisper-{name}"):
            snap = os.path.join(hub, cand, "snapshots")
            if os.path.isdir(snap) and os.listdir(snap):
                return False
    return True


def _whisper():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        model_name = whisper_model_name()
        _model = WhisperModel(model_name, device="cpu", compute_type="int8")
    return _model


def load_wav_16k(path):
    import numpy as np
    r = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", path, "-f", "f32le",
         "-ac", "1", "-ar", "16000", "-"],
        capture_output=True, check=True)
    return np.frombuffer(r.stdout, dtype=np.float32)


def transcribe_words(wav_path, language="en"):
    """[{word, start, end, prob}] for one line wav (cached per language)."""
    os.makedirs(CACHE_DIR, exist_ok=True)
    with open(wav_path, "rb") as f:
        h = hashlib.sha1(f.read()).hexdigest()[:24]
    cache_file = os.path.join(CACHE_DIR, h + f".{language}.json")
    if language == "en" and os.path.exists(os.path.join(CACHE_DIR, h + ".json")):
        cache_file = os.path.join(CACHE_DIR, h + ".json")
    if os.path.exists(cache_file):
        with open(cache_file) as f:
            return json.load(f)
    audio = load_wav_16k(wav_path)
    segments, _info = _whisper().transcribe(
        audio, language=None if language == "auto" else language,
        word_timestamps=True, vad_filter=False)
    words = []
    for seg in segments:
        for w in seg.words or []:
            words.append(dict(word=w.word.strip(), start=round(w.start, 3),
                              end=round(w.end, 3),
                              prob=round(float(w.probability), 3)))
    with open(cache_file, "w") as f:
        json.dump(words, f)
    return words


_ONES = {"zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
         "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
         "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14,
         "fifteen": 15, "sixteen": 16, "seventeen": 17, "eighteen": 18,
         "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
         "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}


def normalize_tokens(text):
    """Lowercase word tokens; number words folded to digits (thirty-four=34)."""
    toks = re.findall(r"[a-z0-9']+", text.lower().replace("-", " "))
    out, i = [], 0
    while i < len(toks):
        t = toks[i]
        if t in _TENS and i + 1 < len(toks) and toks[i + 1] in _ONES \
                and _ONES[toks[i + 1]] < 10:
            out.append(str(_TENS[t] + _ONES[toks[i + 1]]))
            i += 2
        elif t in _ONES:
            out.append(str(_ONES[t]))
            i += 1
        elif t in _TENS:
            out.append(str(_TENS[t]))
            i += 1
        else:
            out.append(t)
            i += 1
    return out


def _squash(text):
    """Language-agnostic comparison form (JA/BN have no word spaces)."""
    return re.sub(r"[^0-9a-z\u0980-\u09ff\u3040-\u30ff\u4e00-\u9fff]+",
                  "", text.lower())


def verify_line(script_text, wav_path, language="en"):
    """(ok, transcript): spoken words must match the script.

    English: word-for-word. Japanese/Bangla/Spanish: character-level
    similarity >= 0.85 (whisper punctuation/spacing differs)."""
    words = transcribe_words(wav_path, language)
    transcript = " ".join(w["word"] for w in words)
    if language == "en":
        ok = normalize_tokens(script_text) == normalize_tokens(transcript)
    else:
        a, b = _squash(script_text), _squash(transcript)
        ok = bool(a) and difflib.SequenceMatcher(
            None, a, b).ratio() >= 0.85
    return ok, transcript


def align_words(script_text, whisper_words, line_dur):
    """Map whisper timings onto script words.

    Returns [{text, start, end}] in script order (times relative to line).
    """
    # Japanese has no spaces: align per character chunk so caption
    # timing still tracks the voice.
    if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", script_text) \
            and " " not in script_text.strip():
        script_words = [script_text[i:i + 4]
                        for i in range(0, len(script_text), 4)]
    else:
        script_words = script_text.split()
    if not whisper_words:
        # even spread fallback (should not happen with real voice)
        step = line_dur / max(1, len(script_words))
        return [dict(text=w, start=i * step, end=(i + 1) * step)
                for i, w in enumerate(script_words)]
    s_norm = [normalize_tokens(w)[0] if normalize_tokens(w) else w.lower()
              for w in script_words]
    w_norm = [normalize_tokens(w["word"])[0]
              if normalize_tokens(w["word"]) else w["word"].lower()
              for w in whisper_words]
    sm = difflib.SequenceMatcher(a=s_norm, b=w_norm, autojunk=False)
    timed = [None] * len(script_words)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                timed[i1 + k] = (whisper_words[j1 + k]["start"],
                                 whisper_words[j1 + k]["end"])
        elif tag in ("replace", "insert", "delete") and i2 > i1 and j2 > j1:
            # spread the whisper span evenly over the script span
            t0, t1 = whisper_words[j1]["start"], whisper_words[j2 - 1]["end"]
            n = i2 - i1
            for k in range(n):
                timed[i1 + k] = (t0 + (t1 - t0) * k / n,
                                 t0 + (t1 - t0) * (k + 1) / n)
    # fill gaps by interpolation between neighbours
    last_end = 0.0
    for i in range(len(timed)):
        if timed[i] is None:
            nxt = next((timed[j][0] for j in range(i + 1, len(timed))
                        if timed[j]), line_dur)
            timed[i] = (last_end, max(last_end + 0.05, nxt))
        last_end = timed[i][1]
    return [dict(text=w, start=s, end=e)
            for w, (s, e) in zip(script_words, timed)]
