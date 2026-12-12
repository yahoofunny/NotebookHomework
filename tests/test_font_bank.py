"""Exercise multi-font rendering using a tiny synthetic local TrueType font."""

from contextlib import redirect_stdout
import hashlib
from io import StringIO
import json
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fontTools.fontBuilder import FontBuilder
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib import TTFont
from matplotlib import font_manager
from matplotlib.mathtext import MathTextParser
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

from build_font_bank import build_bank
import desktop_notebook as desktop
import notebook_font_bank as banks
import notebook_layout as layout
import notebook_math
import render_notebook_flow as flow


def make_test_font(path):
    """Distinct Latin/digit/Han outlines without external fonts or downloads."""
    codepoints = list(range(32, 127))+[ord('个'), ord('。'), 0xE000]
    mapping = {cp: f'g{cp:04x}' for cp in codepoints}
    order = ['.notdef', *mapping.values()]
    glyphs = {}
    for index, name in enumerate(order):
        pen = TTGlyphPen(None)
        if name != mapping[32]:
            inset = index % 9 * 12
            pen.moveTo((70, 0))
            pen.lineTo((680-inset, 20))
            pen.lineTo((600, 670))
            pen.lineTo((300+inset, 790))
            pen.lineTo((110, 660))
            pen.closePath()
        glyphs[name] = pen.glyph()
    font = FontBuilder(1000, isTTF=True)
    font.setupGlyphOrder(order)
    font.setupCharacterMap(mapping)
    font.setupGlyf(glyphs)
    font.setupHorizontalMetrics({name: (800, 70) for name in order})
    font.setupHorizontalHeader(ascent=850, descent=-150)
    font.setupNameTable({'familyName': 'Notebook Test Local', 'styleName': 'Regular',
                         'uniqueFontIdentifier': 'NotebookTestLocal1',
                         'fullName': 'Notebook Test Local Regular',
                         'psName': 'NotebookTestLocal-Regular'})
    font.setupOS2(sTypoAscender=850, sTypoDescender=-150, usWinAscent=850, usWinDescent=150)
    font.setupPost()
    font.setupMaxp()
    font.save(path)


class FontBankTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = TemporaryDirectory(prefix='notebook-bank-tests-')
        cls.base = Path(cls.folder.name)/'Local.ttf'
        make_test_font(cls.base)
        cls.original = cls.base.read_bytes()
        with redirect_stdout(StringIO()):
            cls.manifest = build_bank(cls.base, cls.base.parent/'variants', count=3)
        cls.fonts = banks.font_bank(cls.base)

    @classmethod
    def tearDownClass(cls):
        # MathText retains FT2Font handles; release them before the temp directory.
        MathTextParser._parse_cached.cache_clear()
        font_manager._get_font.cache_clear()
        layout.face_at.cache_clear()
        layout.font_data.cache_clear()
        layout.glyph_tile.cache_clear()
        banks.subset_font.cache_clear()
        cls.folder.cleanup()

    def test_build_preserves_source_coverage_advances_and_contours(self):
        self.assertEqual(self.base.read_bytes(), self.original)
        self.assertEqual(len(self.fonts), 4)
        data = json.loads(self.manifest.read_text(encoding='utf-8'))
        self.assertEqual(data['source_sha256'], hashlib.sha256(self.original).hexdigest())
        with TTFont(self.base) as original:
            cmap = original.getBestCmap()
            for target in self.fonts[1:]:
                with self.subTest(target=target.name), TTFont(target) as changed:
                    self.assertEqual(cmap, changed.getBestCmap())
                    for char in '0123456789ABX个':
                        name = cmap[ord(char)]
                        self.assertEqual(original['hmtx'][name][0], changed['hmtx'][name][0])
                        self.assertEqual(original['glyf'][name].numberOfContours,
                                         changed['glyf'][name].numberOfContours)
                        self.assertNotEqual(list(original['glyf'][name].coordinates),
                                            list(changed['glyf'][name].coordinates))
        samples = []
        for target in self.fonts:
            mask, _, _, _ = layout.glyph_tile('0', 150, target)
            samples.append((mask.size, mask.tobytes()))
        self.assertEqual(len(set(samples)), 4)

    def test_latin_digits_and_han_reproduce_bank_choices_without_adjacent_repeats(self):
        def choices(seed):
            choose = flow.GlyphAlternates({}, seed, self.fonts)
            return {char: [choose.font_for(char) for _ in range(40)] for char in '0AX个'}
        first = choices(42)
        self.assertEqual(first, choices(42))
        self.assertNotEqual(first, choices(43))
        for char, sequence in first.items():
            with self.subTest(char=char):
                self.assertEqual(set(sequence), set(self.fonts))
                self.assertTrue(all(a != b for a, b in zip(sequence, sequence[1:])))

    def test_trial_font_choices_do_not_advance_committed_choices(self):
        choose = flow.GlyphAlternates({}, 42, self.fonts)
        choose.font_for('0')
        trial = choose.clone()
        expected = trial.font_for('0')
        self.assertEqual(choose.font_counts['0'], 1)
        self.assertEqual(choose.font_for('0'), expected)
        self.assertEqual(choose.last_fonts, trial.last_fonts)

    def test_rejected_wrap_candidates_do_not_consume_font_choices(self):
        choose = flow.GlyphAlternates({'个': {'alternates': ['\ue000']}}, 42, self.fonts)

        def compose(draft, trial):
            for char in draft.text:
                trial(char)
                trial.font_for(char)
            return flow.WritingLine(Image.new('L', (len(draft.text)*10, 10), 255),
                                     -10, 'body', 0, None, False, False)

        lines = list(flow.wrap_draft(flow.Draft('个'*17, 1, False), 45, choose, compose))
        self.assertGreater(len(lines), 1)
        self.assertEqual(choose.counts['个'], 17)
        self.assertEqual(choose.font_counts['个'], 17)

    def test_font_variation_zero_keeps_the_primary_font(self):
        choose = flow.GlyphAlternates({}, 42, self.fonts, font_variation=0.)
        self.assertEqual({choose.font_for('0') for _ in range(40)}, {self.base})

    def test_horizontal_probability_and_amplitude_endpoints(self):
        shift = flow.glyph_horizontal_offsets(42, 0., 4.)
        self.assertEqual([shift('0', 180) for _ in range(100)], [0]*100)
        shift = flow.glyph_horizontal_offsets(42, 1., 0.)
        self.assertEqual([shift('个', 180) for _ in range(100)], [0]*100)
        shift = flow.glyph_horizontal_offsets(42, 1., 1.5)
        actual = [shift('0', 180) for _ in range(100)]
        self.assertTrue(all(0 < abs(value) <= 5 for value in actual))
        self.assertTrue(any(value < 0 for value in actual))
        self.assertTrue(any(value > 0 for value in actual))
        self.assertEqual(shift('，', 180), 0)

    def test_synthesized_script_digits_use_the_selected_variant_font(self):
        selected = [self.fonts[1], self.fonts[2]]
        used = []
        original = layout.symbol_tile

        def record(char, size, font):
            used.append(font)
            return original(char, size, font)

        with patch.object(layout, 'symbol_tile', side_effect=record):
            line, _, _ = layout.natural_text_tile('₁₁', '₁₁', 177, self.base, random.Random(42),
                                                   reference_motion=True, missing_symbols={'₁'},
                                                   glyph_fonts=selected)
        self.assertIsNotNone(line.getbbox())
        self.assertEqual(used, selected)

    def test_extreme_horizontal_drift_keeps_han_ink_separate(self):
        settings = flow.FlowSettings(letter_spacing=-.06, horizontal_pixels=4.)
        size = 177
        mark = Image.new('L', (40, 50), 255)
        original_paste = Image.Image.paste
        patterns = [flow.glyph_horizontal_offsets(42, 1., settings.horizontal_pixels)]
        extremes = iter([12, -12]*10)
        patterns.append(lambda _char, _size: next(extremes))
        for offset in patterns:
            with self.subTest(offset=offset):
                spans = []

                def paste(target, image, box=None, mask=None):
                    if image.size == mark.size and isinstance(box, tuple):
                        bounds = image.getbbox()
                        spans.append((box[0]+bounds[0], box[0]+bounds[2]))
                    return original_paste(target, image, box, mask)

                with patch.object(layout, 'glyph_tile', return_value=(mark, 0, -50, 40)), \
                     patch.object(Image.Image, 'paste', paste):
                    layout.natural_text_tile('个'*20, '个'*20, size, self.base, random.Random(42),
                                             reference_motion=True, tracking=size*settings.letter_spacing,
                                             horizontal_offset=offset)
                self.assertEqual(len(spans), 20)
                self.assertTrue(all(right_start-left_end >= 3
                                    for (_, left_end), (right_start, _) in zip(spans, spans[1:])))

    def test_real_mixed_bank_preview_and_export_have_identical_first_page(self):
        text = ('个个个 AAB 001122。\n$X_1+X_2=0123$\n')*14+'\\newpage\n个 0123。'
        materials = desktop.Materials(self.base, None)
        observed = set()
        original = flow.GlyphAlternates.font_for

        def record(chooser, char):
            selected = original(chooser, char)
            if char.isalnum() and selected is not None:
                observed.add(selected.name)
            return selected

        with TemporaryDirectory() as folder, patch.object(flow.GlyphAlternates, 'font_for', record):
            destination = Path(folder)
            preview = desktop.render_document(text, destination, materials, {}, preview=True, seed=42)
            exported = desktop.render_document(text, destination, materials, {}, preview=False, seed=42)
            self.assertGreater(len(exported), 1)
            self.assertEqual(preview[0].read_bytes(), exported[0].read_bytes())
            again = desktop.render_document(text, destination, materials, {}, preview=False, seed=42)
            self.assertEqual([p.read_bytes() for p in exported], [p.read_bytes() for p in again])
            rerolled = desktop.render_document(text, destination, materials, {}, preview=True, seed=43)
            self.assertNotEqual(preview[0].read_bytes(), rerolled[0].read_bytes())
        self.assertEqual(observed, {font.name for font in self.fonts})

    def test_math_digits_draw_from_variant_fonts(self):
        subsets = banks.prepare_fonts(self.fonts, '001122', {})
        fonts = tuple(item.path for item in subsets)
        chooser = flow.GlyphAlternates({}, 42, fonts)
        parser = notebook_math.prepare_math(fonts[0])
        used = []
        original = notebook_math.face_at

        def record(font, size):
            used.append(font)
            return original(font, size)

        with patch.object(notebook_math, 'face_at', side_effect=record):
            notebook_math.math_tile('001122001122', parser, font_path=fonts[0], choose=chooser)
        self.assertTrue(any(path != fonts[0] for path in used))
        self.assertTrue(set(used).issubset(fonts))
        self.assertGreater(len(set(used)), 1)
        self.assertEqual(sum(chooser.font_counts.values()), 12)

    def test_successive_document_subsets_use_their_own_math_font(self):
        for text in ('001122A', '001122B个'):
            subsets = banks.prepare_fonts(self.fonts, text, {})
            fonts = tuple(item.path for item in subsets)
            parser = notebook_math.prepare_math(fonts[0])
            prop = font_manager.FontProperties(fname=str(fonts[0]), size=53)
            parsed = parser.parse('$001122$', dpi=72, prop=prop)
            actual = {Path(font.fname) for font, *_rest in parsed.glyphs}
            self.assertEqual(actual, {fonts[0]})
            choose = flow.GlyphAlternates({}, 42, fonts)
            notebook_math.math_tile('001122', parser, font_path=fonts[0], choose=choose)
            self.assertEqual(sum(choose.font_counts.values()), 6)


if __name__ == '__main__':
    unittest.main()
