#!/usr/bin/env python3
"""Build the SF Symbols icons as SVG files from the SF Pro font on this Mac.

    pip install fonttools
    python scripts/build_icons.py

Reads each symbol listed in app/icons.py from /Library/Fonts/SF-Pro.ttf and writes
app/static/icons/<name>.svg. Only needed when adding or changing icons; the SVGs
are committed.
"""
import importlib.util
import os
import sys

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.ttLib import TTFont

FONT = '/Library/Fonts/SF-Pro.ttf'
APP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app')

# Load app/icons.py on its own, without starting the Flask app
_spec = importlib.util.spec_from_file_location('agro_icons', os.path.join(APP_DIR, 'icons.py'))
icons = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(icons)


def main():
    if not os.path.exists(FONT):
        print(f'{FONT} not found. Install SF Pro from https://developer.apple.com/fonts/ and run this again.')
        return 1

    font = TTFont(FONT)
    cmap = font.getBestCmap()
    glyphs = font.getGlyphSet()
    upm = font['head'].unitsPerEm
    ascent, descent = font['hhea'].ascent, -font['hhea'].descent
    os.makedirs(icons.ICON_DIR, exist_ok=True)

    for name, code in icons.SYMBOLS.items():
        glyph_name = cmap.get(code)
        if glyph_name is None:
            print(f'skipped {name}: U+{code:X} is not in this version of SF Pro')
            continue
        pen = SVGPathPen(glyphs)
        glyphs[glyph_name].draw(pen)
        advance = glyphs[glyph_name].width

        # Sized in em with the font's own line metrics, so an icon sits in a line of
        # text exactly as the character would: same size, same baseline.
        svg = (
            f'<svg class="sf" xmlns="http://www.w3.org/2000/svg" aria-hidden="true" '
            f'viewBox="0 {-ascent} {advance} {ascent + descent}" '
            f'width="{advance / upm:.3f}em" height="{(ascent + descent) / upm:.3f}em" '
            f'style="vertical-align: {-descent / upm:.3f}em">'
            f'<path transform="scale(1,-1)" d="{pen.getCommands()}"/></svg>'
        )
        with open(os.path.join(icons.ICON_DIR, f'{name}.svg'), 'w') as f:
            f.write(svg)

    print(f'Wrote {len(icons.SYMBOLS)} icons to {os.path.normpath(icons.ICON_DIR)}.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
