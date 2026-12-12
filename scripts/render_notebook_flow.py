"""Write a UTF-8 page on the notebook photo with continuous vertical spacing."""

import argparse
from collections import Counter
from dataclasses import dataclass, fields
from itertools import accumulate, islice
import json
from pathlib import Path
import random
import re

import cv2
import numpy as np
from PIL import Image, ImageFilter
from fontTools.ttLib import TTFont

from notebook_layout import CHECK_MARKS, CLAUSE_MARKS, SCRIPT_DIGITS, PreviewSheet, is_han, natural_text_tile
from notebook_words import han_word_starts
from notebook_font_bank import font_bank, prepare_fonts
import notebook_math


SUPERSAMPLE = 3
OUTPUT = Path(__file__).resolve().parents[1]/'字库验收'/'按样张全量版'
EVERYDAY_OUTPUT = OUTPUT/'日常笔迹版'
EVERYDAY_STEM = 'NotebookPen-Example-Everyday-Regular'
STEM = 'NotebookPen-Example-Complete-Regular'
PEN = (69, 61, 54)
FORMULA = re.compile(r'\$([^$]+)\$')
SUBQUESTION = re.compile(r'^[（(][0-9]+[)）]')
TEXT_TOKEN = re.compile(r'\$[^$]+\$|[A-Za-z0-9_]+(?:[.\-][A-Za-z0-9_]+)*|[^\S\n]+|.')
BREAK_PAGE = re.compile(r'<!--\s*pagebreak\s*-->|\\newpage\b|\f')
OPENING = '（([《〈【「『“‘'
CLOSING = '，。；、！？：,.!?;:）)]》〉】」』”’％%…'
EQUATION_BREAK = re.compile(
    r'\\(?:pm|mp|leq|geq|approx|neq|ne|equiv|land|lor|wedge|vee|oplus|cap|cup|'
    r'to|rightarrow|Rightarrow|Longrightarrow|leftrightarrow|Leftrightarrow|Longleftrightarrow)'
    r'(?![A-Za-z])|[=+−-]')
MATH_COMMAND = re.compile(r'\\(?:[A-Za-z]+|.)')
MATH_DELIMITER = re.compile(r'\s*(?:\\(?:[A-Za-z]+|.)|.)')


@dataclass(frozen=True)
class FlowSettings:
    font_scale: float = 1.
    letter_spacing: float = 0.
    line_scale: float = 1.
    drift_probability: float = .2
    drift_pixels: float = 3.
    ink_width: float = 0.
    photo_blur: float = 0.
    spacing_variation: float = .65
    font_variation: float = 1.
    horizontal_pixels: float = 1.5

    @classmethod
    def from_values(cls, values):
        if not isinstance(values, dict):
            raise ValueError('排版参数应为对象。')
        ranges = {'font_scale': (.8, 1.2), 'letter_spacing': (-.06, .1),
                  'line_scale': (.82, 1.25), 'drift_probability': (0., 1.), 'drift_pixels': (0., 6.),
                  'ink_width': (-1., 3.), 'photo_blur': (0., 4.), 'spacing_variation': (0., 1.),
                  'font_variation': (0., 1.), 'horizontal_pixels': (0., 4.)}
        defaults = cls()
        parsed = {}
        for field in fields(defaults):
            value = values.get(field.name, getattr(defaults, field.name))
            low, high = ranges[field.name]
            if type(value) not in (float, int) or not low <= value <= high:
                raise ValueError(f'排版参数 {field.name} 需在 {low:g} 到 {high:g} 之间。')
            parsed[field.name] = value
        return cls(**parsed)


@dataclass
class WritingLine:
    ink: Image.Image
    top: float
    kind: str
    indent: float
    equal: float | None
    continues: bool
    starts_paragraph: bool


@dataclass(frozen=True)
class Draft:
    text: str
    number: int
    paragraph: bool
    start: int = 0


@dataclass
class RenderedPage:
    file: Path
    positions: list


