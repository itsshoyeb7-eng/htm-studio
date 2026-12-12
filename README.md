# HTM Studio — Niche/Template Video Automation Tool

Script in → finished 1920×1080 episode out. One pipeline, two front-ends:
a **web dashboard** and a **CLI**, both driving the same backend.

At the top of the dashboard is the **niche / template switcher**: pick a
template pack (**Animated Family Drama** or **B1 Stickman**), paste
any script, select a voice, press Generate, and the video is made in
that pack's template: its scene templates, characters, expression
presets, text style and end card.

```
script.md ──► parse ──► voice generation ──► word timings ──► scene/expression
              (scenes,   (ElevenLabs API or    (faster-whisper,   timeline ──►
               shots,     local Chatterbox      word-aligned)     PIL frames ──►
               emotions)  clone, cached)                          ffmpeg mp4
```

## Run it

```bash
cd ~/workspace/half-the-man/tool

# Web dashboard (localhost only)
python3 htm.py serve                 # http://127.0.0.1:8765

# CLI
python3 htm.py build script.md --out episode.mp4
python3 htm.py build script.md --out scene15.mp4 --scene 15
python3 htm.py build script.md --out ep.mp4 --pack animated-family-drama
python3 htm.py build b1.md --out b1.mp4 --pack b1-stickman --language ja
python3 htm.py parse script.md       # dry-run: scenes/shots/lines/words
python3 htm.py packs                 # niche/template packs in the switcher
python3 htm.py doctor                # backend/config status (no secrets)
python3 htm.py templates             # scene-template contact sheet
python3 htm.py import-voice ../part1 # seed voice cache from an old build
```

Windows: double-click `start_htm.bat` (auto-update + dashboard). For a
Desktop icon, right-click it → **Show more options** → **Send to** →
**Desktop (create shortcut)** — make a shortcut, do not copy the file itself.

### Windows — double-click

Download or clone this repository, then **double-click `start_htm.bat`**.
That is the only step, every time: the launcher closes any old HTM Studio
server still running, **updates itself from GitHub** (when the folder is a
git clone; with no internet it starts the version already on the PC),
creates `.venv` and installs dependencies on the first run — and again
whenever an update changes them — then starts the local server, **waits
until the dashboard responds**, and only then opens
<http://127.0.0.1:8765> in your browser. No `git pull`, no killing Python,
no cmd commands. Updating replaces tracked code files only: your
`config.json`, voice sample (`ref.wav`), uploads, jobs and `.venv` are
untracked and are never touched. Keep the "HTM Studio Server" window open
while using it.

For a Desktop icon: right-click `start_htm.bat` → **Show more options** →
**Send to** → **Desktop (create shortcut)**. Make a shortcut — do not copy
the file itself to the Desktop.

One-line clone + run (Command Prompt or PowerShell, with Git installed):

```bat
git clone https://github.com/itsshoyeb7-eng/htm-studio.git && cd htm-studio && start_htm.bat
```

Requirements: Python 3.10+ and FFmpeg/ffprobe on `PATH`. The launcher
installs `requirements.txt` and the free MOSS voice clone
(`requirements-moss.txt`) into `.venv` on first run (model ~728 MB
then downloads on first use). The optional Chatterbox backend has
separate heavy dependencies in `requirements-local-clone.txt`. Auto
voice works immediately with the bundled built-in voice — no upload
needed. To clone your own voice instead, upload a voice sample in
the dashboard under **Auto voice** (10–30 seconds of speech); it is
saved only as `ref.wav` in the tool folder on your computer
(git-ignored).

### Command line

```bash
cd htm-studio
python -m pip install -r requirements.txt

# Web dashboard (localhost only)
python htm.py serve                 # http://127.0.0.1:8765

# CLI
python htm.py build script.md --out episode.mp4
python htm.py build script.md --out scene15.mp4 --scene 15
python htm.py build script.md --out ep.mp4 --pack animated-family-drama
python htm.py parse script.md       # dry-run: scenes/shots/lines/words
python htm.py packs                 # niche/template packs in the switcher
python htm.py doctor                # backend/config status (no secrets)
python htm.py templates             # scene-template contact sheet
python htm.py import-voice path/to/old-build # seed voice cache
```

## Dashboard

`python3 htm.py serve` opens a single-page studio at
<http://127.0.0.1:8765>:

