"""SF Symbols icons, as SVG files in static/icons/.

Templates call {{ sf('camera.macro') }} to place one inline; it takes the text's
size and color. The SVGs are drawn from the SF Pro font, not the font itself,
because Safari won't let pages use fonts the user installed.

To add an icon: find the symbol's character in SF Pro (copy it from the SF
Symbols app), add its name and code below, and run scripts/build_icons.py.
"""
import os

from markupsafe import Markup

ICON_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'static', 'icons')

SYMBOLS = {
    'camera.macro': 0x101082,
    'play.fill': 0x100284,
    'info.circle': 0x100174,
    'checkmark.circle.fill': 0x100063,
    'xmark.circle.fill': 0x100051,
    'hand.tap.fill': 0x100B02,
    'brain.head.profile': 0x100BCF,
    'eye.fill': 0x1002EE,
    'plus': 0x10017C,
    'arrow.counterclockwise': 0x100149,
    'chart.bar.fill': 0x10043F,
    'xmark': 0x100184,
    'chevron.left': 0x100189,
    'book.fill': 0x10025B,
    'gearshape.2.fill': 0x10094F,
    'photo.on.rectangle.angled': 0x1008F5,
    'hammer.fill': 0x100645,
    'list.clipboard.fill': 0x10155D,
    'square.grid.2x2.fill': 0x100688,
    'bubble.left.and.exclamationmark.bubble.right.fill': 0x1010D3,
    'chart.line.uptrend.xyaxis': 0x100441,
    'chart.xyaxis.line': 0x1010A5,
}

_cache = {}


def sf(name):
    """An SF Symbol as inline SVG, or nothing if the icons haven't been built."""
    if name not in _cache:
        path = os.path.join(ICON_DIR, f'{name}.svg')
        _cache[name] = Markup(open(path).read()) if os.path.exists(path) else Markup('')
    return _cache[name]