class GlyphAlternates:
    def __init__(self, records, seed=None, fonts=(), font_variation=1.):
        self.records = records
        self.seed = seed
        self.counts = Counter()
        self.last = {}
        self.fonts = tuple(fonts)
        self.font_variation = font_variation
        self.font_counts = Counter()
        self.last_fonts = {}

    def font_for(self, char):
        if len(self.fonts) <= 1 or not char.isalnum():
            return self.fonts[0] if self.fonts else None
        self.font_counts[char] += 1
        rng = random.Random(f'{self.seed}/font bank/{char}/{self.font_counts[char]}')
        previous = self.last_fonts.get(char)
        if rng.random() < self.font_variation:
            choices = [index for index in range(len(self.fonts)) if index != previous]
            selected = rng.choice(choices)
        else:
            selected = 0
        self.last_fonts[char] = selected
        return self.fonts[selected]

    def __call__(self, char):
        options = self.records.get(char, {}).get('alternates', [])
        round_number, index = divmod(self.counts[char], len(options)+1)
        self.counts[char] += 1
        if options and is_han(char):
            shapes = [char, *options]
            if self.seed is not None:
                choices = [shape for shape in shapes if shape != self.last.get(char)]
                rng = random.Random(f'{self.seed}/pen shape/{char}/{self.counts[char]}')
                self.last[char] = rng.choice(choices or shapes)
                return self.last[char]
            key = f'pen shape/{char}/{round_number}'
            random.Random(key).shuffle(shapes)
            return shapes[index]
        return options[index-1] if index else char

    def clone(self):
        duplicate = GlyphAlternates(self.records, self.seed, self.fonts, self.font_variation)
        duplicate.counts = self.counts.copy()
        duplicate.last = self.last.copy()
        duplicate.font_counts = self.font_counts.copy()
        duplicate.last_fonts = self.last_fonts.copy()
        return duplicate


def glyph_vertical_offsets(seed, probability=.2, pixels=3.):
    rng = random.Random(seed)

    def shift(char, size):
        if not char.isalnum():
            return 0
        active = rng.random() < probability
        direction = -1 if rng.random() < .5 else 1
        strength = rng.uniform(.020, .042)
        return direction*max(1, round(size*strength*pixels/3)) if active and pixels > 0 else 0

    return shift


def glyph_horizontal_offsets(seed, probability=.2, pixels=1.5):
    rng = random.Random(seed)

    def shift(char, size):
        if not char.isalnum() or rng.random() >= probability or pixels <= 0:
            return 0
        return round(rng.choice((-1, 1))*rng.uniform(.4, 1.)*pixels*size/59)

    return shift


