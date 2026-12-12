"""Script parser for the HalfTheMan episode format.

Backward-compatible with part1-script.md:

    ### Scene 15 — The phone call (evening, dining room)
    [NARRATION] And then my phone rang. ...
    [DIALOGUE: Daniel] I have to take this. One minute.
    [NARRATION] Mia's face fell. ... [THOUGHT: Sarah] Same as always.

Extensions (all optional, stripped from the spoken text):
    [CAST: mia:seated-table sarah:seated-table daniel:standing-phone]
    [SHOT: hallway daniel:standing]      new shot/template mid-scene
    {guilty}                             narrator/speaker emotion this line
    {Mia:tearful} {Sarah:cold}           set a character's emotion this line
    [ENDCARD] To be continued.           explicit end card (auto-detected too)

Emotions: neutral hopeful happy laughing soft guilty sad tearful cold
          angry shocked worried tired suspicious asleep
Templates: kitchen dining living bedroom child_bedroom office street
           coffee_shop hallway endcard
Poses: standing standing-phone standing-mug standing-flowers standing-bag
       standing-apron standing-counter seated-table seated-sofa
       seated-desk seated-bed-edge lying-bed standing-door
"""
import re

SETTING_MAP = {
    "kitchen": "kitchen",
    "dining room": "dining", "dining": "dining",
    "living room": "living", "living": "living",
    "bedroom": "bedroom",
    "mia's bedroom": "child_bedroom", "child bedroom": "child_bedroom",
    "child's bedroom": "child_bedroom", "kids bedroom": "child_bedroom",
    "office": "office",
    "street": "street",
    "coffee shop": "coffee_shop", "coffee_shop": "coffee_shop", "cafe": "coffee_shop",
    "hallway": "hallway", "hall": "hallway", "doorway": "hallway",
    "store": "coffee_shop", "shop": "coffee_shop",
}
TIMES = {"morning", "afternoon", "evening", "night", "day"}

EMOTIONS = {"neutral", "hopeful", "happy", "laughing", "soft", "guilty",
            "sad", "tearful", "cold", "angry", "shocked", "worried",
            "tired", "suspicious", "asleep"}

# Scene headers are forgiving: 2-4 hashes, any case, em/en-dash, hyphen
# or colon separators, number optional.
#   ### Scene 15 — The phone call (evening, dining room)
#   ## SCENE 1 — KITCHEN — MORNING
#   ## scene 2: hallway
SCENE_RE = re.compile(
    r"^#{2,4}\s*scene\b\s*(\d+)?\s*(?:[—\-–:]\s*)?(.*?)\s*$",
    re.IGNORECASE)
LINE_RE = re.compile(r"^\[(NARRATION|DIALOGUE|THOUGHT)(?::\s*([A-Za-z ]+))?\]\s*(.*)$")
CAST_RE = re.compile(r"^\[(CAST|SHOT)(?::\s*([^\]]+))?\]\s*$")
ENDCARD_RE = re.compile(r"^\[ENDCARD\]\s*(.*)$")
# B1 pack per-line override: [B1: headline | sub | card | icon]
B1_RE = re.compile(r"^\[B1(?::\s*([^\]]+))?\]\s*$")
INLINE_RE = re.compile(r"\[(THOUGHT|DIALOGUE):\s*([A-Za-z ]+)\]\s*")
EMO_RE = re.compile(r"\{([A-Za-z]+)(?::([A-Za-z]+))?\}")


class Line:
    __slots__ = ("id", "scene_no", "shot_id", "kind", "speaker", "text",
                 "segments", "emotions", "cast", "template", "time_of_day",
                 "endcard", "b1")

    def __init__(self, **kw):
        for k in self.__slots__:
            setattr(self, k, kw.get(k))

    def __repr__(self):
        return f"<{self.id} sc{self.scene_no} {self.kind} {self.speaker}: {self.text[:40]!r}>"


