"""Render formulas with the same notebook font used for text."""
from pathlib import Path

import numpy as np
from matplotlib import font_manager, rcParams
from matplotlib.mathtext import MathTextParser
from PIL import Image, ImageDraw, ImageOps

from notebook_layout import face_at


def prepare_math(font_path):
    font_manager.fontManager.addfont(str(font_path))
    name = font_manager.FontProperties(fname=str(font_path)).get_name()
    parameters = {f'mathtext.{key}':name for key in ('rm','it','bf','bfit','cal','sf','tt')}
    rcParams.update({'mathtext.fontset':'custom', 'mathtext.fallback':'stix', **parameters})
    return MathTextParser('path')


def max_paste(target, mark, position):
    x, y = position
    bounds = (x, y, x+mark.width, y+mark.height)
    target.paste(Image.fromarray(np.maximum(np.asarray(target.crop(bounds)), np.asarray(mark))), (x, y))


def math_tile(expr, parser, size=53, *, font_path, choose=None, with_placement=False, vertical_offset=None):
    prop = font_manager.FontProperties(fname=str(font_path), size=size)
    parsed = parser.parse('$'+expr+'$', dpi=72, prop=prop)
    pad = 18
    baseline = round(parsed.height - parsed.depth)+pad
    layers = []
    equal_x = None
    for font, pixels, code, _, x, y in parsed.glyphs:
        path = Path(font.fname)
        glyph_size = max(5, round(pixels))
        face = face_at(path, glyph_size)
        char = chr(code)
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
        top = baseline-round(y)+t-2
        if vertical_offset is not None:
            top += vertical_offset(char, glyph_size)
        if char == '=' and equal_x is None:
            equal_x = round(x)+pad
        layers.append((mask, left, top))
    width = max(round(parsed.width)+pad*2, max((x+img.width for img,x,y in layers), default=0)+pad)
    height = max(round(parsed.height)+pad*2, max((y+img.height for img,x,y in layers), default=0)+pad)
    if any(x < 0 or y < 0 for _,x,y in layers):
        raise ValueError('公式字形超出排版边界。')
    tile = Image.new('L', (width, height))
    for image,x,y in layers:
        max_paste(tile, image, (x,y))
    draw = ImageDraw.Draw(tile)
    for x,y,w,h in parsed.rects:
        top = baseline-y-h
        left, right, bar_y = round(pad+x), round(pad+x+w), round(top+h/2)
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
        return cropped, bounds[1]-baseline, None if equal_x is None else equal_x-bounds[0]
    return cropped
