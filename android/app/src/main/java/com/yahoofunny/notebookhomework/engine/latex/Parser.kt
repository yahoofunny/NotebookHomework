package com.yahoofunny.notebookhomework.engine.latex

/**
 * 极简 LaTeX 数学解析器，覆盖作业常用写法：
 * 数字/字母/希腊字母、\frac、\sqrt、上下标、\left…\right、
 * 六种矩阵环境（支持嵌套与 \\[4pt] 行距）。
 * 纯 Kotlin 实现，不依赖 Android，可直接在 JVM 上单测。
 */
class LatexParser(private val input: String, private val line: Int = 0) {

    private var pos = 0

    fun parseAll(): List<MathNode> {
        val result = parseSeq()
        if (pos < input.length) throw fail("存在无法解析的内容：${input.substring(pos)}")
        return result
    }

    /** 解析一段序列，直到输入结束或遇到 stop 命令（\right / \end）。 */
    private fun parseSeq(stop: String? = null): List<MathNode> {
        val items = mutableListOf<MathNode>()
        while (pos < input.length) {
            if (stop != null && peekCommand() == stop) break
            val c = input[pos]
            when {
                c == '^' || c == '_' -> {
                    val isSup = c == '^'
                    pos++
                    val arg = readArgument()
                    if (items.isEmpty()) throw fail("上下标缺少底数")
                    val base = items.removeAt(items.size - 1)
                    val argNode = if (arg.size == 1) arg[0] else MathNode.Seq(arg)
                    items.add(
                        when {
                            base is MathNode.Script && isSup -> MathNode.Script(base.base, base.sub, argNode)
                            base is MathNode.Script -> MathNode.Script(base.base, argNode, base.sup)
                            isSup -> MathNode.Script(base, null, argNode)
                            else -> MathNode.Script(base, argNode, null)
                        }
                    )
                }
                c == '}' || c == '&' -> return items
                else -> parseAtom()?.let { items.add(it) }
            }
        }
        return items
    }

    /** 解析单个原子（字符连写 / 命令 / 花括号组），脚本在 parseSeq 层处理。 */
    private fun parseAtom(): MathNode? {
        if (pos >= input.length) return null
        val c = input[pos]
        if (c == '\\') {
            val cmd = peekCommand()
            return when {
                cmd == "\\left" -> parseDelimited()
                cmd == "\\begin" -> parseMatrix()
                cmd == "\\frac" || cmd == "\\tfrac" || cmd == "\\dfrac" -> parseFrac()
                cmd == "\\sqrt" -> parseSqrt()
                cmd == "\\mathrm" || cmd == "\\operatorname" || cmd == "\\mathbf" ||
                    cmd == "\\mathit" || cmd == "\\mathsf" || cmd == "\\mathbb" || cmd == "\\text" ->
                    parseStyled(cmd)
                cmd == "\\right" || cmd == "\\end" -> null
                else -> {
                    val symbol = COMMANDS[cmd.substringAfter('\\')]
                    pos += cmd.length
                    if (symbol != null) MathNode.Text(symbol)
                    else when (cmd) {
                        "\\thinspace" -> MathNode.Space(1.0 / 6.0)
                        "\\," -> MathNode.Space(1.0 / 6.0)
                        "\\;" -> MathNode.Space(5.0 / 18.0)
                        "\\!" -> MathNode.Space(-1.0 / 6.0)
                        "\\quad" -> MathNode.Space(1.0)
                        "\\qquad" -> MathNode.Space(2.0)
                        "\\ " -> MathNode.Space(0.33)
                        "\\{" -> MathNode.Text("{")
                        "\\}" -> MathNode.Text("}")
                        else -> MathNode.Text(cmd) // 未知命令原样保留，便于用户看到问题
                    }
                }
            }
        }
        if (c == '{') return MathNode.Seq(parseBalanced())
        // 普通字符连写
        val start = pos
        while (pos < input.length) {
            val n = input[pos]
            if (n == '\\' || n == '{' || n == '}' || n == '&' || n == '^' || n == '_') break
            pos++
        }
        return MathNode.Text(input.substring(start, pos))
    }

    private fun parseDelimited(): MathNode {
        pos += "\\left".length
        val left = readDelimiter()
        val body = parseSeq(stop = "\\right")
        expectCommand("\\right")
        val right = readDelimiter()
        return MathNode.Delimited(left, body, right)
    }