def compose_line(source, number, font, spacing, parser, choose, supported, *, paragraph,
                 vertical_offset=None, horizontal_offset=None, settings=FlowSettings(), seed=None):
    heading = source.startswith('# ')
    if heading:
        source = source[2:]
    display = FORMULA.fullmatch(source)
    kind = 'heading' if heading else 'display' if display else 'body'
    continues = bool(display and EQUATION_BREAK.match(display[1].lstrip()))
    rng = random.Random(seed if seed is not None else f'flow/{number}/{source}')
    base_size = {'heading': 63, 'body': 59, 'display': 68}[kind]
    size = round((base_size + rng.randrange(-2, 3))*settings.font_scale*SUPERSAMPLE)
    equal = None
    layers = []
    advance = 0
    for index, fragment in enumerate(FORMULA.split(source)):
        if not fragment:
            continue
        if index % 2:
            math_size = size if display else round(size*1.02)
            tile, top, math_equal = notebook_math.math_tile(
                fragment, parser, size=math_size, font_path=font, choose=choose, with_placement=True,
                vertical_offset=vertical_offset, horizontal_offset=horizontal_offset)
            if display and math_equal is not None:
                equal = advance + math_equal
            left = 0
        else:
            if '$' in fragment:
                raise ValueError(f'第 {number} 行的公式缺少配对的 $。')
            present = fragment.strip()
            if not present:
                advance += round(size*.115)
                continue
            missing = {char for char in present if ord(char) not in supported}
            unwritable = {char for char in missing if char not in CHECK_MARKS
                          and (char not in SCRIPT_DIGITS or ord(SCRIPT_DIGITS[char]) not in supported)}
            if unwritable:
                raise ValueError(f'第 {number} 行的字库缺字 {"".join(sorted(unwritable))}')
            alternate = ''.join(map(choose, present))
            glyph_fonts = [choose.font_for(char) for char in present] if len(choose.fonts) > 1 else None
            tile, left, top = natural_text_tile(present, alternate, size, font, rng, spacing,
                                              reference_motion=True, vertical_offset=vertical_offset,
                                              tracking=size*settings.letter_spacing, missing_symbols=missing,
                                              spacing_variation=settings.spacing_variation,
                                              glyph_fonts=glyph_fonts, horizontal_offset=horizontal_offset)
            if fragment[0].isspace() and present[0] not in CLOSING:
                advance += round(size*.060)
        x = advance + left
        layers.append((tile, x, top))
        gap = .025
        if index % 2 == 0:
            gap = .13 if present[-1] in CLAUSE_MARKS else .046
            if fragment[-1].isspace():
                gap += .028
        advance = x + tile.width + round(size*gap)
    if not layers:
        raise ValueError(f'第 {number} 行没有可写入的内容。')

    left = min(x for _, x, _ in layers)
    right = max(x + tile.width for tile, x, _ in layers)
    top = min(y for _, _, y in layers)
    bottom = max(y + tile.height for tile, _, y in layers)
    ink = Image.new('L', (right-left, bottom-top))
    for tile, x, y in layers:
        notebook_math.max_paste(ink, tile, (x-left, y-top))
    drawable = ink.getbbox()
    if drawable is None:
        raise ValueError(f'第 {number} 行没有可见笔画。')
    ink = ink.crop(drawable)
    top += drawable[1]
    if equal is not None:
        equal = (equal-left-drawable[0])/SUPERSAMPLE
    elif continues:
        equal = 0.
    ink = ink.resize((round(ink.width/SUPERSAMPLE), round(ink.height/SUPERSAMPLE)), Image.Resampling.LANCZOS)
    if kind == 'display':
        indent = rng.uniform(64, 112)
    elif heading or SUBQUESTION.match(source):
        indent = rng.uniform(-4, 4)
    else:
        indent = rng.uniform(3, 34) if paragraph else rng.uniform(-8, 24)
    return WritingLine(ink, top/SUPERSAMPLE, kind, indent, equal, continues, paragraph)


def source_sections(text):
    text = text.replace(r'\(', '$').replace(r'\)', '$')
    for formula in (r'\\\[([\s\S]*?)\\\]', r'\$\$([\s\S]*?)\$\$'):
        text = re.sub(formula, lambda match: '\n$'+match[1].strip().replace('\n', ' ')+'$\n', text)
    sections = []
    number = 0
    for section in BREAK_PAGE.split(text):
        drafts = []
        paragraph = False
        for raw in section.splitlines():
            number += 1
            if line := raw.strip():
                drafts.append(Draft(line, number, paragraph))
                paragraph = False
            else:
                paragraph = bool(drafts)
        if drafts:
            sections.append(drafts)
    if not sections:
        raise ValueError('书写文本为空。')
    return sections


