package com.yahoofunny.notebookhomework.engine.render

import android.graphics.Canvas
import android.graphics.Paint
import android.graphics.Path
import kotlin.math.max

/**
 * 手绘矩阵/行列式定界符：括号带轻微弧度、竖线带轻微倾斜，
 * 不追求机器般垂直，与桌面版"程序手绘括号"观感一致。
 */
object DelimiterPainter {

    private fun paint(): Paint = Paint().apply {
        style = Paint.Style.STROKE
        strokeWidth = 3.2f
        strokeJoin = Paint.Join.ROUND
        strokeCap = Paint.Cap.ROUND
        color = 0xFF252D26.toInt()
    }

    fun draw(canvas: Canvas, box: Box.Matrix, x: Float, y: Float) {
        if (box.left.isNullOrEmpty() && box.right.isNullOrEmpty()) return
        val top = y + 2f
        val bottom = y + box.height - 2f
        val leftX = x + box.delimiterWidth / 2 + 2f
        val rightX = x + box.width - box.delimiterWidth / 2 - 2f
        box.left?.takeIf { it.isNotEmpty() }?.let { drawSymbol(canvas, it, leftX, top, bottom) }
        box.right?.takeIf { it.isNotEmpty() }?.let { drawSymbol(canvas, it, rightX, top, bottom) }
    }

    /** 在 (x, top..bottom) 画一个定界符（左/右定界符共用，右括号由调用方自行镜像）。 */
    fun drawSymbol(canvas: Canvas, symbol: String, x: Float, top: Float, bottom: Float) {
        val p = paint()
        val mid = (top + bottom) / 2
        val h = bottom - top
        when (symbol) {
            "(" -> curved(canvas, p, x, mid, h, facingLeft = true)
            ")" -> curved(canvas, p, x, mid, h, facingLeft = false)
            "[" -> bracket(canvas, p, x, top, bottom, facingLeft = true)
            "]" -> bracket(canvas, p, x, top, bottom, facingLeft = false)
            "{" -> brace(canvas, p, x, top, mid, bottom, facingLeft = true)
            "}" -> brace(canvas, p, x, top, mid, bottom, facingLeft = false)
            else -> bar(canvas, p, x, top, bottom)
        }
    }

    /** 圆括号：用三次贝塞尔画弧形。 */
    private fun curved(canvas: Canvas, p: Paint, x: Float, mid: Float, h: Float, facingLeft: Boolean) {
        val depth = max(8f, h * 0.22f)
        val path = Path()
        if (facingLeft) {
            path.moveTo(x + depth, mid - h / 2)
            path.cubicTo(x - depth * 0.7f, mid - h * 0.28f, x - depth * 0.7f, mid + h * 0.28f, x + depth, mid + h / 2)
        } else {
            path.moveTo(x - depth, mid - h / 2)
            path.cubicTo(x + depth * 0.7f, mid - h * 0.28f, x + depth * 0.7f, mid + h * 0.28f, x - depth, mid + h / 2)
        }
        canvas.drawPath(path, p)
    }

    /** 方括号。 */
    private fun bracket(canvas: Canvas, p: Paint, x: Float, top: Float, bottom: Float, facingLeft: Boolean) {
        val half = 10f
        val dir = if (facingLeft) 1f else -1f
        val path = Path()
        path.moveTo(x + dir * half, top)
        path.lineTo(x - dir * half, top)
        path.lineTo(x - dir * half, bottom)
        path.lineTo(x + dir * half, bottom)
        canvas.drawPath(path, p)
    }

    /** 花括号：中点为尖点。 */
    private fun brace(canvas: Canvas, p: Paint, x: Float, top: Float, mid: Float, bottom: Float, facingLeft: Boolean) {
        val path = Path()
        val h = bottom - top
        val w = if (facingLeft) h * 0.18f else -h * 0.18f
        path.moveTo(x + w, top)
        path.cubicTo(x - w * 0.6f, top + h * 0.18f, x + w * 0.8f, mid - h * 0.16f, x + w * 0.15f, mid)
        path.cubicTo(x + w * 0.8f, mid + h * 0.16f, x - w * 0.6f, bottom - h * 0.18f, x + w, bottom)
        canvas.drawPath(path, p)
    }

    /** 单/双竖线（行列式）：带 1.5° 左右微倾，避免机器感。 */
    private fun bar(canvas: Canvas, p: Paint, x: Float, top: Float, bottom: Float) {
        val tilt = (bottom - top) * 0.012f
        canvas.drawLine(x - tilt, top, x + tilt, bottom, p)
    }
}