def _parse_cast_spec(spec):
    """'mia:seated-table daniel@right:standing-phone' -> list of dicts."""
    out = []
    for tok in spec.split():
        slot = None
        if "@" in tok:
            name, rest = tok.split("@", 1)
            if ":" in rest:
                slot, pose = rest.split(":", 1)
            else:
                slot, pose = rest, None
        elif ":" in tok:
            name, pose = tok.split(":", 1)
        else:
            name, pose = tok, None
        out.append(dict(name=name.strip().lower(), slot=slot, pose=pose))
    return out


def _setting_to_template(setting, setting_map=None):
    setting_map = SETTING_MAP if setting_map is None else setting_map
    setting = setting.strip().lower()
    if setting in setting_map:
        return setting_map[setting]
    # "kitchen and street" -> first known part
    for part in re.split(r"\s+and\s+|/", setting):
        if part.strip() in setting_map:
            return setting_map[part.strip()]
    return "living" if "living" in setting_map.values() else \
        next(iter(setting_map.values()))


def _extract_emotions(text, emotions=None):
    """Pull {emotion} / {Name:emotion} tags out of a line's text.

    `emotions` is the selected template pack's preset names
    (built-in set by default)."""
    known = EMOTIONS if emotions is None else emotions
    found = {}

    def sub(m):
        a, b = m.group(1), m.group(2)
        if b and b.lower() in known:
            found[a.strip().lower()] = b.lower()
        elif not b and a.lower() in known:
            found["_speaker"] = a.lower()
        return " "

    text = EMO_RE.sub(sub, text)
    return re.sub(r"\s+", " ", text).strip(), found


def _segments(kind, speaker, text):
    """Split a line into (kind, speaker, text) segments at inline tags.

    Inline [THOUGHT: X] / [DIALOGUE: X] starts a new segment that runs to
    the end of the line (part1-script.md convention).
    """
    parts = INLINE_RE.split(text)
    # parts: [before, KIND, Name, after, KIND, Name, after, ...]
    segs = []
    head = parts[0].strip()
    if head:
        segs.append(dict(kind=kind, speaker=speaker, text=head))
    i = 1
    while i < len(parts):
        k, name, body = parts[i].lower(), parts[i + 1].strip(), parts[i + 2].strip()
        if body:
            segs.append(dict(kind=k, speaker=name, text=body))
        i += 3
    if not segs:
        segs.append(dict(kind=kind, speaker=speaker, text=text.strip()))
    # word ranges within the full spoken text
    pos = 0
    for s in segs:
        n = len(s["text"].split())
        s["word_start"], s["word_end"] = pos, pos + n
        pos += n
    return segs