- **Niche / Template switcher** (top card) — one card per template
  pack, showing its niche and name; the selected pack drives the whole
  build and reloads the reference panels, text defaults and sample
  script. Two approved packs: **Animated Family Drama** and
  **B1 Stickman** (Psychology / Curiosity).
Main view shows only the main features (Shoyeb's cleanup rule — some
options stay hidden in the backend):

- **Niche / Template switcher** (top card, above).
- **Ratio** — **16:9** (YouTube long) or **9:16** (Shorts/Reels).
  9:16 is a true vertical composition (portrait sets, characters
  re-staged for 1080×1920, text/bubbles placed for vertical), not a
  crop of the 16:9 frame. CLI: `--ratio 9:16`.
- **Script box** — paste the episode script; live analysis shows
  scenes, shots, lines, words and the **estimated length** (from the
  script + voice pace). There is deliberately **no duration setting**:
  video length comes from the script + voice automatically.
- **Subtitle text** — on/off toggle. Family Drama default is the
  HalfTheMan reference style: stills + slow zoom/pan, wide/close
  framing changes, hard cuts, subtle facial expressions/blinking/
  mouth sync, cinematic warm sets, and **small italic white
  subtitles** (soft shadow, no background, no rule). Info cards,
  slide repositioning, overlays and dialogue bubbles are opt-in
  backend options, off by default. When enabled, a
  short chunk appears as one **bold plain line in the bundled
  Fredoka SemiBold animation font** (`assets/fonts/`, SIL OFL 1.1),
  pops/fades/slides up gently with its spoken words — **no
  background wash/pill, no underline/rule**, no one-word karaoke.
  Big **white letters with a strong black outline + soft shadow**
  keep it readable over the lightest wall and darkest night set.
  **Drag-to-position preview** (position stored as % of frame,
  works for 16:9 and 9:16), text colour, font selector and size
  slider. Default: bottom-centre, bold Fredoka white, 64px. CLI:
  `--no-text --text-x 50 --text-y 10 --text-color #ffffff
  --highlight-color #ec4338 --font fredoka --font-size 64`.
- **Voice select** — two choices: **Auto voice** (the tool generates
  it: ElevenLabs API / free MOSS clone / Chatterbox fallback) or
  **Add my voice** (upload one
  full-episode audio file you generated elsewhere; the video syncs to
  it). See "Voice engines" below.
- **Beat animation (both packs)** — nothing sits frozen. Family
  Drama: characters **slide in** at shot start and reposition in
  small steps at each narration line (focus character toward the
  scene centre), shots **slide-transition** smoothly (Advanced →
  Shot transition: slide/fade/hard cut; CLI `--transition`),
  **B1-style info cards** float/slide in at key beats (anniversary,
  silence, breakfast, first smile, divorce papers…) placed so they
  never cover faces, speech/thought bubbles pop in at their spoken
  moment, expressions land on their beat, symbolic overlay icons
  pop in beside the speaker at the exact keyword, and the camera
  makes a gentle push-in per shot. Animation pacing is deliberately
  unhurried: entrances start just before their narration beat and
  settle on the spoken word. Scenes follow the narration — use
  `[CAST: ...]` / `[SHOT: ...]` splits so the picture (setting,
  cast, pose, expression) shows what is being said, line by line. Sets are smooth gradient rooms
  with detailed props; characters are prettier (shaped hair, dress/
  shirt detail, hands, shoes, soft shading) and always straight.
  No walking/limb animation, no idle sway.
- **Generate** — live per-stage progress bars (voice → verification →
  word timings → render) plus a log.
- **Preview player + download button** when the build finishes.

Everything else lives behind the collapsed **Advanced — backend
options** section (closed by default): backend status badges and
voice-cache count, text-animation settings (words per caption chunk),
render settings (resolution, FPS, CRF, shot transition, scene filter),
skip-verify, script-format help, and the reference panels (template
contact sheet, characters, poses, expression presets — all read from
the selected pack). The backend keeps every capability; the main
screen just doesn't clutter. Secrets are never shown anywhere.

## Script format

Backward-compatible with `part1-script.md`. Extensions are optional and
are stripped from the spoken text.