    private fun readDelimiter(): String {
        if (pos >= input.length) throw fail("定界符缺少内容")
        return when (val c = input[pos]) {
            '\\' -> {
                val cmd = peekCommand()
                pos += cmd.length
                when (cmd) {
                    "\\{" -> "{"
                    "\\}" -> "}"
                    "\\|" -> "‖"
                    "\\." -> ""
                    else -> cmd
                }
            }
            '.' -> { pos++; "" }
            else -> { pos++; c.toString() }
        }
    }

    private fun parseMatrix(): MathNode {
        expectCommand("\\begin")
        val name = readBalancedInner()
        val env = MatrixEnv.fromName(name)
            ?: throw fail("只支持 pmatrix、bmatrix、Bmatrix、vmatrix、Vmatrix 和 matrix 矩阵环境")
        // 矩阵体从 \begin{env} 之后到配对的 \end 之前，中间没有外层花括号
        val bodyStart = pos
        var envDepth = 0
        var bodyEnd = -1
        var i = pos
        while (i < input.length) {
            when {
                input.startsWith("\\begin", i) -> { envDepth++; i += "\\begin".length }
                input.startsWith("\\end", i) -> {
                    if (envDepth == 0) { bodyEnd = i; break }
                    envDepth--; i += "\\end".length
                }
                else -> i++
            }
        }
        if (bodyEnd < 0) throw fail("缺少配对的 \\end{$name}")
        val body = input.substring(bodyStart, bodyEnd)
        pos = bodyEnd
        val rowGap = body.substringAfter("\\[", "")
            .takeWhile { it.isDigit() || it == '.' }
            .toDoubleOrNull()
        val rows = splitTopLevel(body, "\\\\").map { rawRow ->
            splitTopLevel(rawRow, "&").map { cell ->
                LatexParser(cell, line).parseAll()
            }
        }
        expectCommand("\\end")
        val endName = readBalancedInner()
        if (endName != name) throw fail("\\begin{$name} 与 \\end{$endName} 不配对")
        return MathNode.Matrix(env, rows, rowGap)
    }

    private fun parseFrac(): MathNode {
        pos += "\\frac".length
        val num = parseBalanced(allowMatrix = false)
        val den = parseBalanced(allowMatrix = false)
        return MathNode.Frac(num, den)
    }

    private fun parseSqrt(): MathNode {
        pos += "\\sqrt".length
        return MathNode.Sqrt(parseBalanced(allowMatrix = false))
    }

    private fun parseStyled(style: String): MathNode {
        pos += style.length
        return MathNode.Styled(style, parseBalanced())
    }

    /** 读取一个参数：{…} 整体，或单个原子（字符/命令）。 */
    private fun readArgument(): List<MathNode> {
        if (pos < input.length && input[pos] == '{') {
            return parseBalanced(allowMatrix = false)
        }
        val atom = parseAtom() ?: throw fail("缺少参数")
        return listOf(atom)
    }

    private fun parseBalanced(allowMatrix: Boolean = true): List<MathNode> {
        val inner = readBalancedInner()
        if (!allowMatrix && inner.contains("\\begin")) {
            throw fail("矩阵不能放进 \\frac、\\sqrt 或上下标中")
        }
        return LatexParser(inner, line).parseAll()
    }

    /** 读取配对的 {…} 内部文本（不含外层括号），pos 停在 } 之后。 */
    private fun readBalancedInner(): String {
        if (pos >= input.length || input[pos] != '{') throw fail("缺少 {")
        var depth = 0
        val start = pos
        while (pos < input.length) {
            when (input[pos]) {
                '{' -> depth++
                '}' -> {
                    depth--
                    if (depth == 0) {
                        val inner = input.substring(start + 1, pos)
                        pos++
                        return inner
                    }
                }
            }
            pos++
        }
        throw fail("缺少配对的 }")
    }

