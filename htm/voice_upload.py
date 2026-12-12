"""Add-my-voice: one uploaded full-episode voice file, synced to script.

Shoyeb may generate the voice elsewhere (e.g. ElevenLabs himself),
upload that single audio file in the dashboard, paste the script,
press Generate — the video is made in the selected template, synced
to his uploaded voice. This module is that backend path; the
automated in-tool voice generation (htm/voice.py) is the other path.

How sync works: faster-whisper transcribes the uploaded file with
word timestamps, the transcript is aligned word-by-word to the script
(all lines concatenated, in order), and each line inherits the start/
end of its aligned words. Those line spans drive scene/shot timing,
the mouth envelope comes from the uploaded audio itself, and the
narration-text animation highlights from the aligned word times.
"""
import difflib
import os
import subprocess
import time
import uuid

from . import timings

TOOL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UPLOADS_DIR = os.path.join(TOOL_DIR, "uploads")
AUDIO_EXTS = {".mp3", ".wav", ".m4a", ".aac", ".ogg", ".opus",
              ".flac", ".webm"}
MAX_UPLOAD_BYTES = 300 * 1024 * 1024


def probe_audio(path):
    """Duration in seconds; ValueError if not a readable audio file."""
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=codec_type", "-show_entries",
         "format=duration", "-of", "csv=p=0", path],
        capture_output=True, text=True)
    parts = [p.strip() for p in r.stdout.splitlines() if p.strip()]
    if r.returncode != 0 or "audio" not in parts:
        raise ValueError(
            "uploaded file is not a readable audio file "
            "(use mp3, wav, m4a, ogg or flac)")
    try:
        duration = float(parts[-1])
    except (ValueError, IndexError):
        raise ValueError("could not read uploaded audio duration")
    if duration <= 0:
        raise ValueError("uploaded audio is empty")
    return duration


def save_upload(data, filename):
    """Store one uploaded voice file; returns upload info dict."""
    if not data:
        raise ValueError("uploaded voice file is empty")
    if len(data) > MAX_UPLOAD_BYTES:
        raise ValueError(
            f"uploaded voice file too large "
            f"({len(data) / 1e6:.0f} MB, max {MAX_UPLOAD_BYTES // 1000000} MB)")
    ext = os.path.splitext(filename or "")[1].lower()
    if ext not in AUDIO_EXTS:
        raise ValueError(
            f"unsupported voice file type {ext or '(none)'} — "
            f"use mp3, wav, m4a, ogg or flac")
    upload_id = uuid.uuid4().hex[:10]
    folder = os.path.join(UPLOADS_DIR, upload_id)
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, "voice" + ext)
    with open(path, "wb") as f:
        f.write(data)
    try:
        duration = probe_audio(path)
    except ValueError:
        os.remove(path)
        os.rmdir(folder)
        raise
    return dict(upload_id=upload_id, filename=os.path.basename(filename),
                duration_secs=round(duration, 2), size_bytes=len(data),
                path=path)


def upload_path(upload_id):
    """Resolve an upload id to its file path (None if unknown)."""
    if not upload_id or not all(c in "0123456789abcdef"
                                 for c in str(upload_id)):
        return None
    folder = os.path.join(UPLOADS_DIR, str(upload_id))
    if os.path.isdir(folder):
        for name in sorted(os.listdir(folder)):
            if name.startswith("voice."):
                return os.path.join(folder, name)
    return None


def prepare(lines, audio_path, progress=None, language="en"):
    """Transcribe + align an uploaded voice file to the script lines.

    Returns dict(audio_path, duration, line_starts, line_durations,
    line_words, stats) for render.build_timeline(uploaded=...).
    End-card lines are excluded from alignment (the uploaded voice
    usually doesn't speak them) and placed after the audio ends.
    """
    progress = progress or (lambda *a: None)
    t0 = time.time()
    duration = probe_audio(audio_path)
    progress("voice", 0, len(lines),
             f"uploaded voice {os.path.basename(audio_path)} "
             f"({duration:.1f}s) — transcribing for sync")
    if timings.whisper_needs_download():
        progress("voice", 0, len(lines),
                 "downloading speech model (first time only) — "
                 "this can take a few minutes, then transcription "
                 "starts")
    whisper_words = timings.transcribe_words(audio_path, language)
    if not whisper_words:
        raise ValueError(
            "no speech found in the uploaded voice file — "
            "check the file and try again")

    spoken = [ln for ln in lines if not ln.endcard]
    ja = language == "ja"
    full_text = "".join(ln.text for ln in spoken) if ja else \
        " ".join(ln.text for ln in spoken)
    aligned = timings.align_words(full_text, whisper_words, duration)

    # match quality: script vs transcript similarity
    if language == "en":
        s_norm = timings.normalize_tokens(full_text)
        w_norm = timings.normalize_tokens(
            " ".join(w["word"] for w in whisper_words))
        match_ratio = difflib.SequenceMatcher(
            a=s_norm, b=w_norm, autojunk=False).ratio()
    else:
        s_norm = timings._squash(full_text)
        w_norm = timings._squash(
            " ".join(w["word"] for w in whisper_words))
        match_ratio = difflib.SequenceMatcher(
            None, s_norm, w_norm).ratio()

    line_starts, line_durations, line_words = {}, {}, {}
    pos = 0
    prev_start = 0.0
    for ln in spoken:
        n = -(-len(ln.text) // 4) if ja else len(ln.text.split())
        words = aligned[pos:pos + n]
        pos += n
        for w in words:
            w["line"] = ln.id
        start = max(prev_start, min(words[0]["start"], duration))
        end = max(start + 0.1, min(words[-1]["end"], duration))
        line_starts[ln.id] = start
        line_durations[ln.id] = end - start
        line_words[ln.id] = words
        prev_start = start
        progress("voice", len(line_starts), len(lines),
                 f"synced line {ln.id} at {start:.1f}s")

    # end card(s) after the voice ends (silent card, as in auto builds
    # where it is spoken over the card; here it simply holds)
    cursor = duration + 0.15
    for ln in lines:
        if not ln.endcard:
            continue
        dur = max(1.2, 0.5 * len(ln.text.split()))
        line_starts[ln.id] = cursor
        line_durations[ln.id] = dur
        line_words[ln.id] = []
        cursor += dur

    stats = dict(backend="uploaded",
                 file=os.path.basename(audio_path),
                 duration_secs=round(duration, 2),
                 script_words=len(s_norm),
                 heard_words=len(w_norm),
                 match_ratio=round(match_ratio, 3),
                 transcribe_secs=round(time.time() - t0, 2))
    progress("voice", len(lines), len(lines),
             f"uploaded voice synced ({match_ratio:.0%} word match)")
    return dict(audio_path=audio_path, duration=duration,
                line_starts=line_starts, line_durations=line_durations,
                line_words=line_words, stats=stats)
