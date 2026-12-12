package com.yahoofunny.notebookhomework.engine.render

import android.graphics.Canvas
import android.graphics.Paint

/**
 * 排版结果的一棵盒子树：measure 算出宽/高/基线，draw 递归画到 Canvas。
 * 与桌面版一致的比例：以 baseSize（约 53px）为单位，页面宽 1536px、行高 76px。
 */
sealed class Box {
    abstract var width: Float
    abstract var height: Float
    abstract var baseline: Float

    /** 文本块：一串用同一字号/字体画出的字符。 */
    class Text(
        val text: String,
        val paint: Paint,
        val fontFamily: FontBank.Entry? = null,
        val variant: Int = 0,
    ) : Box() {
        override var width: Float = 0f
        override var height: Float = 0f
        override var baseline: Float = 0f

        fun measure() {
            width = paint.measureText(text)
            val metrics = paint.fontMetrics
            height = metrics.descent - metrics.ascent
            baseline = -metrics.ascent
        }
    }

    /** 行内盒子：子盒子依次横向排列，基线对齐。 */
    class Row(val children: MutableList<Box> = mutableListOf()) : Box() {
        override var width: Float = 0f
        override var height: Float = 0f
        override var baseline: Float = 0f

        fun measure() {
            width = children.sumOf { it.width.toDouble() }.toFloat()
            baseline = children.maxOfOrNull { it.baseline } ?: 0f
            height = children.maxOfOrNull { it.baseline + (it.height - it.baseline) } ?: 0f
        }
    }

    /** 纵向堆叠（\frac：分子 + 横线 + 分母），按顺序从上到下。 */
    class Stack(
        val children: MutableList<Box> = mutableListOf(),
        val gaps: MutableList<Float> = mutableListOf(),
    ) : Box() {
        override var width: Float = 0f
        override var height: Float = 0f
        override var baseline: Float = 0f

        /** 若为 true，在第一与第二个子盒子之间画分数线。 */
        var rule: Boolean = false
        var ruleColor: Int = 0xFF252D26.toInt()
        var ruleY: Float = 0f

        fun measure() {
            width = children.maxOfOrNull { it.width } ?: 0f
            var y = 0f
            children.forEachIndexed { index, child ->
                y += child.baseline
                y += (child.height - child.baseline)
                if (index == 0 && rule) {
                    ruleY = y + (gaps.getOrElse(index) { 8f }) / 2
                }
                y += gaps.getOrElse(index) { 8f }
            }
            height = y
            baseline = children.firstOrNull()?.baseline ?: 0f
        }
    }

    /** 上下标：base 与 sub/sup 按数学排版习惯定位。 */
    class Script(val base: Box, val sub: Box?, val sup: Box?) : Box() {
        override var width: Float = 0f
        override var height: Float = 0f
        override var baseline: Float = 0f

        var subX = 0f; var subY = 0f
        var supX = 0f; var supY = 0f
        var baseY = 0f

        fun measure() {
            width = base.width + maxOf(sub?.width ?: 0f, sup?.width ?: 0f) + 2f
            baseline = base.baseline + (sup?.let { it.height * 0.55f } ?: 0f)
            height = baseline + maxOf(
                base.height - base.baseline,
                sub?.let { it.height * 0.4f } ?: 0f,
            )
            baseY = baseline - base.baseline
            supX = base.width + 2f
            supY = 0f
            subX = base.width + 2f
            subY = baseline + base.height * 0.15f
        }
    }

    /** 根号：body 上方的折线 + 下沿横线。 */
    class SqrtBox(val body: Box, val size: Float) : Box() {
        override var width: Float = 0f
        override var height: Float = 0f
        override var baseline: Float = 0f

        var bodyX = 0f
        var bodyY = 0f

        fun measure() {
            width = body.width + size * 0.5f
            bodyX = size * 0.5f
            bodyY = size * 0.22f
            height = body.height + size * 0.28f
            baseline = body.baseline + size * 0.28f
        }
    }

    /** \left…\right 定界符：body 两侧的手绘符号。 */
    class DelimitedBox(val body: Box, val left: String, val right: String, val size: Float) : Box() {
        override var width: Float = 0f
        override var height: Float = 0f
        override var baseline: Float = 0f

        var bodyX = 0f

        fun measure() {
            val pad = size * 0.22f
            width = body.width + pad * 2 + (if (left.isNotEmpty()) pad else 0f) + (if (right.isNotEmpty()) pad else 0f)
            bodyX = pad + (if (left.isNotEmpty()) pad else 0f)
            height = body.height + size * 0.12f
            baseline = body.baseline + size * 0.06f
        }
    }