def parse_script(text, narrator=None, pack=None):
    """Parse script markdown -> dict(title, lines=[Line], scenes=[...]).

    `pack` is the selected niche/template pack (htm.packs.TemplatePack):
    its setting map, emotion presets, narrator and end-card text drive
    parsing. Without a pack, the built-in family-drama defaults apply,
    exactly as before."""
    setting_map = pack.setting_map if pack else SETTING_MAP
    known_emotions = set(pack.expressions) if pack else EMOTIONS
    endcard_default = (pack.end_card["default_text"] if pack
                       else "To be continued.")
    if narrator is None:
        narrator = pack.narrator if pack else "Daniel"
    default_template = _setting_to_template("", setting_map)
    title = None
    lines = []
    scene_no = None
    scene_title = ""
    template = default_template
    time_of_day = "day"
    cast = None            # list of cast dicts, or None = template default
    pending_b1 = None      # [B1: ...] meta for the next line
    is_b1 = getattr(pack, "renderer", "family") == "b1"
    shot_id = -1
    shot_key = None

    def current_shot():
        nonlocal shot_id, shot_key
        key = (scene_no, template, tuple(
            (c["name"], c["slot"], c["pose"]) for c in (cast or [])))
        if key != shot_key:
            shot_id += 1
            shot_key = key
        return shot_id

    for raw in text.splitlines():
        line = raw.strip()
        if not line or line == "---":
            continue
        if line.startswith("# ") and title is None:
            title = line[2:].strip().strip('"')
            continue
        m = SCENE_RE.match(line)
        if m:
            scene_no = int(m.group(1)) if m.group(1) else \
                (max([l.scene_no for l in lines], default=0) + 1)
            rest = m.group(2)
            pm = re.search(r"\(([^)]*)\)\s*$", rest)
            scene_title = rest[:pm.start()].strip() if pm else rest
            time_of_day, template = "day", default_template
            # "(evening, dining room)" suffix, or bare bits like
            # "KITCHEN — MORNING" / "hallway, night"
            bits = []
            if pm:
                bits += [b.strip() for b in pm.group(1).split(",")]
            bits += [b.strip() for b in
                     re.split(r"[—–\-:,]", scene_title) if b.strip()]
            for b in bits:
                if b.lower() in TIMES:
                    time_of_day = b.lower()
                elif b.lower() in setting_map:
                    template = _setting_to_template(b, setting_map)
            cast = None
            continue
        if line.startswith("#"):
            continue                      # other headers / episode data
        if scene_no is None:
            # No scene header yet: a script with only [NARRATION] /
            # [DIALOGUE] lines is one implicit scene. Other preamble
            # text before the first scene/line is ignored.
            if LINE_RE.match(line) or CAST_RE.match(line) or \
                    ENDCARD_RE.match(line) or is_b1:
                scene_no = 1
            else:
                continue
        m = B1_RE.match(line)
        if m:
            parts = [p.strip() for p in (m.group(1) or "").split("|")]
            keys = ("headline", "sub", "card", "icon")
            pending_b1 = {k: v for k, v in zip(keys, parts) if v}
            if scene_no is None:
                scene_no = 1
            continue
        m = CAST_RE.match(line)
        if m:
            spec = (m.group(2) or "").strip()
            if m.group(1) == "SHOT":
                toks = spec.split()
                if toks and toks[0].lower() in set(setting_map.values()) | set(setting_map):
                    template = _setting_to_template(toks[0], setting_map)
                    spec = " ".join(toks[1:])
                cast = _parse_cast_spec(spec) if spec else None
            else:
                cast = _parse_cast_spec(spec)
            continue
        m = ENDCARD_RE.match(line)
        if m:
            txt, emo = _extract_emotions(m.group(1) or endcard_default,
                                         known_emotions)
            lines.append(Line(
                id=f"L{len(lines)+1:03d}", scene_no=scene_no,
                shot_id=current_shot(), kind="narration", speaker=narrator,
                text=txt, segments=_segments("narration", narrator, txt),
                emotions=emo, cast=cast, template="endcard",
                time_of_day=time_of_day, endcard=True))
            continue
        m = LINE_RE.match(line)
        if m:
            kind = m.group(1).lower()
            speaker = (m.group(2) or narrator).strip()
            body, emo = _extract_emotions(m.group(3), known_emotions)
            if not body:
                continue
            segs = _segments(kind, speaker, body)
            spoken = " ".join(s["text"] for s in segs)
            endcard = spoken.strip().lower().rstrip(".") in (
                "to be continued",
                endcard_default.strip().lower().rstrip("."))
            lines.append(Line(
                id=f"L{len(lines)+1:03d}", scene_no=scene_no,
                shot_id=current_shot(), kind=kind, speaker=speaker,
                text=spoken, segments=segs, emotions=emo, cast=cast,
                template="endcard" if endcard else template,
                time_of_day=time_of_day, endcard=endcard, b1=pending_b1))
            pending_b1 = None
            continue
        if is_b1:
            # B1 native script style: plain (optionally numbered) lines,
            # one narration beat per line.
            body = re.sub(r"^\d+[.)]\s*", "", line).strip()
            body, emo = _extract_emotions(body, known_emotions)
            if body:
                if scene_no is None:
                    scene_no = 1
                segs = _segments("narration", narrator, body)
                lines.append(Line(
                    id=f"L{len(lines)+1:03d}", scene_no=scene_no,
                    shot_id=len(lines), kind="narration",
                    speaker=narrator, text=body, segments=segs,
                    emotions=emo, cast=None, template="b1",
                    time_of_day=time_of_day, endcard=False,
                    b1=pending_b1))
                pending_b1 = None
            continue
        # unrecognised line inside a scene: ignore (notes, stage directions)
    scenes = sorted({l.scene_no for l in lines})
    return dict(title=title, lines=lines, scenes=scenes, narrator=narrator)
