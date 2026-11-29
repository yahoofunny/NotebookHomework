"""Raster typography and ink compositing for notebook pages."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import random

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

SCALE = 2
PEN = (63, 56, 50)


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


@lru_cache(maxsize=64)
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


def bounded_normal(rng, sigma, limit):
    return max(-limit, min(limit, rng.gauss(0, sigma)))


def natural_text_tile(original, varied, size, font, rng, spacing=None, *,
                      steady=False, reference_motion=False, vertical_offset=None, tracking=0.):
    layers = []
    face = face_at(font, size)
    advance = 0.0
    previous_han = None
    drift = 0.0
    rhythm = 0.0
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
            rhythm *= .38
            continue
        chinese = is_han(source)
        glyph_size = size
        if chinese:
            if reference_motion:
                rhythm = .72*rhythm+bounded_normal(rng, .47, .85)
                variation = .018 + .024*rhythm + bounded_normal(rng, .048, .10)
                glyph_size = round(size*(1+variation))
            else:
                glyph_size = round(size*rng.uniform(.962, 1.038))
        else:
            rhythm *= .48
        mark, bearing, top = text_tile(glyph, glyph_size, font)
        left = round(advance)+bearing
        if chinese:
            if reference_motion:
                direction = .92*rhythm + bounded_normal(rng, .94, 2.)
                width = round(mark.width*(1.025+.062*rhythm+bounded_normal(rng, .030, .066)))
                left -= (width-mark.width)//2
                mark = mark.resize((width, mark.height), Image.Resampling.BICUBIC)
                shear = .033*rhythm + bounded_normal(rng, .036, .078)
                half_shift = shear*(mark.height-1)/2
                extra = round(abs(half_shift))
                if extra:
                    mark = mark.transform((width+2*extra, mark.height), Image.Transform.AFFINE,
                                          (1, -shear, half_shift-extra, 0, 1, 0), Image.Resampling.BICUBIC)
                    left -= extra
                mark = Image.blend(mark, mark.filter(ImageFilter.MaxFilter(3)), .24)
            else:
                tilt = 1.1 if steady else 2.3
                direction = rng.uniform(-tilt, tilt)
            turned = mark.rotate(direction, resample=Image.Resampling.BICUBIC, expand=True)
            left -= (turned.width-mark.width)//2
            top -= (turned.height-mark.height)//2
            if reference_motion:
                drift = .52*drift + bounded_normal(rng, .78, 1.65)
                top += round(drift*SCALE)
            else:
                height_change = .65 if steady else 1.10
                top += round(rng.uniform(-height_change, height_change)*SCALE)
            mark = turned
        if vertical_offset is not None:
            top += vertical_offset(source, glyph_size)
        bounds = mark.getbbox()
        if spacing and previous_han and bounds:
            previous, previous_right, previous_height = previous_han
            if chinese:
                current_height = bounds[3]-bounds[1]
                low, typical, high = spacing['typical_ratios']
                ratio = spacing['pair_ratios'].get(previous+source)
                if ratio is None:
                    ratio = rng.triangular(low, high, typical)
                gap = ratio*(previous_height+current_height)/2
                if reference_motion:
                    gap += (1.9*rhythm + bounded_normal(rng, .92, 2.15))*SCALE
                gap = max(.75*SCALE, gap+tracking) if tracking else max(1.4*SCALE, gap)
                adjusted = round(previous_right+gap-bounds[0])
                advance += adjusted-left
                left = adjusted
            elif source in '，、。；：':
                adjusted = round(previous_right+2.1*SCALE-bounds[0])
                advance += adjusted-left
                left = adjusted
        layers.append((mark, left, top))
        advance += face.getlength(glyph)+tracking
        if chinese:
            advance += rng.uniform(-.95, 1.05)*SCALE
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