    /** 矩阵：cells[行][列]，行/列共享对齐，定界符手绘。 */
    class Matrix(
        val cells: List<List<Box>>,
        val left: String?,
        val right: String?,
        val rowGap: Float,
        val delimiterWidth: Float,
    ) : Box() {
        override var width: Float = 0f
        override var height: Float = 0f
        override var baseline: Float = 0f

        var colX: List<Float> = emptyList()
        var rowY: List<Float> = emptyList()

        fun measure() {
            val colCount = cells.firstOrNull()?.size ?: 0
            val colWidths = (0 until colCount).map { c -> cells.maxOf { it[c].width } }
            val rowHeights = cells.map { row -> row.maxOf { it.height } }
            val colGap = 26f
            val cellWidths = colWidths.sum() + colGap * (colWidths.size - 1).coerceAtLeast(0)
            width = cellWidths + delimiterWidth * 2 + 16f
            val totalHeight = rowHeights.sum() + rowGap * (rowHeights.size - 1).coerceAtLeast(0) + 16f
            height = totalHeight
            baseline = 8f + (rowHeights.firstOrNull() ?: 0f) * 0.75f
            colX = (0 until colWidths.size).map { c ->
                8f + delimiterWidth + colWidths.take(c).sum() + colGap * c
            }
            rowY = (0 until rowHeights.size).map { r ->
                8f + rowHeights.take(r).sum() + rowGap * r
            }
        }
    }
}

/** 水平空白。 */
class SpaceBox(widthEm: Float) : Box() {
    override var width: Float = widthEm
    override var height: Float = 0f
    override var baseline: Float = 0f
}

/** 递归绘制盒子树。 */
object BoxPainter {

    fun draw(canvas: Canvas, box: Box, x: Float, y: Float) {
        when (box) {
            is Box.Text -> {
                val saved = canvas.save()
                canvas.translate(x, y)
                canvas.drawText(box.text, 0f, box.baseline, box.paint)
                canvas.restoreToCount(saved)
            }
            is SpaceBox -> Unit
            is Box.Row -> {
                var cx = x
                box.children.forEach { child ->
                    draw(canvas, child, cx, y + box.baseline - child.baseline)
                    cx += child.width
                }
            }
            is Box.Stack -> {
                var cy = y
                box.children.forEachIndexed { index, child ->
                    draw(canvas, child, x + (box.width - child.width) / 2, cy)
                    if (box.rule && index == 0) {
                        val rulePaint = Paint().apply {
                            color = box.ruleColor
                            strokeWidth = 3f
                        }
                        canvas.drawLine(x, y + box.ruleY, x + box.width, y + box.ruleY, rulePaint)
                    }
                    cy += child.height + box.gaps.getOrElse(index) { 8f }
                }
            }
            is Box.Script -> {
                draw(canvas, box.base, x, y + box.baseY)
                box.sup?.let { draw(canvas, it, x + box.supX, y + box.supY) }
                box.sub?.let { draw(canvas, it, x + box.subX, y + box.subY) }
            }
            is Box.SqrtBox -> {
                val p = Paint().apply {
                    style = Paint.Style.STROKE
                    strokeWidth = 3f
                    strokeJoin = Paint.Join.ROUND
                    color = 0xFF252D26.toInt()
                }
                val top = y + box.size * 0.1f
                val bottom = y + box.baseline + 2f
                val path = android.graphics.Path().apply {
                    moveTo(x + box.width - box.size * 0.35f, top)
                    lineTo(x + box.size * 0.12f, top)
                    lineTo(x + box.size * 0.28f, bottom)
                    lineTo(x + box.width, bottom)
                }
                canvas.drawPath(path, p)
                draw(canvas, box.body, x + box.bodyX, y + box.bodyY)
            }
            is Box.DelimitedBox -> {
                val top = y + box.size * 0.06f
                val bottom = y + box.height - box.size * 0.06f
                if (box.left.isNotEmpty()) {
                    DelimiterPainter.drawSymbol(canvas, box.left, x + box.size * 0.2f, top, bottom)
                }
                draw(canvas, box.body, x + box.bodyX, y + (box.baseline - box.body.baseline))
                if (box.right.isNotEmpty()) {
                    DelimiterPainter.drawSymbol(canvas, box.right, x + box.width - box.size * 0.2f, top, bottom)
                }
            }
            is Box.Matrix -> {
                box.cells.forEachIndexed { r, row ->
                    row.forEachIndexed { c, cell ->
                        val rowBaseline = box.rowY[r] + cell.baseline + 8f * 0.75f
                        draw(canvas, cell, x + box.colX[c], y + box.rowY[r] + rowBaseline - cell.baseline)
                    }
                }
                DelimiterPainter.draw(canvas, box, x, y)
            }
        }
    }
}
