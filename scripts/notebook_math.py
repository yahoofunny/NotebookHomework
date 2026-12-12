"""Render formulas with the same notebook font used for text."""
from itertools import accumulate
from pathlib import Path
import random
import re

import numpy as np
from matplotlib import font_manager, rcParams
from matplotlib.mathtext import MathTextParser
from PIL import Image, ImageDraw, ImageOps

from notebook_layout import face_at


PMOD = re.compile(r'\\pmod(?![A-Za-z])[ \t]*(?:\{([^{}]+)\}|(\\[A-Za-z]+|[A-Za-z0-9]+))')
MATRIX = re.compile(r'\\begin\{(pmatrix|bmatrix|Bmatrix|vmatrix|Vmatrix|matrix)\}')
ENVIRONMENT = re.compile(r'\\(?:begin|end)\{[A-Za-z]+\}')


class MatrixError(ValueError):
    """A matrix environment written where the formula layout cannot set it."""


CELL_BREAK = re.compile(ENVIRONMENT.pattern+r'|\\\\(?:\[[^\]]*\])?|&')
MATH_LEFT = re.compile(r'\\left(?![A-Za-z])')
MATH_RIGHT = re.compile(r'\\right(?![A-Za-z])')
FRACTION = re.compile(r'\\[dt]?frac(?![A-Za-z])')
MATH_SPACES = re.compile(r'\\qquad|\\quad|\\;|\\:|\\,|\\!|\\ |\s|~')
LEADING_SPACES = re.compile(r'(?:'+MATH_SPACES.pattern+r')+')
TRAILING_SPACES = re.compile(LEADING_SPACES.pattern+r'$')
SPACE_WIDTHS = {r'\qquad': 1.8, r'\quad': .9, r'\;': .22, r'\:': .18, r'\,': .12, r'\!': -.12, r'\ ': .25}
PAD = 18
MATRIX_GAP = .16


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
    if MATRIX.search(expr):
        def typeset(fragment, font_size):
            return math_tile(fragment, parser, font_size, font_path=font_path, choose=choose,
                             with_placement=True, vertical_offset=vertical_offset,
                             horizontal_offset=horizontal_offset)

        return matrix_formula(expr, size, typeset, with_placement)
    if r'\begin' in expr or r'\end' in expr:
        raise MatrixError('只支持 pmatrix、bmatrix、Bmatrix、vmatrix、Vmatrix 和 matrix 矩阵环境，'
                          r'且 \begin 与 \end 要成对出现。')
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


def matrix_end(expression, start):
    """Return the \\end token closing the matrix environment that begins at start, if any."""
    depth = 1
    while depth and (token := ENVIRONMENT.search(expression, start)):
        depth += -1 if token[0].startswith(r'\end') else 1
        start = token.end()
    return token if not depth else None


def matrix_pieces(expression):
    """Yield a formula as matrix environments together with the fragments around them."""
    cursor = 0
    while match := MATRIX.search(expression, cursor):
        if expression[cursor:match.start()].strip():
            yield expression[cursor:match.start()], None, None
        if (closing := matrix_end(expression, match.end())) is None:
            raise MatrixError(r'\begin{'+match[1]+r'} 缺少配对的 \end。')
        yield None, match[1], expression[match.end():closing.start()]
        cursor = closing.end()
    if expression[cursor:].strip():
        yield expression[cursor:], None, None


def matrix_cells(body):
    """Split a matrix body into rows of cells, keeping nested environments whole."""
    rows, cells = [], []
    depth = start = 0
    for token in CELL_BREAK.finditer(body):
        if token[0].startswith((r'\begin', r'\end')):
            depth += -1 if token[0].startswith(r'\end') else 1
        elif not depth:
            cells.append(body[start:token.start()].strip())
            if token[0] != '&':
                rows.append(cells)
                cells = []
            start = token.end()
    cells.append(body[start:].strip())
    return [*rows, cells]


def space_width(spaces):
    """Total the spacing commands of one edge of a fragment in em."""
    return sum(SPACE_WIDTHS.get(space, 0.) for space in re.findall(MATH_SPACES, spaces[0])) if spaces else 0.


def edge_spaces(text):
    """Cut the spacing commands off both ends of a fragment and give their widths in em."""
    before, after = LEADING_SPACES.match(text), TRAILING_SPACES.search(text)
    core = text[before.end() if before else 0:after.start() if after else len(text)]
    return space_width(before), space_width(after), core.strip()


def cut_off(text):
    """Tell whether a matrix was cut out of the group or fence a fragment was part of."""
    return (text.count('{')-text.count(r'\{') != text.count('}')-text.count(r'\}')
            or len(MATH_LEFT.findall(text)) != len(MATH_RIGHT.findall(text)))


