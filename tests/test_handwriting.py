"""Run with python -m unittest discover -s tests -v."""

from collections import Counter
from pathlib import Path
import random
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

import desktop_notebook as desktop
import notebook_layout as layout
import render_notebook_flow as flow


class HandwritingTests(unittest.TestCase):
    records = {'个': {'alternates': ['\ue000', '\ue001', '\ue002']}}

    def shapes(self, seed):
        choose = flow.GlyphAlternates(self.records, seed)
        return [choose('个') for _ in range(40)]

    def test_seed_reproduces_shapes_and_reroll_changes_them(self):
        first = self.shapes(42)
        self.assertEqual(first, self.shapes(42))
        self.assertNotEqual(first, self.shapes(43))
        self.assertTrue(all(a != b for a, b in zip(first, first[1:])))
        self.assertEqual(set(first), {'个', '\ue000', '\ue001', '\ue002'})

    def test_trial_glyphs_do_not_advance_the_committed_sequence(self):
        choose = flow.GlyphAlternates(self.records, 42)
        choose('个')
        trial = choose.clone()
        expected = trial('个')
        self.assertEqual(choose.counts['个'], 1)
        self.assertEqual(choose('个'), expected)
        self.assertEqual(choose.last, trial.last)

    def test_drift_probability_endpoints(self):
        for probability, active in ((0., False), (1., True)):
            shift = flow.glyph_vertical_offsets(42, probability, 3.)
            self.assertTrue(all(bool(shift('个', 180)) == active for _ in range(100)))
            self.assertEqual(shift('，', 180), 0)

    def test_variation_rejects_nonfinite_or_out_of_range_settings(self):
        for value in (-.1, 1.1, True, '1', float('nan'), float('inf')):
            with self.subTest(value=value), self.assertRaises(ValueError):
                flow.FlowSettings.from_values({'spacing_variation': value})
        self.assertEqual(flow.FlowSettings.from_values({'spacing_variation': 0}).spacing_variation, 0)


class StreamingTests(unittest.TestCase):
    def render(self, directory, *, preview=False):
        source = directory/'source.txt'
        text = '\n'.join('测试' for _ in range(80))+'\n\\newpage\n结束'
        source.write_text(text, encoding='utf-8')
        paper = Image.new('RGB', (300, 500), 'white')
        rules = [np.full(300, y, dtype=float) for y in range(20, 481, 20)]
        consumed = []
        before_save = []

        def wrap(draft, width, chooser, compose):
            consumed.append(draft.number)
            yield draft, flow.WritingLine(Image.new('L', (30, 12), 255), -12,
                                           'body', 0, None, False, False)

        class Font:
            def __enter__(self): return self
            def __exit__(self, *_args): return False
            def getBestCmap(self): return {}

        finish = flow.finish_page
        def save(*args):
            before_save.append(len(consumed))
            return finish(*args)

        with patch.object(flow, 'TTFont', return_value=Font()), \
             patch.object(flow.notebook_math, 'prepare_math', return_value=None), \
             patch.object(flow, 'wrap_draft', side_effect=wrap), \
             patch.object(flow, 'finish_page', side_effect=save):
            pages = flow.render_pages(source, directory/'page.png', Path('unused.ttf'), None,
                                      None, geometry=(paper, rules), first_page_only=preview)
        return pages, consumed, before_save

    def test_export_starts_before_the_whole_document_is_composed(self):
        with TemporaryDirectory() as folder:
            pages, consumed, before_save = self.render(Path(folder))
            self.assertLess(before_save[0], 20)
            self.assertGreater(len(pages), 2)
            self.assertEqual([position[0] for page in pages for position in page.positions], consumed)
            self.assertEqual(len(consumed), 81)
            self.assertEqual([position[0] for position in pages[-1].positions], [82])

    def test_preview_stops_after_a_bounded_lookahead(self):
        with TemporaryDirectory() as folder:
            pages, consumed, _ = self.render(Path(folder), preview=True)
            self.assertEqual(len(pages), 1)
            self.assertLess(len(consumed), 20)


@unittest.skipUnless((ROOT/'desktop_assets'/'Xiaolai-Regular.ttf').is_file(),
                     'Place the build font in desktop_assets to run raster checks.')
class RasterTests(unittest.TestCase):
    def test_cached_glyph_outlines_stay_unchanged(self):
        font = ROOT/'desktop_assets'/'Xiaolai-Regular.ttf'
        tile, left, top, _ = layout.glyph_tile('个', 90, font)
        original = tile.tobytes()
        for seed in (1, 2, 3):
            layout.natural_text_tile('个个个', '个个个', 90, font, random.Random(seed),
                                     reference_motion=True, spacing_variation=.9)
        self.assertEqual(tile.tobytes(), original)
        direct, direct_left, direct_top = layout.text_tile('个', 90, font)
        self.assertEqual((left, top, tile.tobytes()), (direct_left, direct_top, direct.tobytes()))

    def test_preview_export_reproducibility_and_duplicate_names(self):
        text = (desktop.SAMPLE+'\n数学期望与方差。\n')*5+'\n\\newpage\n结束。'
        with TemporaryDirectory() as folder:
            destination = Path(folder)
            materials = desktop.default_materials(portable=True)
            settings = {'spacing_variation': .65, 'drift_probability': .37}
            preview = desktop.render_document(text, destination, materials, settings,
                                               preview=True, seed=42)
            pages = desktop.render_document(text, destination, materials, settings,
                                             preview=False, seed=42)
            self.assertGreater(len(pages), 1)
            self.assertEqual(preview[0].read_bytes(), pages[0].read_bytes())
            another = desktop.render_document(text, destination, materials, settings,
                                               preview=False, seed=42)
            self.assertTrue(all('第2次' in page.stem for page in another))
            self.assertEqual([p.read_bytes() for p in pages], [p.read_bytes() for p in another])
            rerolled = desktop.render_document(text, destination, materials, settings,
                                                preview=True, seed=43)
            self.assertNotEqual(preview[0].read_bytes(), rerolled[0].read_bytes())


if __name__ == '__main__':
    unittest.main()
