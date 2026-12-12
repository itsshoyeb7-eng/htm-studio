"""Cross-platform bold-font lookup for rendered text.

The original tool ran on Linux and hard-coded DejaVu paths.  The public
Windows build needs the same visual weight without assuming those paths
exist, so try an explicit environment override first, then common Linux,
Windows and macOS bold fonts.
"""
import os

from PIL import ImageFont

_BOLD_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    r"C:\Windows\Fonts\arialbd.ttf",
    r"C:\Windows\Fonts\segoeuib.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "DejaVuSans-Bold.ttf",
    "arialbd.ttf",
)

_OBLIQUE_CANDIDATES = (
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-BoldOblique.ttf",
    r"C:\Windows\Fonts\arialbi.ttf",
    r"C:\Windows\Fonts\segoeuii.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold Italic.ttf",
    "/Library/Fonts/Arial Bold Italic.ttf",
    "DejaVuSans-BoldOblique.ttf",
    "arialbi.ttf",
)


def _candidates(oblique=False):
    env_name = "HTM_FONT_OBLIQUE" if oblique else "HTM_FONT_BOLD"
    configured = os.environ.get(env_name)
    if configured:
        yield os.path.expandvars(os.path.expanduser(configured))
    yield from _OBLIQUE_CANDIDATES if oblique else _BOLD_CANDIDATES


def font_path(oblique=False):
    """Return the first usable font path/name, or None for PIL's default."""
    for candidate in _candidates(oblique):
        if os.path.isabs(candidate):
            if os.path.exists(candidate):
                return candidate
        else:
            # A bare name lets Pillow/fontconfig search system font dirs.
            return candidate
    return None


def load_font(size, oblique=False):
    """Load a bold font at ``size`` on Linux, Windows or macOS."""
    for candidate in _candidates(oblique):
        if os.path.isabs(candidate) and not os.path.exists(candidate):
            continue
        try:
            return ImageFont.truetype(candidate, size)
        except (OSError, IOError):
            continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()