def matrix_formula(expression, size, typeset, with_placement=False):
    """Write the matrix environments of a formula beside its other parts on one baseline."""
    layers = []
    x = PAD
    equal, trailing = None, 0.
    for text, kind, body in matrix_pieces(expression):
        x += round(trailing*size)
        trailing = 0.
        if kind:
            tile, top = matrix_grid(kind, body, size, typeset)
        else:
            before, trailing, text = edge_spaces(text)
            x += round(before*size)
            if not text:
                continue
            if cut_off(text):
                raise MatrixError('矩阵环境不能写在 \\left…\\right、\\frac 或上下标里面。')
            tile, top, first = typeset(text, size)
            if equal is None:
                equal = None if first is None else x+first
        layers.append((tile, x, top))
        x += tile.width+round(size*MATRIX_GAP)
    top = min(y for _, _, y in layers)
    bottom = max(y+tile.height for tile, _, y in layers)
    tile = Image.new('L', (x+PAD, bottom-top))
    for part, left, y in layers:
        max_paste(tile, part, (left, y-top))
    bounds = tile.getbbox()
    if bounds is None:
        raise ValueError('矩阵公式没有生成笔画。')
    cropped = tile.crop(bounds)
    if with_placement:
        return cropped, bounds[1]+top, None if equal is None else equal-bounds[0]
    return cropped


def matrix_grid(kind, body, size, typeset):
    """Set the cells of one matrix in shared columns on one math axis, inside its delimiters."""
    rows = [row for row in matrix_cells(body) if any(row)]
    if not rows:
        raise MatrixError('矩阵里没有元素。')
    if any(len(row) != len(rows[0]) for row in rows):
        raise MatrixError('矩阵各行的列数不一致。')
    fractions = FRACTION.search(body) is not None
    font_size = max(6, round(size*(.78 if fractions else .88)))
    cells = [[typeset(cell, font_size) if cell else None for cell in row] for row in rows]
    widths = [max((cell[0].width for cell in column if cell), default=0) for column in zip(*cells)]
    above = [max((-cell[1] if cell else round(font_size*.72)) for cell in row) for row in cells]
    below = [max((cell[0].height+cell[1] if cell else round(font_size*.08)) for cell in row)
             for row in cells]
    gap_x, gap_y = round(size*(.26 if fractions else .3)), round(size*.12)
    tops = [0, *accumulate(up+down+gap_y for up, down in zip(above, below, strict=True))]
    height = tops[-2]+above[-1]+below[-1]
    bow, inner = round(size*.24), round(size*.2)
    side = bow+inner if kind != 'matrix' else 0
    pad = round(size*.06)
    tile = Image.new('L', (sum(widths)+(len(widths)-1)*gap_x+2*side, height+2*pad))
    for row, top, rise in zip(cells, tops, above):
        left = side
        for cell, width in zip(row, widths, strict=True):
            if cell:
                mark, offset, _ = cell
                max_paste(tile, mark, (left+(width-mark.width)//2, pad+top+rise+offset))
            left += width+gap_x
    if side:
        top, span = pad-round(size*.03), height+2*round(size*.03)
        draw_delimiters(ImageDraw.Draw(tile), kind, size, tile.width, top, span, bow,
                        random.Random(f'matrix/{kind}/{body}/{size}'))
    return tile, -pad-round(height/2+size*.25)


def draw_delimiters(draw, kind, size, width, top, height, bow, rng):
    """Stroke a pair of hand-drawn delimiters in the margins beside the matrix cells."""
    stroke = max(2, round(size*.05))
    if kind in ('pmatrix', 'Bmatrix'):
        left = brace(top, height, bow) if kind == 'Bmatrix' else parenthesis(top, height, bow, size, rng)
        outlines = [left, [(width-x, y) for x, y in left]]
    else:
        reach = bow*.75 if kind == 'bmatrix' else 0
        outlines = [[(x+direction*reach, top), (x, top), (x, top+height), (x+direction*reach, top+height)]
                    for x, direction in ((bow*.5, 1), (width-bow*.5, -1))]
    for points in outlines:
        draw.line(points, fill=245, width=stroke, joint='curve')


def parenthesis(top, height, bow, size, rng):
    points = []
    for step in range(11):
        t = step/10
        x, y = bow*.08+bow*.87*(2*t-1)**2, top+t*height
        if 0 < step < 10:
            x += rng.uniform(-1, 1)*size*.008
            y += rng.uniform(-1, 1)*size*.008
        points.append((x, y))
    return points


def brace(top, height, bow):
    """Bend two lobes into the middle point of a curly brace."""
    lobes = ((1, 0, .45, 0, .15, .10, .15, .28), (.15, .28, .15, .40, .45, .44, .95, .5),
             (.95, .5, .45, .56, .15, .60, .15, .72), (.15, .72, .15, .90, .45, 1, 1, 1))
    points = []
    for x0, y0, x1, y1, x2, y2, x3, y3 in lobes:
        for t in np.linspace(0, 1, 9)[bool(points):]:
            u = 1-t
            points.append(((u**3*x0+3*u*u*t*x1+3*u*t*t*x2+t**3*x3)*bow,
                           top+(u**3*y0+3*u*u*t*y1+3*u*t*t*y2+t**3*y3)*height))
    return points
