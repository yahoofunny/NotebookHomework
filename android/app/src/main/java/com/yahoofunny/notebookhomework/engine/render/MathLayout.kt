package com.yahoofunny.notebookhomework.engine.render

import android.graphics.Paint
import android.graphics.Typeface
import com.yahoofunny.notebookhomework.engine.latex.MathNode
import com.yahoofunny.notebookhomework.engine.latex.MatrixEnv

/**
 * 数学公式排版：MathNode → Box。
 * 字号相对 baseSize 缩放（上标 0.62、下标 0.62、矩阵内 0.9），
 * 与桌面版 mathtext 的观感比例接近。
 */
class MathLayout(
    private val baseSize: Float,
    private val inkColor: Int,
    private val fontBank: FontBank,
    private val entry: FontBank.Entry?,
) {

    private fun paint(size: Float, bold: Boolean = false): Paint = Paint().apply {
        isAntiAlias = true
        textSize = size
        color = inkColor
        typeface = if (entry == null || entry.isBundled) fontBank.bundledTypeface()
        else fontBank.typeface(entry.fonts.first())
        if (bold) {
            val tf = typeface
            this.typeface = Typeface.create(tf, Typeface.BOLD)
        }
    }

    fun layout(nodes: List<MathNode>): Box.Row {
        val row = Box.Row()
        nodes.forEach { node ->
            val box = layoutNode(node, baseSize)
            if (box.width > 0f || box is SpaceBox) row.children.add(box)
        }
        row.measure()
        return row
    }

    private fun layoutNode(node: MathNode, size: Float): Box = when (node) {
        is MathNode.Text -> Box.Text(node.text, paint(size)).also { it.measure() }
        is MathNode.Space -> SpaceBox((node.widthEm * size).toFloat())
        is MathNode.Seq -> Box.Row(node.items.map { layoutNode(it, size) }.toMutableList()).also { it.measure() }
        is MathNode.Script -> {
            val base = layoutNode(node.base, size)
            val sub = node.sub?.let { layoutNode(it, size * 0.62f) }
            val sup = node.sup?.let { layoutNode(it, size * 0.62f) }
            Box.Script(base, sub, sup).also { it.measure() }
        }
        is MathNode.Frac -> {
            val num = Box.Row(node.num.map { layoutNode(it, size * 0.82f) }.toMutableList()).also { it.measure() }
            val den = Box.Row(node.den.map { layoutNode(it, size * 0.82f) }.toMutableList()).also { it.measure() }
            Box.Stack(mutableListOf(num, den), mutableListOf(8f)).also {
                it.rule = true
                it.ruleColor = inkColor
                it.measure()
            }
        }
        is MathNode.Sqrt -> {
            val body = Box.Row(node.body.map { layoutNode(it, size * 0.9f) }.toMutableList()).also { it.measure() }
            Box.SqrtBox(body, size).also { it.measure() }
        }
        is MathNode.Styled -> Box.Row(node.body.map { layoutNode(it, size) }.toMutableList()).also { it.measure() }
        is MathNode.Delimited -> {
            val body = Box.Row(node.body.map { layoutNode(it, size) }.toMutableList()).also { it.measure() }
            Box.DelimitedBox(body, node.left, node.right, size).also { it.measure() }
        }
        is MathNode.Matrix -> layoutMatrix(node, size)
    }

    private fun layoutMatrix(node: MathNode.Matrix, size: Float): Box.Matrix {
        val cellSize = size * 0.9f
        val cells = node.rows.map { row ->
            row.map { cell -> layout(cell, cellSize) }
        }
        val rowGap = ((node.rowGapEm ?: 2.0) * 4f).toFloat() + 6f
        return Box.Matrix(
            cells = cells,
            left = node.env.left,
            right = node.env.right,
            rowGap = rowGap,
            delimiterWidth = size * 0.34f,
        ).also { it.measure() }
    }

    private fun layout(nodes: List<MathNode>, size: Float): Box.Row {
        val row = Box.Row()
        nodes.forEach { node ->
            val box = layoutNode(node, size)
            if (box.width > 0f || box is SpaceBox) row.children.add(box)
        }
        row.measure()
        return row
    }
}