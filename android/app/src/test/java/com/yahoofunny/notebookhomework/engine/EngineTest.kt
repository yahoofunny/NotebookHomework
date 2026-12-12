package com.yahoofunny.notebookhomework.engine

import com.yahoofunny.notebookhomework.engine.latex.LatexParseException
import com.yahoofunny.notebookhomework.engine.latex.LatexParser
import com.yahoofunny.notebookhomework.engine.latex.MathNode
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class LatexParserTest {

    private fun parse(latex: String, line: Int = 3) = LatexParser(latex, line).parseAll()

    @Test
    fun `parses a pmatrix into rows and cells`() {
        val nodes = parse("\\begin{pmatrix} 1 & 0 \\\\ 0 & 1 \\end{pmatrix}")
        val matrix = nodes.single() as MathNode.Matrix
        assertEquals(com.yahoofunny.notebookhomework.engine.latex.MatrixEnv.PMATRIX, matrix.env)
        assertEquals(2, matrix.rows.size)
        assertEquals(2, matrix.rows[0].size)
        assertTrue(matrix.rows[1][1].any { it is MathNode.Text && it.text.contains("1") })
    }

    @Test
    fun `parses row gap argument`() {
        val nodes = parse("\\begin{pmatrix} a \\\\[4pt] b \\end{pmatrix}")
        val matrix = nodes.single() as MathNode.Matrix
        assertEquals(4.0, matrix.rowGapEm ?: -1.0, 1e-6)
    }

    @Test
    fun `supports nested block matrices`() {
        val latex = "\\begin{pmatrix} A & 0 \\\\ 0 & \\begin{pmatrix} 1 & 2 \\\\ 3 & 4 \\end{pmatrix} \\end{pmatrix}"
        val matrix = parse(latex).single() as MathNode.Matrix
        val inner = matrix.rows[1][1].first { it is MathNode.Matrix } as MathNode.Matrix
        assertEquals(2, inner.rows.size)
    }

    @Test
    fun `parses vmatrix determinant`() {
        val nodes = parse("\\begin{vmatrix} 1-\\lambda & 1 \\\\ -1 & 1-\\lambda \\end{vmatrix}")
        val matrix = nodes.single() as MathNode.Matrix
        assertEquals(com.yahoofunny.notebookhomework.engine.latex.MatrixEnv.VMATRIX, matrix.env)
    }

    @Test
    fun `parses frac and scripts`() {
        val nodes = parse("\\frac{1}{2} x^{2} + x_{1}")
        assertTrue(nodes.any { it is MathNode.Frac })
        assertTrue(nodes.any { it is MathNode.Script && it.sup != null })
        assertTrue(nodes.any { it is MathNode.Script && it.sub != null })
    }

    @Test
    fun `maps greek letters and operators to unicode`() {
        val nodes = parse("\\lambda \\neq \\times \\infty")
        val text = nodes.joinToString("") { (it as? MathNode.Text)?.text ?: "" }
        assertEquals("λ ≠ × ∞", text)
    }

    @Test
    fun `parses left-right delimiters`() {
        val nodes = parse("\\left| A - \\lambda I \\right|")
        val delimited = nodes.single() as MathNode.Delimited
        assertEquals("|", delimited.left)
        assertEquals("|", delimited.right)
        assertTrue(delimited.body.isNotEmpty())
    }

    @Test
    fun `misplaced matrix reports the source line`() {
        val error = assertThrows(LatexParseException::class.java) {
            parse("\\frac{1}{\\begin{pmatrix} 1 \\end{pmatrix}}", line = 42)
        }
        assertTrue(error.message!!.contains("42"))
        assertTrue(error.message!!.contains("矩阵"))
    }

    @Test
    fun `unclosed matrix reports error`() {
        assertThrows(LatexParseException::class.java) {
            parse("\\begin{pmatrix} 1 & 0")
        }
    }

    @Test
    fun `unsupported matrix environment reports error`() {
        val error = assertThrows(LatexParseException::class.java) {
            parse("\\begin{array}{cc} 1 \\end{array}")
        }
        assertTrue(error.message!!.contains("只支持"))
    }

    @Test
    fun `matrix cells survive row splitting outside nesting`() {
        val latex = "\\begin{pmatrix} \\frac{1}{2} & \\sqrt{2} \\\\ 3 & 4 \\end{pmatrix}"
        val matrix = parse(latex).single() as MathNode.Matrix
        assertEquals(2, matrix.rows[0].size)
        assertTrue(matrix.rows[0][0].any { it is MathNode.Frac })
        assertTrue(matrix.rows[0][1].any { it is MathNode.Sqrt })
    }
}

class SourceParserTest {

    @Test
    fun `parses title paragraph and display math`() {
        val source = "# 习题 4.4\n\n设 \$Q\$ 为正交矩阵。\n\n\$\$A = I\$\$"
        val blocks = SourceParser().parse(source)
        assertEquals(Block.Title("习题 4.4"), blocks[0])
        val paragraph = blocks[1] as Block.Paragraph
        assertTrue(paragraph.spans.any { it.isMath && it.text == "Q" })
        assertEquals(Block.DisplayMath("A = I", 5), blocks[2])
    }

    @Test
    fun `unpaired dollar reports the line`() {
        val error = assertThrows(LatexParseException::class.java) {
            SourceParser().parse("设 \$Q 为")
        }
        assertTrue(error.message!!.contains("1"))
    }

    @Test
    fun `page break and blank line separation`() {
        val blocks = SourceParser().parse("第一段\n\n\\newpage\n\n第二段")
        assertTrue(blocks[0] is Block.Paragraph)
        assertEquals(Block.PageBreak, blocks[1])
        assertTrue(blocks[2] is Block.Paragraph)
    }
}
