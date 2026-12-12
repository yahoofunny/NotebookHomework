"""Run with python -m unittest discover -s tests -v."""

from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'scripts'))

import desktop_notebook as desktop
import notebook_math
import render_notebook_flow as flow

MATRIX = r'\begin{pmatrix} 1 & 0 \\ 0 & 1 \end{pmatrix}'
DETERMINANT = r'\begin{vmatrix} 1-\lambda & 1 \\ -1 & 1-\lambda \end{vmatrix}'


def groups(marks):
    """Split the positions of marked pixels into runs of neighbours."""
    return np.split(marks, np.flatnonzero(np.diff(marks) > 1)+1)


class MatrixSourceTests(unittest.TestCase):
    def test_cells_are_split_outside_nested_environments(self):
        body = (r' '+MATRIX+r' & O \\[4pt] O & \begin{bmatrix} 2 & 1 \\ 1 & 2 \end{bmatrix} \\ ')
        self.assertEqual(notebook_math.matrix_cells(body), [
            [MATRIX, 'O'], ['O', r'\begin{bmatrix} 2 & 1 \\ 1 & 2 \end{bmatrix}'], ['']])

    def test_line_breaks_pass_over_matrices(self):
        parts = flow.equation_parts(r'A = '+MATRIX+r' = \frac{1}{9}'+MATRIX)
        self.assertEqual([part.strip() for part in parts], ['A', '= '+MATRIX, r'= \frac{1}{9}'+MATRIX])

    def test_misplaced_matrices_name_the_source_line(self):
        def compose(draft, chooser):
            return flow.compose_line(draft.text, draft.number, Path('unused.ttf'), None, None,
                                     chooser, set(), paragraph=True)

        sources = (r'\left|'+MATRIX+r'\right|', r'\frac{'+MATRIX+r'}{2}',
                   r'\begin{pmatrix} 1 & 2 \\ 3 \end{pmatrix}', r'\begin{pmatrix} 1 \\',
                   r'\begin{pmatrix}\end{pmatrix}', r'\begin{cases} 1 \\ 0 \end{cases}')
        for source in sources:
            with self.subTest(source=source), self.assertRaises(ValueError) as raised:
                list(flow.wrap_draft(flow.Draft('$'+source+'$', 7, True), 1190, flow.GlyphAlternates({}), compose))
            self.assertTrue(str(raised.exception).startswith('原稿第 7 行'), raised.exception)