    /** 在 brace 与 begin/end 深度都为 0 处按分隔符切分。 */
    private fun splitTopLevel(text: String, separator: String): List<String> {
        val parts = mutableListOf<String>()
        var brace = 0
        var env = 0
        var i = 0
        var start = 0
        while (i < text.length) {
            when {
                text[i] == '{' -> brace++
                text[i] == '}' -> brace--
                text.startsWith("\\begin", i) -> { env++; i += "\\begin".length - 1 }
                text.startsWith("\\end", i) -> { env--; i += "\\end".length - 1 }
                brace == 0 && env == 0 && text.startsWith(separator, i) -> {
                    parts.add(text.substring(start, i))
                    i += separator.length
                    // 跳过行距参数（如 \\[4pt]）与空白
                    while (i < text.length &&
                        (text[i] == '\n' || text[i] == '\r' || text[i] == ' ' || text[i] == '[')
                    ) {
                        if (text[i] == '[') {
                            val close = text.indexOf(']', i)
                            if (close < 0) throw fail("行距参数缺少 ]")
                            i = close + 1
                        } else i++
                    }
                    start = i
                    continue
                }
            }
            i++
        }
        parts.add(text.substring(start))
        return parts
    }

    /** 从当前位置读取命令名（含反斜杠）；非字母命令返回两字符（如 \^、\{、\\）。 */
    private fun peekCommand(): String {
        if (pos >= input.length || input[pos] != '\\') return ""
        var end = pos + 1
        while (end < input.length && input[end].isLetter()) end++
        return if (end == pos + 1) {
            if (end < input.length) input.substring(pos, end + 1) else input.substring(pos)
        } else input.substring(pos, end)
    }

    private fun expectCommand(expected: String) {
        val cmd = peekCommand()
        if (cmd != expected) throw fail("缺少 \\$expected")
        pos += cmd.length
    }

    private fun fail(message: String) = LatexParseException(message, line)

    /** 希腊字母与常用符号映射（Unicode 直接参与渲染）。 */
    companion object {
        val COMMANDS: Map<String, String> = mapOf(
            "alpha" to "α", "beta" to "β", "gamma" to "γ", "delta" to "δ",
            "epsilon" to "ε", "varepsilon" to "ε", "zeta" to "ζ", "eta" to "η",
            "theta" to "θ", "iota" to "ι", "kappa" to "κ", "lambda" to "λ",
            "mu" to "μ", "nu" to "ν", "xi" to "ξ", "omicron" to "ο",
            "pi" to "π", "rho" to "ρ", "sigma" to "σ", "tau" to "τ",
            "upsilon" to "υ", "phi" to "φ", "varphi" to "φ", "chi" to "χ",
            "psi" to "ψ", "omega" to "ω",
            "Gamma" to "Γ", "Delta" to "Δ", "Theta" to "Θ", "Lambda" to "Λ",
            "Xi" to "Ξ", "Pi" to "Π", "Sigma" to "Σ", "Phi" to "Φ",
            "Psi" to "Ψ", "Omega" to "Ω",
            "infty" to "∞", "pm" to "±", "mp" to "∓", "times" to "×",
            "div" to "÷", "cdot" to "·", "dots" to "…", "cdots" to "⋯",
            "vdots" to "⋮", "ddots" to "⋱", "neq" to "≠", "le" to "≤",
            "leq" to "≤", "ge" to "≥", "geq" to "≥", "ll" to "≪", "gg" to "≫",
            "approx" to "≈", "equiv" to "≡", "propto" to "∝", "to" to "→",
            "rightarrow" to "→", "leftarrow" to "←", "Rightarrow" to "⇒",
            "Leftrightarrow" to "⇔", "in" to "∈", "notin" to "∉", "ni" to "∋",
            "subset" to "⊂", "subseteq" to "⊆", "supset" to "⊃", "supseteq" to "⊇",
            "cup" to "∪", "cap" to "∩", "setminus" to "∖", "sum" to "∑",
            "prod" to "∏", "int" to "∫", "oint" to "∮", "partial" to "∂",
            "nabla" to "∇", "forall" to "∀", "exists" to "∃", "neg" to "¬",
            "emptyset" to "∅", "perp" to "⊥", "parallel" to "∥", "angle" to "∠",
            "sim" to "∼", "cong" to "≅", "circ" to "∘", "star" to "⋆",
            "mod" to "mod", "prime" to "′", "hbar" to "ℏ", "ell" to "ℓ",
            "Re" to "ℜ", "Im" to "ℑ",
        )
    }
}
