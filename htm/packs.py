"""Niche / template packs: the switchable "look" of a video.

A *pack* bundles everything that defines a niche's template:

    name / niche label      shown in the dashboard switcher
    scene templates         {template_name: scenes.Template}
    character set           {character_name: rig character dict}
    poses                   pose names scripts may use in [CAST: ...]
    expression presets      {emotion: parameter dict}
    setting map             script setting words -> template names
    text style              narration-text defaults (size, colours, ...)
    end-card style          background/foreground/font/default text
    sample script           preloaded in the dashboard for this pack
    narrator                default narrator character name

The existing HalfTheMan setup is the first pack, "Animated Family
Drama", and behaves exactly as before. Shoyeb picks a pack in the
dashboard switcher (or --pack on the CLI), pastes any script, selects
a voice, presses Generate — the video is made in that pack's template.

Adding a new niche later = dropping a pack definition into
``tool/packs/`` (no core code changes):

* ``packs/my-niche.json`` — manifest recombining built-in parts, or
* ``packs/my_niche.py``   — Python module exporting ``PACK`` built with
  :func:`make_pack` (can define brand-new scene templates / characters).

See README.md ("Niche / template packs") for both formats. Broken
drop-in packs are reported (dashboard + ``htm.py packs``) instead of
taking the tool down.

RULE (Shoyeb): templates are never invented. Only templates already
built AND approved by Shoyeb as good go into the switcher — currently
two: Animated Family Drama (Part 1 v3, approved 2026-12-12) and
B1 Stickman (crypto satire approved "Video ta valo hoice"; Kagaku6
Japanese builds; added 2026-12-12 at his order, same-to-same port of
the proven B1 build, NOT from Stickman Motion Studio templates).
No placeholder/fake niche packs. A future niche is added only after
Shoyeb directs the build, it turns out good, and he approves it.
"""
import importlib.util
import json
import os
import re

from . import expressions, rig, scenes, script_parse, textanim

TOOL_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PACKS_DIR = os.path.join(TOOL_DIR, "packs")
DEFAULT_PACK_ID = "animated-family-drama"

FAMILY_DRAMA_SAMPLE = """# "I Could Hear My Wife's Thoughts" — Scene 15
### Scene 15 — The phone call (evening, dining room)
[CAST: mia:seated-table sarah:seated-table daniel:standing-phone]
[NARRATION] {hopeful} {Mia:laughing} {Sarah:soft} And then my phone rang. My boss. Right in the middle of the first good dinner we'd had in months.
[NARRATION] {guilty} {Mia:happy} {Sarah:worried} I looked at the screen. I could have ignored it. I should have ignored it. But my hand moved on its own. Old habits. Old, stupid habits.
[DIALOGUE: Daniel] {guilty} {Mia:sad} {Sarah:sad} I have to take this. One minute.
[NARRATION] {sad} {Mia:tearful} {Sarah:cold} Mia's face fell. Just like that. The laugh was gone. Sarah didn't say anything. She just looked down at her plate. And I heard it. Cold. Final. [THOUGHT: Sarah] Same as always.
[NARRATION] {sad} Same as always. Two words. And they hurt more than any fight we ever had. Because she was right. It was the same as always. I walked out of the room. And the dinner died behind me.
"""

# End-card style of the original build (scenes.EndCard + render text).
DEFAULT_END_CARD = dict(bg=(24, 28, 40), fg=(245, 240, 230),
                        font_size=92, default_text="To be continued.")


class TemplatePack:
    """One niche/template pack. Plain data; behaviour lives in the
    pipeline modules, which receive the pack and use its parts."""

    def __init__(self, id, name, niche, description="",
                 templates=None, characters=None, poses=None,
                 expressions_=None, setting_map=None, text_style=None,
                 end_card=None, sample_script="", narrator="Daniel",
                 source="built-in", renderer="family"):
        self.id = id
        self.name = name
        self.niche = niche
        self.description = description
        self.templates = templates if templates is not None \
            else dict(scenes.TEMPLATES)
        self.characters = characters if characters is not None \
            else dict(rig.CHARACTERS)
        self.poses = list(poses) if poses is not None else list(rig.POSES)
        self.expressions = expressions_ if expressions_ is not None \
            else dict(expressions.PRESETS)
        self.setting_map = setting_map if setting_map is not None \
            else dict(script_parse.SETTING_MAP)
        self.text_style = dict(textanim.DEFAULT_SETTINGS)
        if text_style:
            self.text_style.update(text_style)
        self.end_card = dict(DEFAULT_END_CARD)
        if end_card:
            self.end_card.update(end_card)
        self.sample_script = sample_script
        self.narrator = narrator
        self.source = source
        self.renderer = renderer
        self._validate()

    def _validate(self):
        if not re.fullmatch(r"[a-z0-9][a-z0-9\-_]*", self.id or ""):
            raise ValueError(f"pack id must be a slug, got {self.id!r}")
        if not self.name or not self.niche:
            raise ValueError(f"pack {self.id}: name and niche are required")
        if not self.templates:
            raise ValueError(f"pack {self.id}: no scene templates")
        if "endcard" not in self.templates:
            self.templates = dict(self.templates)
            self.templates["endcard"] = scenes.TEMPLATES["endcard"]
        if not self.characters:
            raise ValueError(f"pack {self.id}: no characters")
        if "neutral" not in self.expressions:
            raise ValueError(f"pack {self.id}: expressions need 'neutral'")

    def summary(self):
        return dict(id=self.id, name=self.name, niche=self.niche,
                    description=self.description, source=self.source,
                    default=self.id == DEFAULT_PACK_ID)

    def detail(self):
        """Dashboard JSON: everything the reference panels show."""
        d = self.summary()
        d.update(
            renderer=self.renderer,
            templates=[dict(name=n, label=t.label,
                            description=t.description,
                            slots=list(t.slots),
                            default_cast=t.default_cast)
                       for n, t in self.templates.items()],
            characters=list(self.characters),
            poses=self.poses,
            expressions=sorted(self.expressions),
            text_style={k: self.text_style[k]
                        for k in ("enabled", "font_size",
                                  "words_per_phrase", "x_pct", "y_pct",
                                  "text_color", "spoken_color", "font")
                        if k in self.text_style},
            end_card=dict(default_text=self.end_card["default_text"]),
            sample_script=self.sample_script,
            narrator=self.narrator,
        )
        return d


