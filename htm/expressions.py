"""Subtle facial-expression presets (HalfTheMan Ep6 reference:
half-lowered eyelids, angled brows, tiny mouth changes — emotion
reads without exaggeration).

Facial-expression presets and per-character keyframe tracks.

Parameter set is the one proven in expr_render_v2.py:
  smile  -1..1   mouth curve (negative = frown)
  raise_ -1..1   brow height (negative = lowered/angry)
  sad    -1..1   brow angle (positive = sad inner-up, negative = angry)
  lid     0..1   eyelid droop
  lookx  -1..1   gaze horizontal (slot gaze overrides when preset is 0)
  looky  -1..1   gaze vertical (positive = down)
  tilt   degrees head tilt
  dy     px      head drop
  wide   scale   eye height (surprise)
  happy   0..1   closed happy eyes (laughing)
  tear    0..1   tear drop
"""
import hashlib

PARAMS = ("smile", "raise_", "sad", "lid", "lookx", "looky",
          "tilt", "dy", "wide", "happy", "tear")

BASE = dict(smile=0.0, raise_=0.0, sad=0.0, lid=0.16, lookx=0.0, looky=0.0,
            tilt=0.0, dy=0.0, wide=1.0, happy=0.0, tear=0.0)


def _p(**kw):
    d = dict(BASE)
    d.update(kw)
    return d


PRESETS = {
    "neutral":    _p(smile=0.03, lid=0.16),
    "hopeful":    _p(smile=0.42, raise_=0.18, lid=0.10, tilt=-1),
    "happy":      _p(smile=0.55, raise_=0.2, lid=0.22),
    "laughing":   _p(smile=0.65, raise_=0.2, happy=1.0, tilt=-2),
    "soft":       _p(smile=0.34, raise_=0.12, lid=0.28, tilt=1),
    "guilty":     _p(smile=-0.18, raise_=0.22, sad=0.62, lid=0.38, looky=0.5, dy=5),
    "sad":        _p(smile=-0.32, raise_=0.28, sad=0.68, lid=0.42, looky=0.5, dy=6),
    "tearful":    _p(smile=-0.45, raise_=0.34, sad=0.72, lid=0.52, looky=0.65,
                     dy=8, tear=1.0, tilt=3),
    "cold":       _p(smile=-0.28, raise_=-0.16, sad=-0.34, lid=0.58,
                     looky=0.75, dy=8),
    "angry":      _p(smile=-0.30, raise_=-0.34, sad=-0.58, lid=0.30, wide=0.95),
    "shocked":    _p(smile=-0.06, raise_=0.55, sad=0.14, lid=0.0, wide=1.10),
    "worried":    _p(smile=-0.12, raise_=0.36, sad=0.48, lid=0.30, looky=0.25, dy=3),
    "tired":      _p(smile=-0.08, raise_=0.06, sad=0.34, lid=0.58, dy=4),
    "suspicious": _p(smile=-0.12, raise_=-0.10, sad=-0.16, lid=0.42),
    "asleep":     _p(smile=0.10, lid=1.0, dy=3),
}

# Fallback heuristics for untagged narration (narrator only). Tags always win.
_HEURISTICS = [
    ("laugh", "happy"), ("smiled", "soft"), ("smiling", "soft"),
    ("cried", "sad"), ("crying", "sad"), ("tears", "sad"),
    ("froze", "shocked"), ("shocked", "shocked"), ("stunned", "shocked"),
    ("angry", "angry"), ("anger", "angry"),
    ("afraid", "worried"), ("scared", "worried"), ("worried", "worried"),
    ("tired", "tired"), ("exhausted", "tired"),
    ("sorry", "guilty"), ("ashamed", "guilty"),
    ("hope", "hopeful"), ("maybe", "hopeful"),
]


def heuristic_emotion(text):
    low = text.lower()
    for kw, emo in _HEURISTICS:
        if kw in low:
            return emo
    return None


def _ss(a, b, x):
    if b <= a:
        return 1.0
    t = max(0.0, min(1.0, (x - a) / (b - a)))
    return t * t * (3 - 2 * t)


class ExprTrack:
    """Keyframed expression params for one character over the timeline.

    `presets` is the selected template pack's expression set
    (built-in presets by default)."""

    def __init__(self, name, transition=1.1, presets=None):
        self.name = name
        self.transition = transition
        self.presets = PRESETS if presets is None else presets
        self.keys = []          # (t, params dict)
        h = int(hashlib.md5(name.encode()).hexdigest()[:4], 16)
        self.blink_off = 0.4 + (h % 20) / 10.0
        self.blink_period = 3.1 + (h % 7) / 10.0

    def set(self, t, emotion):
        params = dict(self.presets.get(emotion, self.presets["neutral"]))
        if self.keys and abs(self.keys[-1][0] - t) < 1e-6:
            self.keys[-1] = (t, params)
        else:
            self.keys.append((t, params))

    def at(self, t):
        if not self.keys:
            return dict(self.presets["neutral"])
        if t <= self.keys[0][0]:
            return dict(self.keys[0][1])
        for (t0, a), (t1, b) in zip(self.keys, self.keys[1:]):
            if t <= t1:
                # transition completes `transition`s after the keyframe time
                u = _ss(t1, t1 + self.transition, t) if t >= t1 else 0.0
                if t < t1:
                    # hold previous until the keyframe, then blend after it
                    prev = a
                    return dict(prev)
                return {k: a[k] + (b[k] - a[k]) * u for k in PARAMS}
        # after last keyframe: blend from previous into last
        if len(self.keys) >= 2:
            (t0, a), (t1, b) = self.keys[-2], self.keys[-1]
            u = _ss(t1, t1 + self.transition, t)
            return {k: a[k] + (b[k] - a[k]) * u for k in PARAMS}
        return dict(self.keys[-1][1])

    def blink(self, t):
        import math
        ph = (t - self.blink_off) % self.blink_period
        return math.sin(math.pi * ph / 0.18) if ph < 0.18 else 0.0
