"""Cross-platform font lookup for rendered text + subtitle font choices.

The dashboard font selector offers a few families; each maps to bold
candidates on Linux / Windows / macOS and degrades gracefully to the
next candidate (then PIL's default) when a font is missing — e.g. on
Shoyeb's Windows PC "DejaVu" falls back to Arial Bold, "Serif" to
Georgia/Times, etc. Env overrides: HTM_FONT_BOLD / HTM_FONT_OBLIQUE.
"""
import logging
import os

from PIL import ImageFont

log = logging.getLogger(__name__)

# Bundled animation font (Fredoka SemiBold, SIL OFL 1.1 — license in
# assets/fonts/OFL.txt).  Shipped with the tool so Family Drama
# captions/bubbles/cards look the same on Shoyeb's Windows PC.
_TOOL_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FREDOKA_PATH = os.path.join(_TOOL_ROOT, "assets", "fonts",
                            "Fredoka-SemiBold.ttf")

# id -> (label, [candidate paths/names in preference order])
FONT_FAMILIES = {
    "fredoka": ("Fredoka SemiBold (animation, bundled)", [
        FREDOKA_PATH,
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "Fredoka-SemiBold.ttf", "arialbd.ttf", "arial.ttf"]),
    "dejavu": ("DejaVu Sans Bold (default)", [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "DejaVuSans-Bold.ttf", "arialbd.ttf", "arial.ttf"]),
    "liberation": ("Liberation / Arial Bold", [
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        r"C:\Windows\Fonts\arialbd.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "LiberationSans-Bold.ttf", "arialbd.ttf"]),
    "noto": ("Noto / Segoe UI Bold", [
        "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
        r"C:\Windows\Fonts\segoeuib.ttf",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
        "NotoSans-Bold.ttf", "segoeuib.ttf"]),
    "serif": ("Serif Bold (Georgia-like)", [
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
        r"C:\Windows\Fonts\georgiab.ttf",
        r"C:\Windows\Fonts\timesbd.ttf",
        "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
        "DejaVuSerif-Bold.ttf", "georgiab.ttf"]),
    "noto-jp": ("Noto Sans JP / Yu Gothic Bold (Japanese)", [
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc",
        r"C:\Windows\Fonts\YuGothB.ttc",
        r"C:\Windows\Fonts\meiryob.ttc",
        r"C:\Windows\Fonts\msgothic.ttc",
        "/System/Library/Fonts/Hiragino Sans GB.ttc",
        "NotoSansCJK-Bold.ttc", "YuGothB.ttc", "meiryob.ttc"]),
    "bengali": ("Noto Sans Bengali / Nirmala Bold (Bangla)", [
        "/usr/share/fonts/truetype/noto/NotoSansBengali-Bold.ttf",
        "/usr/share/fonts/truetype/hind-siliguri/HindSiliguri-Bold.ttf",
        r"C:\Windows\Fonts\NirmalaB.ttf",
        r"C:\Windows\Fonts\vrindab.ttf",
        "NotoSansBengali-Bold.ttf", "NirmalaB.ttf"]),
    "italic": ("Italic (reference subtitle)", [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Italic.ttf",
        r"C:\Windows\Fonts\ariali.ttf",
        r"C:\Windows\Fonts\segoeuii.ttf",
        "/System/Library/Fonts/Supplemental/Arial Italic.ttf",
        "DejaVuSans-Oblique.ttf", "ariali.ttf"]),
    "mono": ("Mono Bold (Consolas-like)", [
        "/usr/share/fonts/truetype/dejavu/DejaVuSansMono-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationMono-Bold.ttf",
        r"C:\Windows\Fonts\consolab.ttf",
        "/System/Library/Fonts/Supplemental/Courier New Bold.ttf",
        "DejaVuSansMono-Bold.ttf", "consolab.ttf"]),
}
DEFAULT_FONT = "dejavu"

_OBLIQUE_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf",
    r"C:\Windows\Fonts\arialbi.ttf",
    r"C:\Windows\Fonts\segoeuii.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold Italic.ttf",
    "DejaVuSans-BoldOblique.ttf", "arialbi.ttf",
)


def font_choices():
    """[(id, label)] for the dashboard selector."""
    return [(fid, label) for fid, (label, _c) in FONT_FAMILIES.items()]


def _candidates(family=None, oblique=False):
    env_name = "HTM_FONT_OBLIQUE" if oblique else "HTM_FONT_BOLD"
    configured = os.environ.get(env_name)
    if configured and not family:
        yield os.path.expandvars(os.path.expanduser(configured))
    if oblique:
        yield from _OBLIQUE_CANDIDATES
        # no oblique face on this machine -> regular bold beats PIL default
        yield from FONT_FAMILIES[DEFAULT_FONT][1]
    else:
        fam = FONT_FAMILIES.get(family or DEFAULT_FONT,
                                FONT_FAMILIES[DEFAULT_FONT])
        yield from fam[1]
        # last resort: the default family's candidates
        if (family or DEFAULT_FONT) != DEFAULT_FONT:
            yield from FONT_FAMILIES[DEFAULT_FONT][1]


def font_path(family=None, oblique=False):
    for candidate in _candidates(family, oblique):
        if os.path.isabs(candidate):
            if os.path.exists(candidate):
                return candidate
        else:
            return candidate
    return None


_resolved = {}


def _resolve(family=None, oblique=False):
    """First candidate that actually loads, or None (PIL default).

    Cached per (family, oblique); logs the chosen font once so a build
    log shows exactly which font rendered the text on this machine.
    """
    key = (family or DEFAULT_FONT, bool(oblique))
    if key in _resolved:
        return _resolved[key]
    chosen = None
    for candidate in _candidates(family, oblique):
        if os.path.isabs(candidate) and not os.path.exists(candidate):
            continue
        try:
            ImageFont.truetype(candidate, 12)
        except (OSError, IOError):
            continue
        chosen = candidate
        break
    _resolved[key] = chosen
    log.info("font %s%s -> %s", key[0],
             " (oblique)" if oblique else "",
             chosen or "PIL default bitmap font")
    return chosen


def load_font(size, family=None, oblique=False):
    """Load a bold font at `size`; never raises for a missing family.

    Fallback chain: configured/env font -> OS candidates (Windows
    Arial/Segoe, Linux DejaVu/Liberation, macOS Arial) -> PIL default.
    A missing font file must never crash a build.
    """
    candidate = _resolve(family, oblique)
    if candidate is not None:
        try:
            return ImageFont.truetype(candidate, size)
        except (OSError, IOError):
            pass
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()
