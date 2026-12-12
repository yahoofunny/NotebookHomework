"""Raster typography and ink compositing for notebook pages."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import random

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from notebook_words import han_word_starts

SCALE = 2
PEN = (63, 56, 50)
CLOSE_MARKS = '，。！？；：、）】》〉」』”’'
COMPACT_MARKS = CLOSE_MARKS+'（《〈【「『“‘'
CLAUSE_MARKS = '，。！？；：、'
CHECK_MARKS = '✓✔'
SUBSCRIPT_DIGITS = '₀₁₂₃₄₅₆₇₈₉'
SUPERSCRIPT_DIGITS = '⁰¹²³⁴⁵⁶⁷⁸⁹'
SCRIPT_DIGITS = {**dict(zip(SUBSCRIPT_DIGITS, '0123456789', strict=True)),
                 **dict(zip(SUPERSCRIPT_DIGITS, '0123456789', strict=True))}


def is_han(char):
    return '\u3400' <= char <= '\u9fff' or '\U00020000' <= char <= '\U000323af'


def varying_text(text, records):
    counts = {}
    rendered = []
    for char in text:
        options = [char, *records.get(char, {}).get('alternates', [])]
        step = counts.get(char, 0)
        rendered.append(options[step % len(options)])
        counts[char] = step+1
    return ''.join(rendered)


@lru_cache(maxsize=4)
def font_data(font):
    return Path(font).read_bytes()


@lru_cache(maxsize=16)
def face_at(font, size):
    return ImageFont.truetype(BytesIO(font_data(font)), size)


def text_tile(text, size, font):
    face = face_at(font, size)
    left, top, right, bottom = face.getbbox(text, anchor='ls')
    padding = 3
    tile = Image.new('L', (right-left+padding*2, bottom-top+padding*2))
    ImageDraw.Draw(tile).text((padding-left, padding-top), text, font=face,
                              anchor='ls', fill=255)
    return tile, left-padding, top-padding


@lru_cache(maxsize=512)
def glyph_tile(char, size, font):
    """Return a shared read-only glyph mask and its advance; transform copies only."""
    tile, left, top = text_tile(char, size, font)
    return tile, left, top, face_at(font, size).getlength(char)


def bounded_normal(rng, sigma, limit):
    return max(-limit, min(limit, rng.gauss(0, sigma)))


def symbol_tile(char, size, font):
    """Write common annotation marks when the selected font lacks their outlines."""
    if char in CHECK_MARKS:
        width, height = round(size*.61), round(size*.49)
        tile = Image.new('L', (width, height))
        points = [(round(x*width), round(y*height)) for x, y in
                  ((.10, .51), (.26, .63), (.38, .86), (.62, .46), (.90, .12))]
        stroke = max(1, round(size*(.047 if char == '✔' else .032)))
        ImageDraw.Draw(tile).line(points, fill=255, width=stroke, joint='curve')
        return tile, round(size*.04), -round(size*.51), round(size*.69)

    subscript = char in SUBSCRIPT_DIGITS
    digit = SCRIPT_DIGITS[char]
    small_size = max(1, round(size*.66))
    tile, left, top = text_tile(digit, small_size, font)
    shift = round(size*(.14 if subscript else -.36))
    return tile, left, top+shift, face_at(font, small_size).getlength(digit)


def natural_text_tile(original, varied, size, font, rng, spacing=None, *,
                      steady=False, reference_motion=False, vertical_offset=None, tracking=0.,
                      missing_symbols=(), spacing_variation=0., glyph_fonts=None, horizontal_offset=None):
    layers = []
    face = face_at(font, size)
    advance = 0.0
    previous_han = None
    previous_ink_edge = None
    word_starts = han_word_starts(original) if reference_motion else ()
    low, typical, high = spacing['typical_ratios'] if spacing else (.03, .145, .27)
    pair_ratios = spacing['pair_ratios'] if spacing else {}
    cadence = 0.
    phrase_gap = 0.
    for index, (source, glyph) in enumerate(zip(original, varied, strict=True)):
        if source.isspace():
            gap = face.getlength(glyph)
            if reference_motion and source == ' ' and 0 < index < len(original)-1:
                previous, following = original[index-1], original[index+1]
                if not previous.isspace() and not following.isspace() and (
                        is_han(previous) or is_han(following)):
                    gap = min(gap, size*.16)
            advance += gap
            previous_han = None
            previous_ink_edge = None
            continue
        chinese = is_han(source)
        new_word = index in word_starts
        glyph_size = size
        if chinese and not reference_motion:
            glyph_size = round(size*rng.uniform(.962, 1.038))
        selected_font = glyph_fonts[index] if glyph_fonts is not None else font
        if source in missing_symbols:
            mark, bearing, top, glyph_advance = symbol_tile(source, glyph_size, selected_font)
        else:
            mark, bearing, top, glyph_advance = glyph_tile(glyph, glyph_size, selected_font)
        left = round(advance)+bearing
        if chinese and not reference_motion:
            tilt = 1.1 if steady else 2.3
            direction = rng.uniform(-tilt, tilt)
            turned = mark.rotate(direction, resample=Image.Resampling.BICUBIC, expand=True)
            left -= (turned.width-mark.width)//2
            top -= (turned.height-mark.height)//2
            height_change = .65 if steady else 1.10
            top += round(rng.uniform(-height_change, height_change)*SCALE)
            mark = turned
        if vertical_offset is not None:
            top += vertical_offset(source, glyph_size)
        bounds = mark.getbbox()
        if reference_motion and bounds and source in COMPACT_MARKS:
            # Write the mark near the ink beside it instead of reserving a full-width cell.
            if source in CLOSE_MARKS and previous_ink_edge is not None:
                left = previous_ink_edge+round(size*.056)
            else:
                left = round(advance+size*(.025 if source in CLOSE_MARKS else .055))
            mark = mark.crop(bounds)
            layers.append((mark, left, top+bounds[1]))
            previous_ink_edge = left+mark.width
            advance = previous_ink_edge+size*(.18 if source in CLAUSE_MARKS else .088)+tracking
            previous_han = None
            continue
        if (spacing or reference_motion) and previous_han and bounds:
            previous, previous_right, previous_height = previous_han
            if chinese:
                current_height = bounds[3]-bounds[1]
                ratio = pair_ratios.get(previous+source)
                if reference_motion:
                    wiggle = (rng.uniform(-.055, .065) if rng.random() < .32
                              else bounded_normal(rng, .009, .018))
                    word_space = .039 if new_word else -.026
                    if ratio is not None:
                        word_space *= .5
                    base_ratio = typical if ratio is None else ratio
                    gap = base_ratio*(previous_height+current_height)/2+size*(word_space+wiggle)
                    if spacing_variation:
                        # A short word keeps one rhythm; a new word may pause or tighten.
                        # Change gaps only, preserving the reviewed glyph outlines.
                        if new_word:
                            phrase_gap = rng.triangular(-.025, .10, .02)
                        cadence = .72*cadence+.28*rng.uniform(-.045, .045)
                        gap += size*spacing_variation*(cadence+(phrase_gap if new_word else -.012))
                else:
                    base_ratio = rng.triangular(low, high, typical) if ratio is None else ratio
                    gap = base_ratio*(previous_height+current_height)/2
                gap = max(.75*SCALE, gap+tracking) if tracking else max(1.4*SCALE, gap)
                adjusted = round(previous_right+gap-bounds[0])
                advance += adjusted-left
                left = adjusted
            elif source in '，、。；：':
                adjusted = round(previous_right+2.1*SCALE-bounds[0])
                advance += adjusted-left
                left = adjusted
        if horizontal_offset is not None:
            left += horizontal_offset(source, glyph_size)
            if bounds and previous_ink_edge is not None:
                minimum_gap = max(1, round(glyph_size/59))
                left = max(left, previous_ink_edge+minimum_gap-bounds[0])
        layers.append((mark, left, top))
        advance += glyph_advance+tracking
        if chinese:
            advance += rng.uniform(-.95, 1.05)*SCALE
        previous_ink_edge = left+bounds[2] if bounds else None
        previous_han = (source, left+bounds[2], bounds[3]-bounds[1]) if chinese and bounds else None

    left = min(x for _, x, _ in layers)
    top = min(y for _, _, y in layers)
    right = max(x+mask.width for mask, x, _ in layers)
    bottom = max(y+mask.height for mask, _, y in layers)
    line = Image.new('L', (right-left, bottom-top))
    for mask, x, y in layers:
        line.paste(mask, (x-left, y-top), mask.point(lambda value: 255 if value else 0))
    return line, left, top


class PreviewSheet:
    def __init__(self, paper, rules, records, font, edition, spacing, *, reference_motion=False):
        self.paper = paper
        self.rules = rules
        self.records = records
        self.font = font
        self.edition = edition
        self.spacing = spacing
        self.reference_motion = reference_motion
        self.mask = Image.new('L', paper.size)

    def put(self, tile, left, top):
        first = max(0, int(np.floor(top.min()))-1)
        last = min(self.paper.height, int(np.ceil(top.max()+tile.height))+1)
        x, y = np.meshgrid(np.arange(tile.width, dtype=np.float32),
                           np.arange(first, last, dtype=np.float32))
        warped = cv2.remap(np.asarray(tile), x, y-top.astype(np.float32),
                           cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        layer = Image.fromarray(warped)
        self.mask.paste(layer, (left, first), layer.point(lambda alpha: 255 if alpha else 0))

    def lines(self, rows):
        """Use one baseline per ruled row and cycle the recorded glyph alternates."""
        all_text = '\n'.join(row[2] for row in rows)
        texts = varying_text(all_text, self.records).splitlines()
        for (row, x, original), text in zip(rows, texts, strict=True):
            if self.edition > 1 and any(is_han(char) for char in original):
                rng = random.Random(f'{row}/{original}')
                tile, bearing, top = natural_text_tile(
                    original, text, 30*SCALE, self.font, rng, self.spacing,
                    steady=self.edition == 4, reference_motion=self.reference_motion)
            else:
                tile, bearing, top = text_tile(text, 30*SCALE, self.font)
            left = x*SCALE + bearing
            if self.reference_motion:
                line_rng = random.Random(f'line/{row}/{original}')
                left += round(bounded_normal(line_rng, 3.2, 6)*SCALE)
                top += round(bounded_normal(line_rng, 1, 1.9)*SCALE)
            if left + tile.width > 665*SCALE:
                raise ValueError(f'Line {row} overflows the notebook')
            baseline = self.rules[row+1][left:left+tile.width] - 10*SCALE
            self.put(tile, left, baseline+top)

    def block(self, tile, row, slots, x, *, source_scale=1):
        if ink := tile.getbbox():
            tile = tile.crop(ink)
        left = x*SCALE
        right = 665*SCALE
        height = np.min((self.rules[row+slots]-self.rules[row])[left:right]) - 12*SCALE
        ratio = min(SCALE/source_scale, height/tile.height, (right-left)/tile.width)
        tile = tile.resize((round(tile.width*ratio), round(tile.height*ratio)), Image.Resampling.LANCZOS)
        end = left + tile.width
        middle = (self.rules[row][left:end] + self.rules[row+slots][left:end])/2
        self.put(tile, left, middle-tile.height/2)

    def save(self, path):
        alpha = self.mask.point(lambda value: min(255, round(value*255/235)))
        if self.reference_motion:
            alpha = alpha.filter(ImageFilter.GaussianBlur(.36))
        result = Image.composite(Image.new('RGB', self.paper.size, PEN), self.paper, alpha)
        result.save(path, optimize=not self.reference_motion)
