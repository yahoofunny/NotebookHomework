package com.yahoofunny.notebookhomework.engine.render

import android.content.Context
import android.graphics.Bitmap
import android.graphics.Canvas
import android.graphics.Paint
import com.yahoofunny.notebookhomework.engine.Block
import com.yahoofunny.notebookhomework.engine.SourceParser
import com.yahoofunny.notebookhomework.engine.latex.LatexParser
import kotlin.math.roundToInt
import kotlin.random.Random

/**
 * 页面渲染：原稿块 → 带作业本底纸的页面位图。
 * 页面 1536×2048、行高 76px、页边距 86px，与桌面版同一套比例；
 * 逐字加入倾角/位置抖动，字库混用按种子随机选变体。
 */
class PageRenderer(
    private val context: Context,
    private val fontBank: FontBank,
    private val entry: FontBank.Entry,
    private val seed: Int,
) {
    companion object {
        const val PAGE_WIDTH = 1536
        const val PAGE_HEIGHT = 2048
        const val LINE_HEIGHT = 76
        const val MARGIN = 86
        const val INK = 0xFF252D26.toInt()
        const val PAPER = 0xFFFFF9ED.toInt()
        const val RULE = 0xFFB8ADBB.toInt()
        const val TEXT_SIZE = 53f
    }

    private val variants: List<android.graphics.Typeface> = if (entry.isBundled) {
        listOf(fontBank.bundledTypeface())
    } else {
        entry.fonts.map { fontBank.typeface(it) }
    }

    private val lastVariant = HashMap<String, Int>()

    private fun pickVariant(char: String): android.graphics.Typeface {
        if (variants.size <= 1) return variants.first()
        val last = lastVariant[char] ?: -1
        var index = Random(seed + char.hashCode()).nextInt(variants.size)
        if (index == last) index = (index + 1) % variants.size
        lastVariant[char] = index
        return variants[index]
    }

    private fun textPaint(size: Float): Paint = Paint().apply {
        isAntiAlias = true
        textSize = size
        color = INK
    }

    private sealed class Piece {
        class TextPiece(val text: String) : Piece()
        class MathPiece(val box: Box) : Piece()

        fun width(paint: Paint, mathLayout: MathLayout): Float = when (this) {
            is TextPiece -> paint.measureText(text)
            is MathPiece -> box.width
        }
    }

    private class Line(val pieces: MutableList<Piece> = mutableListOf()) {
        fun width(paint: Paint, mathLayout: MathLayout) =
            pieces.sumOf { it.width(paint, mathLayout).toDouble() }.toFloat()
    }

    fun render(blocks: List<Block>): List<Bitmap> {
        val pages = mutableListOf<Bitmap>()
        var page = newPage()
        var canvas = Canvas(page)
        var y = 165f
        val paint = textPaint(TEXT_SIZE)
        val mathLayout = MathLayout(TEXT_SIZE * 0.92f, INK, fontBank, entry)
        var pageIndex = 0
        val pageRng = Random(seed * 31 + pageIndex)

        fun newCanvasPage() {
            page = newPage()
            canvas = Canvas(page)
            y = 165f
        }

        fun drawLine(line: Line, indent: Float) {
            var x = MARGIN + indent
            val baseline = y
            line.pieces.forEach { piece ->
                when (piece) {
                    is Piece.TextPiece -> {
                        piece.text.forEach { ch ->
                            val p = textPaint(TEXT_SIZE).apply { typeface = pickVariant(ch.toString()) }
                            val w = p.measureText(ch.toString())
                            var dx = 0f
                            var dy = 0f
                            var angle = 0f
                            if (pageRng.nextFloat() < 0.2f) {
                                dy = (pageRng.nextFloat() - 0.5f) * 6f
                                dx = (pageRng.nextFloat() - 0.5f) * 3f
                                angle = (pageRng.nextFloat() - 0.5f) * 4f
                            }
                            val saved = canvas.save()
                            canvas.translate(x + dx, baseline + dy)
                            canvas.rotate(angle)
                            canvas.drawText(ch.toString(), 0f, 0f, p)
                            canvas.restoreToCount(saved)
                            x += w
                        }
                    }
                    is Piece.MathPiece -> {
                        BoxPainter.draw(canvas, piece.box, x, baseline - piece.box.baseline)
                        x += piece.box.width
                    }
                }
            }
            y += LINE_HEIGHT
        }

        fun flushLine(line: Line, indent: Float) {
            if (line.pieces.isNotEmpty()) drawLine(line, indent)
        }

        var current = Line()
        var currentIndent = 0f

        blocks.forEach { block ->
            when (block) {
                is Block.PageBreak -> {
                    flushLine(current, currentIndent)
                    current = Line(); currentIndent = 0f
                    pageIndex++
                    newCanvasPage()
                }
                is Block.Title -> {
                    flushLine(current, currentIndent)
                    val p = textPaint(62f).apply { typeface = pickVariant(block.text) }
                    canvas.drawText(block.text, MARGIN.toFloat(), y, p)
                    y += LINE_HEIGHT * 1.6f
                }
                is Block.DisplayMath -> {
                    flushLine(current, currentIndent)
                    val box = mathLayout.layout(LatexParser(block.latex, block.line).parseAll())
                    if (y + box.height > PAGE_HEIGHT - MARGIN) {
                        pageIndex++
                        newCanvasPage()
                    }
                    val maxWidth = (PAGE_WIDTH - MARGIN * 2).toFloat()
                    val x = if (box.width <= maxWidth) {
                        MARGIN + (maxWidth - box.width) / 2
                    } else {
                        MARGIN.toFloat()
                    }
                    BoxPainter.draw(canvas, box, x, y)
                    y += box.height + LINE_HEIGHT * 0.9f
                }
                is Block.Paragraph -> {
                    val charPaint = textPaint(TEXT_SIZE)
                    block.spans.forEach { span ->
                        if (span.isMath) {
                            val box = mathLayout.layout(LatexParser(span.text).parseAll())
                            if (box.width > 0f) {
                                if (current.width(paint, mathLayout) + box.width > PAGE_WIDTH - MARGIN * 2) {
                                    flushLine(current, currentIndent)
                                    current = Line(); currentIndent = 0f
                                }
                                current.pieces.add(Piece.MathPiece(box))
                            }
                        } else {
                            span.text.forEach { ch ->
                                val w = charPaint.measureText(ch.toString())
                                if (current.width(paint, mathLayout) + w > PAGE_WIDTH - MARGIN * 2) {
                                    flushLine(current, currentIndent)
                                    current = Line(); currentIndent = 0f
                                }
                                val text = current.pieces.lastOrNull() as? Piece.TextPiece
                                if (text != null) {
                                    current.pieces[current.pieces.size - 1] =
                                        Piece.TextPiece(text.text + ch)
                                } else {
                                    current.pieces.add(Piece.TextPiece(ch.toString()))
                                }
                            }
                        }
                    }
                }
            }
        }
        flushLine(current, currentIndent)
        pages.add(page)
        return pages
    }

    private fun newPage(): Bitmap {
        val bitmap = Bitmap.createBitmap(PAGE_WIDTH, PAGE_HEIGHT, Bitmap.Config.RGB_565)
        val canvas = Canvas(bitmap)
        canvas.drawColor(PAPER)
        val linePaint = Paint().apply {
            color = RULE
            strokeWidth = 2f
        }
        var lineY = 143
        while (lineY < 1890) {
            canvas.drawLine(MARGIN.toFloat(), lineY.toFloat(), (PAGE_WIDTH - MARGIN).toFloat(), lineY.toFloat(), linePaint)
            lineY += LINE_HEIGHT
        }
        return bitmap
    }

    fun savePages(pages: List<Bitmap>, dir: java.io.File, name: String): List<java.io.File> {
        dir.mkdirs()
        return pages.mapIndexed { index, bitmap ->
            val file = java.io.File(dir, if (pages.size == 1) "$name.png" else "${name}_${(index + 1).toString().padStart(2, '0')}.png")
            java.io.FileOutputStream(file).use { out ->
                bitmap.compress(Bitmap.CompressFormat.PNG, 100, out)
            }
            file
        }
    }

    fun parse(source: String): List<Block> = SourceParser().parse(source)
}