def equation_parts(expression):
    """Treat grouped terms, fraction arguments and matrices as indivisible at line breaks."""
    depth = 0
    edges = [0]
    index = 0
    while index < len(expression):
        char = expression[index]
        operator = EQUATION_BREAK.match(expression, index)
        if operator:
            if not depth:
                term = expression[edges[-1]:index].strip()
                if term and not term.endswith(('^', '_', r'\not')) and not EQUATION_BREAK.fullmatch(term):
                    edges.append(index)
            index = operator.end()
            continue
        if char == '\\' and (matrix := notebook_math.MATRIX.match(expression, index)):
            # Commas and operators inside a matrix never start a new line.
            closing = notebook_math.matrix_end(expression, matrix.end())
            index = len(expression) if closing is None else closing.end()
            continue
        if char == '\\' and (command := MATH_COMMAND.match(expression, index)):
            index = command.end()
            if command[0] in (r'\left', r'\right'):
                depth = max(0, depth + (1 if command[0] == r'\left' else -1))
                if delimiter := MATH_DELIMITER.match(expression, index):
                    index = delimiter.end()
            continue
        if char in '([{':
            depth += 1
        elif char in ')]}':
            depth = max(0, depth-1)
        elif char == ',' and not depth and expression[index+1:].strip():
            edges.append(index+1)
        index += 1
    edges.append(len(expression))
    return [expression[left:right] for left, right in zip(edges, edges[1:])]


def wrap_draft(draft, width, chooser, compose):
    """Measure candidate lines with the actual font and commit only chosen glyphs."""
    display = FORMULA.fullmatch(draft.text)
    heading = draft.text.startswith('# ')
    body = draft.text[2:] if heading else draft.text
    parts = equation_parts(display[1]) if display else TEXT_TOKEN.findall(body)

    def word_ends():
        starts = han_word_starts(''.join(parts))
        return {index for index, offset in enumerate(accumulate(map(len, parts)), 1) if offset in starts}

    preferred_words = set() if display else word_ends()

    def candidate(first, stop):
        raw = ''.join(parts[first:stop]).strip()
        if not raw:
            return None
        prefix = '# ' if heading and first == 0 else ''
        text = f'${raw}$' if display else prefix+raw
        row = Draft(text, draft.number, draft.paragraph and first == 0, first)
        trial = chooser.clone()
        try:
            ink = compose(row, trial)
        except notebook_math.MatrixError as exc:
            raise ValueError(f'原稿第 {draft.number} 行{exc}') from exc
        if ink.kind == 'display':
            # A formula that leaves no room for its indent starts at the margin.
            ink.indent = min(ink.indent, max(0., width-ink.ink.width))
        if ink.ink.width+max(0, round(ink.indent)) <= width:
            return row, ink, trial
        return None

    first = 0
    while first < len(parts):
        while first < len(parts) and parts[first].isspace():
            first += 1
        if first == len(parts):
            break
        stop = min(len(parts), first+56)
        best = candidate(first, stop)
        if best is None:
            low, high = first+1, stop-1
            stop = first
            while low <= high:
                middle = (low+high)//2
                trial = candidate(first, middle)
                if trial is None:
                    high = middle-1
                else:
                    best, stop = trial, middle
                    low = middle+1
        if best is not None and not display:
            preferred = stop
            remaining = parts[stop:] if 0 < len(parts)-stop <= 5 else ()
            if remaining and not any(part.startswith('$') for part in remaining):
                letters = sum(char.isalnum() for part in remaining for char in part)
                if 0 < letters < 3:
                    preferred = max(first+1, stop-(3-letters))
            elif not heading and stop+5 < len(parts):
                nearby = range(stop, max(first+1, stop-4), -1)
                for ending in nearby:
                    if parts[ending-1] in ('，', '。', '！', '？', '；'):
                        preferred = ending
                        break
                else:
                    preferred = next((ending for ending in nearby if ending in preferred_words), stop)
            while preferred > first:
                head = ''.join(parts[first:preferred]).rstrip()
                tail = ''.join(parts[preferred:preferred+5]).lstrip()
                if head and head[-1] not in OPENING and (not tail or tail[0] not in CLOSING):
                    trial = best if preferred == stop else candidate(first, preferred)
                    if trial is not None:
                        best, stop = trial, preferred
                        break
                preferred -= 1
        if best is None:
            token = parts[first]
            inline = FORMULA.fullmatch(token) if not display else None
            if inline:
                fragments = [f'${part.strip()}$' for part in equation_parts(inline[1])]
            else:
                fragments = list(token) if not display and '$' not in token else []
            if len(fragments) > 1:
                parts[first:first+1] = fragments
                preferred_words = word_ends()
                continue
            message = ('有一段公式无法在可写宽度内排开，可降低字号或在运算符处拆开。'
                       if display or inline else '有一段文字无法在可写宽度内排开。')
            raise ValueError(f'原稿第 {draft.number} 行{message}')
        row, ink, trial = best
        chooser.counts = trial.counts
        chooser.last = trial.last
        chooser.font_counts = trial.font_counts
        chooser.last_fonts = trial.last_fonts
        yield row, ink
        first = stop


