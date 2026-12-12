package com.yahoofunny.notebookhomework.engine.latex

/** 矩阵环境：括号由渲染器手绘，与桌面版 notebook_math.py 保持一致。 */
enum class MatrixEnv(val left: String?, val right: String?) {
    PMATRIX("(", ")"),
    BMATRIX("[", "]"),
    BBMATRIX("{", "}"),
    VMATRIX("|", "|"),
    VVMATRIX("‖", "‖"),
    MATRIX(null, null);

    companion object {
        fun fromName(name: String): MatrixEnv? = when (name) {
            "pmatrix" -> PMATRIX
            "bmatrix" -> BMATRIX
            "Bmatrix" -> BBMATRIX
            "vmatrix" -> VMATRIX
            "Vmatrix" -> VVMATRIX
            "matrix" -> MATRIX
            else -> null
        }
    }
}

/** 数学公式的抽象语法树。 */
sealed class MathNode {
    /** 一串普通字符（数字、字母、符号、希腊字母的 Unicode 形式）。 */
    data class Text(val text: String) : MathNode()

    /** 横向空白，widthEm 以当前字号的全角宽为单位。 */
    data class Space(val widthEm: Double) : MathNode()

    /** 上下标：base 为单个原子，sub/sup 各至多一个。 */
    data class Script(val base: MathNode, val sub: MathNode?, val sup: MathNode?) : MathNode()

    data class Frac(val num: List<MathNode>, val den: List<MathNode>) : MathNode()

    data class Sqrt(val body: List<MathNode>) : MathNode()

    /** \mathrm、\operatorname 等字体风格包装。 */
    data class Styled(val style: String, val body: List<MathNode>) : MathNode()

    /** \left…\right 定界符，left/right 为显示字符（"." 表示不画）。 */
    data class Delimited(val left: String, val body: List<MathNode>, val right: String) : MathNode()

    /** 矩阵：rows[行][列]，每个单元格是一段公式；rowGapEm 为 \\[4pt] 之类行距。 */
    data class Matrix(
        val env: MatrixEnv,
        val rows: List<List<List<MathNode>>>,
        val rowGapEm: Double?,
    ) : MathNode()

    /** 同一层级的连续节点。 */
    data class Seq(val items: List<MathNode>) : MathNode()
}

/** 带行号的公式错误，消息面向用户（中文）。 */
class LatexParseException(message: String, val line: Int) :
    Exception("第 $line 行的公式：$message")
