"""Render formulas with the same notebook font used for text."""
from pathlib import Path
import re

import numpy as np
from matplotlib import font_manager, rcParams
from matplotlib.mathtext import MathTextParser
from PIL import Image, ImageDraw, ImageOps

from notebook_layout import face_at


PMOD = re.compile(r'\\pmod(?![A-Za-z])[ \t]*(?:\{([^{}]+)\}|(\\[A-Za-z]+|[A-Za-z0-9]+))')


def prepare_math(font_path):
    path = str(Path(font_path).resolve())
    if not any(str(Path(entry.fname).resolve()) == path for entry in font_manager.fontManager.ttflist):
        font_manager.fontManager.addfont(path)
    name = font_manager.FontProperties(fname=path).get_name()
    parameters = {f'mathtext.{key}':name for key in ('rm','it','bf','bfit','cal','sf','tt')}
    rcParams.update({'mathtext.fontset':'custom', 'mathtext.fallback':'stix', **parameters})
    return MathTextParser('path')


def max_paste(target, mark, position):
    x, y = position
    bounds = (x, y, x+mark.width, y+mark.height)
    target.paste(Image.fromarray(np.maximum(np.asarray(target.crop(bounds)), np.asarray(mark))), (x, y))


def math_tile(expr, parser, size=53, *, font_path, choose=None, with_placement=False,
              vertical_offset=None, horizontal_offset=None):
    expr = PMOD.sub(lambda match: r'\;(\mathrm{mod}\ '+(match[1] or match[2])+')', expr)
    prop = font_manager.FontProperties(fname=str(font_path), size=size)
    parsed = parser.parse('$'+expr+'$', dpi=72, prop=prop)
    pad = 18
    baseline = round(parsed.height - parsed.depth)+pad
    layers = []
    equal_x = None
    for font, pixels, code, _, x, y in parsed.glyphs:
        path = Path(font.fname)
        glyph_size = max(5, round(pixels))
        char = chr(code)
        selected_font = choose.font_for(char) if choose and path == font_path and choose.fonts else path
        face = face_at(selected_font, glyph_size)
        l, t, r, b = face.getbbox(char, anchor='ls')
        if r <= l or b <= t:
            continue
        mask = Image.new('L', (r-l+4, b-t+4))
        ImageDraw.Draw(mask).text((2-l, 2-t), char, font=face, anchor='ls', fill=255)
        if choose and path == font_path:
            glyph = choose(char)
            original = mask.getbbox()
            if glyph != char and original:
                source = face.getmask(glyph, mode='L')
                alternative = Image.frombytes('L', source.size, bytes(source))
                if bounds := alternative.getbbox():
                    w, h = original[2]-original[0], original[3]-original[1]
                    alternative = ImageOps.contain(alternative.crop(bounds), (w, h), Image.Resampling.LANCZOS)
                    mask = Image.new('L', mask.size)
                    mask.paste(alternative, (original[0]+(w-alternative.width)//2,
                                             original[3]-alternative.height))
        left = round(x)+l+pad-2
        if horizontal_offset is not None:
            left += horizontal_offset(char, glyph_size)
        top = baseline-round(y)+t-2
        if vertical_offset is not None:
            top += vertical_offset(char, glyph_size)
        if char == '=' and equal_x is None:
            equal_x = round(x)+pad
        layers.append((mask, left, top))
    width = max(round(parsed.width)+pad*2, max((x+img.width for img,x,y in layers), default=0)+pad)
    height = max(round(parsed.height)+pad*2, max((y+img.height for img,x,y in layers), default=0)+pad)
    # Handwriting glyphs can extend past the parsed math box, such as the hook of j.
    shift_x = max(0, -min((x for _, x, _ in layers), default=0))
    shift_y = max(0, -min((y for _, _, y in layers), default=0))
    baseline += shift_y
    tile = Image.new('L', (width+shift_x, height+shift_y))
    for image,x,y in layers:
        max_paste(tile, image, (x+shift_x, y+shift_y))
    draw = ImageDraw.Draw(tile)
    for x,y,w,h in parsed.rects:
        top = baseline-y-h
        left, right, bar_y = round(pad+x)+shift_x, round(pad+x+w)+shift_x, round(top+h/2)
        points = [(left, bar_y), (right, bar_y)]
        if with_placement and w >= 60:
            rise = min(4, round(w/60))
            points = [(left, bar_y+rise//2), ((left+right)//2, bar_y), (right, bar_y-rise)]
        draw.line(points, fill=248, width=max(2, round(h*.88)), joint='curve')
    bounds = tile.getbbox()
    if bounds is None:
        raise ValueError('公式没有生成笔画。')
    cropped = tile.crop(bounds)
    if with_placement:
        return cropped, bounds[1]-baseline, None if equal_x is None else equal_x+shift_x-bounds[0]
    return cropped