def position_on_paper(sheet, guides, width, x, baseline, top, tilt):
    guide = int(np.searchsorted(guides, baseline, side='right')) - 1
    guide = min(max(0, guide), len(guides)-2)
    fraction = (baseline-guides[guide])/(guides[guide+1]-guides[guide])
    region = slice(x, x+width)
    upper, lower = sheet.rules[guide][region], sheet.rules[guide+1][region]
    warped = upper + fraction*(lower-upper)
    drift = np.linspace(0, tilt, width)
    return baseline + .76*(warped-baseline) + top + drift


def guide_costs(sheet, guides, line, x, desired, candidates, tilt):
    """Prefer clear intersections while allowing superscripts and fractions across a rule."""
    ink = np.asarray(line.ink, dtype=np.float32)/255
    strokes = cv2.morphologyEx((ink > .43).astype(np.uint8), cv2.MORPH_OPEN,
                               np.ones((1, 14), dtype=np.uint8))
    distance = (np.arange(line.ink.height) + line.top + 29)/15
    central_ink = 1 + 2.4*np.exp(-.5*distance**2)
    weight = ink*(1+2.5*strokes)*central_ink[:, None]
    columns = np.arange(line.ink.width)
    local_rules = [rule[x:x+line.ink.width] for guide, rule in zip(guides, sheet.rules, strict=True)
                   if candidates[0]+line.top-12 <= guide <= candidates[-1]+line.top+line.ink.height+12]

    def cost(candidate):
        top = position_on_paper(sheet, guides, line.ink.width, x, candidate, line.top, tilt)
        overlap = 0.
        for rule in local_rules:
            center = np.rint(rule-top).astype(int)
            for offset, strength in ((-2,.4), (-1,.75), (0,1.), (1,.75), (2,.4)):
                rows = center+offset
                visible = (0 <= rows) & (rows < line.ink.height)
                overlap += float(weight[rows[visible], columns[visible]].sum())*strength
        return overlap + 1.2*abs(candidate-desired)

    return np.array([cost(candidate) for candidate in candidates])


def choose_baselines(sheet, guides, plans):
    """Plan the whole page so moving a formula cannot compress the next paragraph."""
    previous = np.array([])
    previous_cost = np.array([])
    choices = []
    for index, (line, x, preferred, clearance, tilt) in enumerate(plans):
        radius = 10 if index == 0 else 34
        candidates = preferred + np.arange(-radius, radius+1, 2)
        candidates = candidates[candidates+line.top+line.ink.height <= guides[-1]+3]
        if not len(candidates):
            break
        cost = guide_costs(sheet, guides, line, x, preferred, candidates, tilt)
        if index:
            allowed = candidates[:, None] - previous >= clearance
            movement = np.where(allowed, previous_cost, np.inf)
            parents = np.argmin(movement, axis=1)
            cost += movement[np.arange(len(candidates)), parents]
        else:
            parents = np.zeros(len(candidates), dtype=int)
        if not np.isfinite(cost).any():
            break
        choices.append((candidates, parents))
        previous, previous_cost = candidates, cost
    if not choices:
        raise ValueError('当前公式或文字段的高度超过一页。')

    selected = []
    index = int(previous_cost.argmin())
    for candidates, parents in reversed(choices):
        selected.append(candidates[index])
        index = parents[index]
    return selected[::-1]