class MatrixLayoutTests(unittest.TestCase):
    def typeset(self, text, size):
        """Return a tile as tall as the font with one stroke down its middle."""
        tile = Image.new('L', (round(size*len(text)/2), size))
        tile.paste(255, (tile.width//2, 0, tile.width//2+1, size))
        return tile, -round(size*.7), None

    def test_fragments_and_cells_are_typeset_one_by_one(self):
        calls = []

        def typeset(text, size):
            calls.append((text, size))
            return Image.new('L', (size, size)), -size//2, None

        # Only the spacing commands next to a matrix are taken out of a fragment.
        notebook_math.matrix_formula(r'A = \quad '+MATRIX+r',\quad B \quad C', 100, typeset)
        self.assertEqual(calls, [('A =', 100), ('1', 88), ('0', 88), ('0', 88), ('1', 88),
                                 (r',\quad B \quad C', 100)])

    def test_cells_share_columns_and_rows_on_the_math_axis(self):
        tile, top = notebook_math.matrix_grid('matrix', r'a & bbb \\ cccc & d', 100, self.typeset)
        pixels = np.asarray(tile)
        self.assertEqual([len(groups(np.flatnonzero(pixels.any(axis))))
                          for axis in (0, 1)], [2, 2])
        self.assertAlmostEqual(top+tile.height/2, -25, delta=1)

    def test_delimiters_frame_the_cells(self):
        for kind in ('matrix', 'pmatrix', 'bmatrix', 'Bmatrix', 'vmatrix', 'Vmatrix'):
            with self.subTest(kind=kind):
                tile, _ = notebook_math.matrix_grid(kind, r'a & b \\ c & d', 100, self.typeset)
                marks = groups(np.flatnonzero(np.asarray(tile).any(axis=0)))
                if kind == 'matrix':
                    self.assertEqual(len(marks), 2)
                    continue
                self.assertEqual(len(marks), 4)
                self.assertLess(marks[0][0], 20)
                self.assertGreater(marks[-1][-1], tile.width-20)

    def test_spacing_commands_beside_a_matrix_keep_their_width(self):
        plain = notebook_math.matrix_formula(r'A'+MATRIX+'B', 100, self.typeset)
        spaced = notebook_math.matrix_formula(r'A \quad '+MATRIX+r' \quad B', 100, self.typeset)
        self.assertEqual(spaced.width-plain.width, 180)


class MarginTests(unittest.TestCase):
    def plans(self, *equals):
        lines = [flow.WritingLine(Image.new('L', (400, 20)), -10, 'display', 80, equal, index > 0, index == 0)
                 for index, equal in enumerate(equals)]
        guides = np.arange(100, 2000, 50.)
        return [plan[1] for plan in flow.writing_plans(lines, 170, 1360, guides, flow.FlowSettings(), page_number=1)]

    def test_continuing_formula_stays_inside_the_left_margin(self):
        self.assertEqual(self.plans(150, 250), [250, 250])

    def test_continuing_formula_meets_the_equal_sign_above(self):
        self.assertAlmostEqual(self.plans(150, 20)[1], 380, delta=5)

    def test_long_display_formula_starts_at_the_margin(self):
        def compose(draft, chooser):
            return flow.WritingLine(Image.new('L', (1150, 20), 255), -10, 'display', 100., None, False, True)

        rows = list(flow.wrap_draft(flow.Draft('$A=B$', 1, True), 1190, flow.GlyphAlternates({}), compose))
        self.assertEqual([(line.indent, line.ink.width) for _, line in rows], [(40., 1150)])

    def test_wider_lines_still_need_splitting(self):
        def compose(draft, chooser):
            return flow.WritingLine(Image.new('L', (1200, 20), 255), -10, 'display', 0., None, False, True)

        for text in ('$A=B$', '甲乙丙丁'):
            with self.subTest(text=text), self.assertRaises(ValueError):
                list(flow.wrap_draft(flow.Draft(text, 1, True), 1190, flow.GlyphAlternates({}), compose))


@unittest.skipUnless((ROOT/'desktop_assets'/'Xiaolai-Regular.ttf').is_file(),
                     'Place the build font in desktop_assets to run raster checks.')
class MatrixRasterTests(unittest.TestCase):
    def test_matrix_formula_typesets_with_the_build_font(self):
        font = ROOT/'desktop_assets'/'Xiaolai-Regular.ttf'
        parser = notebook_math.prepare_math(font)
        tile, top, equal = notebook_math.math_tile(r'Q = '+MATRIX, parser, size=204, font_path=font,
                                                   with_placement=True)
        self.assertIsNotNone(equal)
        self.assertLess(top, -180)
        self.assertGreater(tile.height, 280)
        self.assertTrue(np.asarray(tile)[:, :40].any() and np.asarray(tile)[:, -40:].any())

    def test_matrix_document_renders_with_default_materials(self):
        text = ('# 矩阵\n单位矩阵 $'+MATRIX+'$。\n$$A = '+MATRIX+'$$\n$$= '+DETERMINANT+'$$\n')
        with TemporaryDirectory() as folder:
            pages = desktop.render_document(text, Path(folder), desktop.default_materials(portable=True),
                                            {}, preview=False, seed=42)
            self.assertEqual(len(pages), 1)
            with Image.open(pages[0]) as page:
                self.assertEqual(page.size, (1536, 2048))


if __name__ == '__main__':
    unittest.main()
