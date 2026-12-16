"""Words in scripts the printing typeface lacks, drawn as a picture with a font
from this computer."""

import os
import re
import unicodedata
from functools import cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features

from .draw import rgb_of

_FOLDERS = ("/usr/share/fonts", "/usr/local/share/fonts", "~/.local/share/fonts", "~/.fonts",
            "/System/Library/Fonts", "/Library/Fonts", "~/Library/Fonts",
            "${WINDIR}/Fonts", "${LOCALAPPDATA}/Microsoft/Windows/Fonts")
# Plain faces with wide coverage, tried before anything else that turns up.
_FIRST = re.compile("NotoSans|PingFang|Hiragino|msyh|YuGoth|malgun|segoeui|Arial Unicode|arial|DejaVuSans|wqy", re.I)
_SIZE = 160


@cache
def _font_files():
    found = []
    for folder in _FOLDERS:
        place = Path(os.path.expandvars(folder)).expanduser()
        if place.is_dir():
            found += [p for p in place.rglob("*") if p.suffix.lower() in (".ttf", ".ttc", ".otf")]
    return found


@cache
def _font_for(letters, bold):
    """A font that has every one of these letters, or None."""
    if not features.check("raqm") and any(unicodedata.bidirectional(ch) in ("R", "AL") or unicodedata.category(ch) == "Mc" for ch in letters):
        return None

    def rank(path):
        name = path.stem.lower()
        return (not _FIRST.search(name), "italic" in name or "oblique" in name,
                ("bold" in name) != bold, len(name), name)

    for path in sorted(_font_files(), key=rank):
        try:
            font = ImageFont.truetype(str(path), _SIZE)
            blank = bytes(font.getmask("\U0010fffe"))
            if all(bytes(font.getmask(ch)) != blank for ch in letters):
                return font
        except OSError:
            continue
    return None


def _font(text, weight):
    return _font_for("".join(sorted(set(text) - set(" 　"))), weight == 700)


def can_draw(text):
    return _font(text, 500) is not None


def draw_words(text, weight, fill):
    """The words on a clear background, the height of the letters above the line
    and the type size, all in pixels."""
    font = _font(text, weight)
    up, down = font.getmetrics()
    out = Image.new("RGBA", (max(1, round(font.getlength(text))), up + down), (*rgb_of(fill), 0))
    ImageDraw.Draw(out).text((0, 0), text, font=font, fill=(*rgb_of(fill), 255))
    return out, up, _SIZE