```markdown
# "I Could Hear My Wife's Thoughts" — Part 2

### Scene 1 — The hallway (night, hallway)
[CAST: daniel:standing-door sarah:standing]
[NARRATION] {guilty} I stood in the dark hallway. {Sarah:cold}
[DIALOGUE: Sarah] Daniel? Is that you?
[NARRATION] {shocked} She turned around. [THOUGHT: Sarah] He heard everything.
[SHOT: living daniel:seated-sofa sarah:seated-sofa]
[NARRATION] {sad} We sat down. Neither of us spoke.
[NARRATION] To be continued.
```

- **Scene header** `### Scene N — Title (time, setting)` — forgiving:
  2–4 hashes, any case, em/en-dash, hyphen or colon all work
  (`## SCENE 1 — KITCHEN — MORNING`, `## scene 2: hallway`), and a
  script with no scene header at all is treated as one scene. Time is
  `morning|day|afternoon|evening|night` (lighting + window), setting picks
  the template: `kitchen`, `dining room`, `living room`, `bedroom`,
  `Mia's bedroom`, `office`, `street`, `coffee shop`, `hallway`.
- **Lines** `[NARRATION]`, `[DIALOGUE: Name]`, `[THOUGHT: Name]`.
  Inline `[THOUGHT: Sarah] ...` inside a narration line shows the thought
  bubble exactly while those words are spoken.
- **Emotion tags** `{guilty}` = narrator/speaker this line;
  `{Mia:tearful}` = set that character. Faces blend smoothly between
  beats; untagged lines hold the previous emotion (narration also gets a
  light keyword heuristic). Presets: `neutral hopeful happy laughing soft
  guilty sad tearful cold angry shocked worried tired suspicious asleep`.
- **`[CAST: name:pose ...]`** who is on screen and how. Poses:
  `standing standing-phone standing-mug standing-flowers standing-bag
  standing-apron standing-counter seated-table seated-sofa seated-desk
  seated-bed-edge lying-bed standing-door`. Without CAST, each template
  uses its default cast (e.g. dining = Mia/Sarah seated, Daniel standing).
  `name@slot:pose` pins a slot (slots listed in the dashboard).
- **`[SHOT: template name:pose ...]`** cuts to a new shot mid-scene —
  use it whenever the narration moves to a new place or action, so the
  picture always matches the narration.
- **End card**: a narration line `To be continued.` (or `[ENDCARD] text`)
  renders the dark end card.
- Characters: `daniel` (teal shirt; white shirt automatically in the
  office), `sarah` (green dress), `mia` (pink dress + bow), `boss`,
  `emma`. Unknown names get a generic adult.

## Voice engines

Two paths, both in the dashboard's main view:

- **Add my voice** — generate the voice anywhere (e.g. ElevenLabs
  yourself), upload that one full-episode audio file (mp3/wav/m4a/ogg/
  flac), paste the script, press Generate. The tool transcribes the
  file with faster-whisper, aligns the words to the script lines, and
  uses it as the narration track: scene/shot timing, mouth envelope
  and text highlighting all sync to the uploaded voice. The build
  report shows the word-match percentage (a low match means the file
  probably isn't this script). An end-card line ("To be continued.")
  doesn't need to be spoken — the card holds after the voice ends.
  CLI equivalent: `python3 htm.py build script.md --out ep.mp4
  --voice-file my-voice.mp3`.
- **Auto voice** — the tool generates the voice itself, line by line,
  with the backends below.

Auto-voice backends are configured in `config.json`
(see `config.example.json`):

- **ElevenLabs API** — fast (seconds per line, generated in parallel).
  Needs a paid plan with Instant Voice Cloning (Starter $5/mo billed
  yearly / $6/mo monthly; the free plan has no cloning). Setup:
  1. Create the cloned voice in ElevenLabs from Shoyeb's voice sample.
  2. Put the **voice ID** in `config.json` → `elevenlabs.voice_id`.
  3. Supply the **API key** through the secure flow — either the
     `ELEVENLABS_API_KEY` environment variable or
     `config.json` → `elevenlabs.api_key`. Never paste it in chat;
     the tool never logs or displays it.
- **Local MOSS clone (default free backend)** — MOSS-TTS-Nano ONNX
  (OpenMOSS-Team, Apache-2.0), fully local, ~3.4× real-time:
  **~30 min voice per episode** (measured 17.9 s per line, exact
  transcript). **Works out of the box** with the bundled built-in
  reference voice (`assets/default_ref.wav`, a neutral adult male
  sample — see "Built-in voice" below), in English, Japanese and
  Spanish. Uploading your own voice sample in the dashboard
  (Auto voice → Your voice sample, 10–30 s) replaces it with a clone
  of your voice; the sample is saved only as `ref.wav` in the tool
  folder (git-ignored, never uploaded anywhere). Reference
  resolution: uploaded/configured sample first (`moss.ref_wav`,
  empty = reuse `chatterbox.ref_wav`), built-in voice otherwise.
  Setup: `python -m pip install -r requirements-moss.txt` — the model
  weights (~728 MB) then **download automatically on first use** into
  `models/moss/` (git-ignored, never committed; or download manually
  from huggingface.co/OpenMOSS-Team/MOSS-TTS-Nano-100M-ONNX and
  .../MOSS-Audio-Tokenizer-Nano-ONNX into that folder). Peak RAM
  ~4.8 GB; lines generate sequentially, one at a time.
- **Local Chatterbox clone** — free, fully local, slow fallback
  (~30× real-time:
  an 8-minute voiceover takes ~4 hours). Same reference resolution
  as MOSS: uploaded/configured sample first, built-in voice
  otherwise.
- **Auto** (default) uses ElevenLabs when configured, else the free
  MOSS clone, else Chatterbox — language-aware, so e.g. Japanese
  never falls back to English-only Chatterbox while MOSS can do it.

### Built-in voice

`assets/default_ref.wav` is a neutral adult male reference sample
generated locally with [Kyutai Pocket TTS](https://kyutai.org)
(model weights CC-BY-4.0) using its catalog voice "marius" from
[kyutai/tts-voices](https://huggingface.co/kyutai/tts-voices)
(voice-donations, CC0). It exists so Auto voice generates
immediately with zero uploads; it is not any user's voice. Upload
your own sample in the dashboard to clone your voice instead —
lines cached under the built-in voice are kept separate from lines
cached under your sample.

Every line is **cached** by `hash(backend + voice + text)` in
`cache/voice/`, so re-renders and script tweaks only generate changed
lines. New lines are **verified** with faster-whisper (word-for-word);
a mismatch is regenerated once, then flagged in the build report.
`import-voice <folder>` seeds the cache from a previous build's
`lines.json` + wavs (e.g. Part 1's 93 lines) without regenerating.

## How long does an episode take?

Measured on this machine (~1.5 shared CPUs; proof = Scene 15, 34.64s,
`proof-scene15.mp4.report.json`):

| Stage | Measured (proof) | Full episode (~9.3 min, 93 lines) |
|---|---|---|
| Voice — cached | 0s (5/5 from cache) | 0s on re-renders |
| Voice — ElevenLabs | n/a (not configured yet) | ~1–2 min (93 parallel API calls) |
| Voice — MOSS clone (free) | ~18 s/line | ~30 min |
| Voice — Chatterbox clone | n/a (cached) | ~4.5 hours (slow fallback) |
| Verify + word timings | 44.6s first run incl. model load; 0.57s cached | ~3–6 min first run, seconds after (shared cache) |
| Render + encode | 29.8s (34.9 fps) | ~8.5 min at 1080p30 |

So: **ElevenLabs + warm caches ≈ 10–11 min per episode**; free MOSS
voice ≈ 40 min per episode; first run with a new script ≈ 13–17 min
(ElevenLabs) plus one-time model downloads (MOSS ~728 MB, whisper);
re-render of an existing episode ≈ 9 min.
720p or the `ultrafast` x264 preset (config `render.preset`) cuts render
time further at some quality/file-size cost. Whisper model is
configurable (`timings.model`: `small` default, `base` ≈ 2× faster).

## B1 Stickman pack

Shoyeb's proven B1 format (crypto satire; Kagaku6 Japanese videos),
ported same-to-same — **not** from Stickman Motion Studio templates:
headline top-left + red underline, grey sub, info **card in every
shot**, big stickman actor with prop on the right moving progressively
forward (**no idle sway**), caption chunk bottom-centre with no
background, synced to the voice. One narration line = one shot.
Elements **arrive with the narration**, like the originals: headline
slides in, underline draws in, sub follows, the card **floats in
with a pop at its spoken word**, the actor settles then steps
forward at clause beats, and doodle marks (✦ ♥ ? ☂ …) pop in
staggered at beats. Motion is beat-driven entrances only — never
continuous wobble.
Scene art has three modes (dashboard **B1 scene art** toggle, CLI
`--scene-art`, config `b1.scene_art`; default **auto**):

- **AI generate (free key)** — every line gets a freshly generated
  scene in the B1 style via **Cloudflare Workers AI** (FLUX.1
  schnell, free tier ~10,000 neurons/day ≈ 170 images/day, no
  card), so **any script** gets its own scenes — no library limit.
  One-time setup: dash.cloudflare.com → AI → Workers AI → Use REST
  API → Create token (Workers AI Read + Edit), then paste the
  Account ID + token into Advanced in the dashboard. The key lives
  only in the local git-ignored `config.json` on your PC — never
  paste it in chat. Generated scenes cache under `cache/b1-ai-art/`
  (re-renders cost no quota); a fixed seed (`b1.seed`) keeps the
  character consistent across an episode.
- **Library (offline)** — the bundled **B1 art library**
  (`assets/b1-art/`, 72 illustrations): the original builds' own
  AI-drawn scene art plus new scenes in the identical style, picked
  per line by keyword/emotion (EN/JA/BN/ES).
- **Auto** — AI first when a key is configured, library fallback
  per line on any API failure (quota/503/timeout/auth), so a build
  never fails because the art API is down. Without a key, Auto is
  library mode. The build log/report states how many scenes were
  AI vs library.

Override per line with `[B1: headline | sub | card | icon]` or add
`art=<id>` in the override fields; ids are in
`assets/b1-art/manifest.json`.

Script: plain numbered lines work (original B1 style), or
`[NARRATION]` lines with an optional override before a line:

```
[B1: headline | sub | card word | icon]
[NARRATION] ...
```

Without `[B1: ...]`, headline/sub/card/icon are derived from the line
(EN/JA/BN/ES keywords). Icons: question clock brain heart star slot
infinity book finger crowd bell belloff badge gear key door moon
comment phone cash coin chart chartdown cake mirror trophy sun ghost
loop calendar check cross.

## Voice language

Auto voice has a **language selector** (dashboard main view, CLI
`--language`, config `voice.language`; default English):
**English, Japanese, Bangla, Spanish, Auto-detect** (from the script).
It drives the voice backend, whisper verification/timings, and the
subtitle font (Japanese/Bangla glyphs). Honest support:

- **MOSS free clone**: English / Japanese / Spanish (20 languages,
  inferred from text) — **not Bangla**; selecting Bangla with MOSS
  gives a clear error instead of wrong speech.
- **ElevenLabs**: all four (`language_code` is sent).
- **Chatterbox**: English only.
- **Add-my-voice**: any language; the selector drives transcription.

## Niche / template packs

A *pack* is one niche's complete template: name + niche label, scene
templates, character set, poses, expression presets, script setting
words, narration-text style, end-card style, sample script and default
narrator. The dashboard switcher and `--pack <id>` select it; the
default comes from `config.json` → `template.pack`, else the built-in
**Animated Family Drama** pack (HalfTheMan format with the 2026-12-12
visual upgrade: B1 caption design, info cards, rich multi-tone
sets (per-room wall hues, wallpaper, decor, light/shadow, vignette —
never one flat colour), prettier straight characters, narration-beat
slide animation).

> **Rule (Shoyeb): templates are never invented.** Only templates we
> have already built **and Shoyeb approved as good** go into the
> switcher. Right now that is two: Animated Family Drama
> (Part 1 v3, approved 2026-12-12) and B1 Stickman (crypto satire
> approved; Kagaku6 Japanese builds; added 2026-12-12 same-to-same).
> No placeholder or fake niche packs
> to make the switcher look full. A future niche is added only after
> Shoyeb directs the build, it turns out good, and he approves it.

### Adding a template pack (after approval)

Drop a definition into `packs/` — no core code changes; it appears in
the switcher automatically (broken definitions are reported in the
dashboard and by `htm.py packs`, they don't take the tool down):

**Option A — JSON manifest** (`packs/my-niche.json`), recombining
built-in parts (`"all"` or a list of names):

```json
{
  "id": "my-niche",
  "name": "My Niche Name",
  "niche": "My Niche",
  "description": "What this template looks like.",
  "templates": "all",
  "characters": ["daniel", "sarah"],
  "expressions": "all",
  "setting_map": {"spaceship": "living"},
  "text_style": {"font_size": 64, "spoken_color": [255, 120, 60]},
  "end_card": {"bg": [10, 10, 30], "default_text": "Next part soon."},
  "sample_script": "### Scene 1 — Start (day, living room)\n[NARRATION] ...",
  "narrator": "Daniel"
}
```

**Option B — Python pack** (`packs/my_niche.py`), for brand-new scene
templates / characters / presets. Export `PACK` built with
`htm.packs.make_pack(...)`; omitted parts default to the built-in
family-drama parts:

```python
from htm import packs, scenes, script_parse

class SpaceStation(scenes.Template):
    label = "Space station"
    description = "..."
    slots = {"left": dict(cx=480, base_y=946, pose="standing", gaze=0.8)}
    default_cast = {"daniel": "left"}
    def back(self, d, tod): ...
    def front(self, d, placed, tod): ...

PACK = packs.make_pack(
    id="sci-fi-stories", name="Sci-Fi Stories", niche="Sci-Fi",
    description="...",
    templates={**scenes.TEMPLATES, "space_station": SpaceStation()},
    setting_map={**script_parse.SETTING_MAP,
                 "space station": "space_station"},
)
```

(`packs/<id>/pack.py` / `pack.json` in a subfolder also works;
files starting with `_` are ignored, i.e. a disabled pack.)
Text-style precedence: pack defaults < `config.json` `text` section
(if set) < dashboard fields.

## Extending the tool

- **New scene template**: add a `Template` subclass in `htm/scenes.py`
  (slots + `back()`/`front()` drawing with `htm/rig.py` primitives),
  register it in `TEMPLATES`, add the setting name to `SETTING_MAP` in
  `htm/script_parse.py`. It appears in the dashboard automatically.
- **New emotion preset**: add one entry to `PRESETS` in
  `htm/expressions.py` (smile/raise_/sad/lid/looky/tilt/dy/wide/happy/tear).
- **New character**: add to `CHARACTERS` in `htm/rig.py` (hair, outfit,
  head size, child/bow flags).
- **New pose**: add a variant in `rig._standing`/`rig._seated` and list
  it in `rig.POSES`.

## Files

```
htm.py                  CLI entry (build/parse/packs/import-voice/templates/doctor/serve)
htm/packs.py            niche/template pack registry (switcher backend)
packs/                  drop-in pack definitions (approved templates only)
htm/script_parse.py     script format parser
htm/voice.py            voice backends + cache + verification
htm/voice_upload.py     add-my-voice: upload, transcribe, align to script
uploads/                uploaded voice files (dashboard Add-my-voice)
htm/moss_worker.py      MOSS clone batch worker (sequential, ~4.8 GB RAM)
htm/moss_runtime/       vendored MOSS-TTS-Nano ONNX runtime (Apache-2.0)
htm/fonts.py            cross-platform subtitle font families
htm/chatterbox_worker.py  local-clone batch worker
htm/timings.py          whisper word timings + alignment
htm/rig.py              characters, body primitives, expressive heads, poses
htm/scenes.py           smooth layered scene templates (slide-ready)
htm/expressions.py      emotion presets + tracks
htm/textanim.py         bold Fredoka caption chunks (no bg/rule) + bubbles
assets/fonts/           bundled Fredoka SemiBold (OFL) + license
htm/render.py           timeline + frame render + ffmpeg encode
htm/dashboard.py        local web dashboard
config.json             backend/render/text settings (no key committed)
cache/                  voice + timing caches
jobs/                   dashboard build jobs (script, output, state)
proof-script.md         Scene 15 proof script
proof-scene15.mp4       proof render (from script alone, cached voice)
```

## Honest limits

- Bodies slide/reposition on narration beats but limbs do not walk
  or gesture (by design, after the crooked-walk rejection). Poses
  are front-view; seated/lying characters slide less than standing.
- Mouth movement is envelope-driven (open/close), not phoneme shapes.
- Scene composition is template-based: a brand-new location needs a new
  template (30–60 min of drawing code), then it is reusable forever.
- Expression quality depends on emotion tags in the script; untagged
  scripts still render but with flatter faces.
- Free MOSS voice is ~30 min/episode at ~4.8 GB peak RAM; ElevenLabs
  (or Add-my-voice) removes that stage. Chatterbox remains only as a
  slow fallback.