def make_pack(**kw):
    """Build a pack, defaulting every omitted part to the built-in
    family-drama parts. Drop-in Python packs use this and override
    only what their niche changes."""
    return TemplatePack(**kw)


def _builtin_pack():
    return TemplatePack(
        id=DEFAULT_PACK_ID,
        name="Animated Family Drama",
        niche="Family Drama",
        description="HalfTheMan-style animated family drama, original "
                    "test-1min look: stills + gentle push-in, rich "
                    "domestic sets, pretty straight characters, "
                    "dialogue/thought bubbles, facial expressions + "
                    "blinking + mouth sync. Captions/cards/slide are "
                    "opt-in backend options, off by default.",
        templates=dict(scenes.TEMPLATES),
        characters=dict(rig.CHARACTERS),
        poses=list(rig.POSES),
        expressions_=dict(expressions.PRESETS),
        setting_map=dict(script_parse.SETTING_MAP),
        text_style=dict(textanim.DEFAULT_SETTINGS,
                        enabled=True, font_size=36, words_per_phrase=6,
                        text_color="#ffffff", spoken_color="#ec4338",
                        font="italic",
                        x_pct=50.0, y_pct=94.2),
        end_card=dict(DEFAULT_END_CARD),
        sample_script=FAMILY_DRAMA_SAMPLE,
        narrator="Daniel",
        source="built-in",
    )



B1_SAMPLE = """# なぜスマホをやめられないのか？
[B1: やめられない理由 | 意志の問題じゃない | 意志じゃない | question]
[NARRATION] なぜスマホをやめられないのか？理由は、あなたの意志が弱いからではありません。
[B1: 気づけば1時間 | 寝る前の少しだけ | 1時間経過 | clock]
[NARRATION] 夜、寝る前に少しだけ見るつもりが、気づけば一時間が過ぎていた。そんな経験、ありませんか？
[B1: 脳 vs 天才たち | 仕組みとの戦い | 脳が戦ってる | brain]
[NARRATION] 実はあなたの脳は、世界中の天才たちが作った仕組みと戦っているのです。
[B1: 秘密1 ドーパミン | 脳のご褒美 | ご褒美が出る | heart]
[NARRATION] 秘密その一、ドーパミンです。新しい投稿を見るたび、脳は小さなご褒美を出します。
[B1: 通知を切る | 音を止めるだけ | 通知オフ | belloff]
[NARRATION] まず通知を切ること。脳を呼ぶ音を止めるだけで、確認する回数は減ります。
"""


class _B1Template(scenes.Template):
    label = "B1 shot"
    description = ("Headline + red underline + info card left, big "
                   "stickman actor right, caption bottom. One line = "
                   "one shot, card in every shot, no idle sway.")
    slots = {}
    default_cast = {}


def _b1_pack():
    """B1 Stickman — port of the proven B1 build (see htm/b1.py)."""
    return TemplatePack(
        id="b1-stickman",
        name="B1 Stickman",
        niche="Psychology / Curiosity",
        description="Proven B1 format: headline + info card in every "
                    "shot, big stickman actor, caption synced to "
                    "voice, no idle sway. Japanese / English / "
                    "Bangla / Spanish scripts.",
        templates={"b1": _B1Template()},
        characters={"stickman": rig.CHARACTERS["daniel"]},
        poses=["tap", "point", "step", "kick", "think", "celebrate",
               "tired", "hold"],
        expressions_=dict(expressions.PRESETS),
        setting_map={"b1": "b1"},
        text_style=dict(enabled=True, font_size=48,
                        text_color="#191916", spoken_color="#ec4338",
                        font="noto-jp"),
        end_card=dict(bg=(252, 252, 249), fg=(25, 25, 22),
                      font_size=84, default_text="To be continued."),
        sample_script=B1_SAMPLE,
        narrator="Narrator",
        source="built-in",
        renderer="b1",
    )