def writing_plans(lines, margin, right, guides, settings, *, page_number):
    preferred = guides[2]-20
    last = None
    last_equal = None
    rng = random.Random('notebook writing rhythm' if page_number == 1 else f'notebook writing rhythm/{page_number}')
    plans = []
    for line in lines:
        x = round(margin + line.indent)
        if line.continues and last_equal is not None and line.equal is not None:
            # A term wider than the space before the earlier = starts from the indent instead.
            x = max(x, round(last_equal-line.equal+rng.uniform(-5, 5)))
        x = min(x, right-line.ink.width)
        clearance = 0
        if last is not None:
            pace = 65 if line.continues else 69
            if last.kind == 'heading' or line.starts_paragraph:
                pace += 13
            clearance = max(52, last.top+last.ink.height-line.top+7)
            preferred += max(pace*settings.line_scale+rng.uniform(-7, 8), clearance+3)
        tilt = rng.uniform(-6.5, 8.5)
        plans.append((line, x, preferred, clearance, tilt))
        last = line
        last_equal = x+line.equal if line.kind == 'display' and line.equal is not None else None
    return plans

def adjust_ink_width(mask, width):
    """Expand or narrow the ink mask by a total stroke width in output pixels."""
    if width == 0:
        return mask
    radius = abs(width)/2
    whole = int(radius)
    fraction = radius-whole
    pixels = np.asarray(mask)
    spread = cv2.dilate if width > 0 else cv2.erode

    def adjusted(step):
        diameter = 2*step+1
        element = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (diameter, diameter))
        return spread(pixels, element)

    base = adjusted(whole) if whole else pixels
    if fraction:
        base = cv2.addWeighted(base, 1-fraction, adjusted(whole+1), fraction, 0)
    return Image.fromarray(base)


def finish_page(paper, mask, settings):
    ink = adjust_ink_width(mask, settings.ink_width).filter(ImageFilter.GaussianBlur(.23))
    rendered = Image.composite(Image.new('RGB', paper.size, PEN), paper, ink)
    if settings.photo_blur:
        rendered = rendered.filter(ImageFilter.GaussianBlur(settings.photo_blur))
    return rendered