# ------------------------------------------------------------ drop-in packs
def _subset(pool, wanted, what, pack_id):
    """JSON manifest helper: "all" or a list of built-in names."""
    if wanted in (None, "all"):
        return dict(pool)
    out = {}
    for name in wanted:
        if name not in pool:
            raise ValueError(
                f"pack {pack_id}: unknown built-in {what} {name!r} "
                f"(have: {sorted(pool)})")
        out[name] = pool[name]
    return out


def _pack_from_manifest(manifest, source):
    pid = manifest.get("id", "")
    setting_map = dict(script_parse.SETTING_MAP)
    setting_map.update({k.lower(): v for k, v in
                        (manifest.get("setting_map") or {}).items()})
    return TemplatePack(
        id=pid,
        name=manifest.get("name", ""),
        niche=manifest.get("niche", ""),
        description=manifest.get("description", ""),
        templates=_subset(scenes.TEMPLATES, manifest.get("templates"),
                          "template", pid),
        characters=_subset(rig.CHARACTERS, manifest.get("characters"),
                           "character", pid),
        poses=manifest.get("poses") or list(rig.POSES),
        expressions_=_subset(expressions.PRESETS,
                             manifest.get("expressions"),
                             "expression", pid),
        setting_map=setting_map,
        text_style=manifest.get("text_style"),
        end_card=manifest.get("end_card"),
        sample_script=manifest.get("sample_script", ""),
        narrator=manifest.get("narrator", "Daniel"),
        source=source,
    )


def _pack_files():
    """Drop-in definition files: packs/*.py, packs/*.json,
    packs/<id>/pack.py, packs/<id>/pack.json."""
    files = []
    if os.path.isdir(PACKS_DIR):
        for entry in sorted(os.listdir(PACKS_DIR)):
            path = os.path.join(PACKS_DIR, entry)
            if os.path.isfile(path) and entry.rsplit(".", 1)[-1] in (
                    "py", "json") and not entry.startswith("_"):
                files.append(path)
            elif os.path.isdir(path):
                for name in ("pack.py", "pack.json"):
                    sub = os.path.join(path, name)
                    if os.path.isfile(sub):
                        files.append(sub)
    return files


def _load_pack_file(path):
    rel = os.path.relpath(path, TOOL_DIR)
    if path.endswith(".json"):
        with open(path) as f:
            return _pack_from_manifest(json.load(f), rel)
    mod_name = "htm_dropin_pack_" + re.sub(r"\W", "_", rel)
    spec = importlib.util.spec_from_file_location(mod_name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    pack = getattr(mod, "PACK", None)
    if pack is None and hasattr(mod, "register"):
        pack = mod.register()
    if isinstance(pack, dict):
        pack = _pack_from_manifest(pack, rel)
    if not isinstance(pack, TemplatePack):
        raise ValueError(
            f"{rel}: module must export PACK (htm.packs.make_pack(...)) "
            f"or register() returning one")
    pack.source = rel
    return pack


_cache = {"stamp": None, "packs": {}, "errors": []}


def _registry():
    """{id: TemplatePack} + load errors. Re-scans packs/ when files
    change, so a dropped-in pack appears without restarting."""
    files = _pack_files()
    stamp = tuple((p, os.path.getmtime(p)) for p in files)
    if _cache["stamp"] == stamp:
        return _cache["packs"], _cache["errors"]
    packs = {DEFAULT_PACK_ID: _builtin_pack(),
             "b1-stickman": _b1_pack()}
    errors = []
    for path in files:
        try:
            pack = _load_pack_file(path)
            if pack.id in packs:
                raise ValueError(
                    f"duplicate pack id {pack.id!r} "
                    f"(already from {packs[pack.id].source})")
            packs[pack.id] = pack
        except Exception as e:      # a broken drop-in must not kill the tool
            errors.append(dict(file=os.path.relpath(path, TOOL_DIR),
                               error=f"{type(e).__name__}: {e}"))
    _cache.update(stamp=stamp, packs=packs, errors=errors)
    return packs, errors


def list_packs():
    packs, _ = _registry()
    # default pack first, then alphabetical by name
    return sorted(packs.values(),
                  key=lambda p: (p.id != DEFAULT_PACK_ID, p.name.lower()))


def pack_errors():
    return list(_registry()[1])


def get_pack(pack_id=None, cfg=None):
    """Resolve a pack by id; falls back to config template.pack, then
    the built-in default. Unknown id -> ValueError listing choices."""
    packs, _ = _registry()
    if not pack_id and cfg:
        pack_id = (cfg.get("template") or {}).get("pack") or cfg.get("pack")
    pack_id = pack_id or DEFAULT_PACK_ID
    if pack_id not in packs:
        raise ValueError(
            f"unknown template pack {pack_id!r} "
            f"(available: {sorted(packs)})")
    return packs[pack_id]