def render_pages(source, output, font, records_path, example, *, settings=FlowSettings(),
                 glyph_drift=True, first_page_only=False, geometry=None, spacing=None, seed=0):
    """Render pages to the requested PNG and numbered sibling PNGs."""
    records = json.loads(records_path.read_text(encoding='utf-8')) if records_path else {}
    source_text = source.read_text(encoding='utf-8-sig')
    banks = font_bank(font) if settings.font_variation else (font,)
    subsets = prepare_fonts(banks, source_text, records) if len(banks) > 1 else []
    if subsets:
        banks = tuple(item.path for item in subsets)
        font = banks[0]
    if spacing is None and example is not None:
        from build_notebook_font import reference_spacing

        spacing = reference_spacing(example)
    parser = notebook_math.prepare_math(font)
    with TTFont(font, lazy=True) as face:
        supported = set(face.getBestCmap())
    sections = source_sections(source_text)
    if geometry is None:
        from render_notebook_homework import notebook_geometry

        geometry = notebook_geometry()
    paper, rules = geometry
    margin = round(paper.width*.112)
    right = round(paper.width*.887)
    guides = np.array([rule[margin] for rule in rules])
    output.parent.mkdir(parents=True, exist_ok=True)
    chooser = GlyphAlternates(records, seed=seed if settings.spacing_variation or subsets else None,
                              fonts=banks, font_variation=settings.font_variation)
    enabled = glyph_drift and settings.drift_probability > 0 and settings.drift_pixels > 0
    pages = []
    capacity = int((guides[-1]-guides[2]+120)/52)+3

    def compose(draft, alternates):
        row_seed = f'{seed}/{draft.number}/{draft.start}'
        offsets = (glyph_vertical_offsets(f'height/{row_seed}', settings.drift_probability, settings.drift_pixels)
                   if enabled else None)
        horizontal = (glyph_horizontal_offsets(f'width/{row_seed}', settings.drift_probability,
                                               settings.horizontal_pixels)
                      if glyph_drift and settings.horizontal_pixels > 0 else None)
        return compose_line(draft.text, draft.number, font, spacing, parser, alternates, supported,
                            paragraph=draft.paragraph, vertical_offset=offsets, settings=settings,
                            horizontal_offset=horizontal, seed=f'spacing/{row_seed}')

    for section in sections:
        written = (item for draft in section for item in wrap_draft(draft, right-margin, chooser, compose))
        wrapped = list(islice(written, capacity+1))
        while wrapped:
            number = len(pages)+1
            sheet = PreviewSheet(paper, rules, records, font, 4, spacing)
            window = wrapped[:capacity]
            plans = writing_plans([line for _, line in window], margin, right, guides, settings,
                                  page_number=number)
            baselines = choose_baselines(sheet, guides, plans)
            count = len(baselines)
            if count < len(wrapped):
                while count > 1 and (window[count-1][1].kind == 'heading'
                                     or wrapped[count][1].continues):
                    count -= 1
                if count < len(baselines):
                    baselines = choose_baselines(sheet, guides, plans[:count])
            positions = []
            for (draft, line), (_, x, _, _, tilt), baseline in zip(window[:count], plans[:count], baselines, strict=True):
                top = position_on_paper(sheet, guides, line.ink.width, x, baseline, line.top, tilt)
                sheet.put(line.ink, x, top)
                positions.append((draft.number, line.kind, round(baseline, 1), x, line.ink.height))
            rendered = finish_page(paper, sheet.mask, settings)
            path = output if number == 1 else output.with_name(f'{output.stem}_{number:02d}{output.suffix}')
            rendered.save(path)
            pages.append(RenderedPage(path, positions))
            if first_page_only:
                return pages
            del wrapped[:count]
            wrapped.extend(islice(written, capacity+1-len(wrapped)))
    return pages


def render(source, output, font, records_path, example, *, glyph_drift=True):
    pages = render_pages(source, output, font, records_path, example, glyph_drift=glyph_drift)
    return [position for page in pages for position in page.positions]


def default_font():
    everyday = EVERYDAY_OUTPUT/(EVERYDAY_STEM+'.ttf')
    if everyday.is_file() and everyday.with_name('备选笔形.json').is_file():
        return everyday
    return OUTPUT/(STEM+'.ttf')


def main():
    arguments = argparse.ArgumentParser(description=__doc__)
    arguments.add_argument('source', type=Path)
    arguments.add_argument('output', type=Path)
    arguments.add_argument('--font', type=Path)
    arguments.add_argument('--records', type=Path)
    arguments.add_argument('--example', type=Path, default=Path.home()/'Desktop/example')
    arguments.add_argument('--preview', action='store_true', help='只生成第一页')
    arguments.add_argument('--seed', type=int, default=0, help='用相同的随机种子复现字距和单字起伏')
    for field in fields(FlowSettings):
        arguments.add_argument('--'+field.name.replace('_', '-'), type=float, default=field.default)
    args = arguments.parse_args()
    font = (args.font or default_font()).resolve()
    nearby_records = font.with_name('备选笔形.json')
    records = args.records or (nearby_records if nearby_records.is_file() else OUTPUT/'备选笔形.json')
    settings = FlowSettings.from_values(vars(args))
    pages = render_pages(args.source, args.output, font, records, args.example, settings=settings,
                         first_page_only=args.preview, seed=args.seed)
    for number, page in enumerate(pages, 1):
        print(f'第 {number}/{len(pages)} 页，{len(page.positions)} 个书写段。{page.file}')


if __name__ == '__main__':
    main()
