package com.yahoofunny.notebookhomework.engine

import com.yahoofunny.notebookhomework.engine.latex.LatexParseException
import com.yahoofunny.notebookhomework.engine.latex.MathNode

/** 原稿中的一段内容。 */
sealed class Block {
    data class Title(val text: String) : Block()
    data class Paragraph(val spans: List<Span>) : Block()
    data class DisplayMath(val latex: String, val line: Int) : Block()
    data object PageBreak : Block()
}

/** 段落内的一段文本或行内公式。 */
data class Span(val text: String, val isMath: Boolean)

/**
 * 原稿解析：TXT → 块序列。
 * 规则与桌面版一致：`#` 标题、空行分段、`$...$` 行内公式、
 * `$$...$$` 单独一行公式、`\newpage` 分页。
 */
class SourceParser {

    fun parse(text: String): List<Block> {
        val blocks = mutableListOf<Block>()
        var paragraph = mutableListOf<Span>()
        val lines = text.replace("\r\n", "\n").split('\n')

        fun flushParagraph() {
            if (paragraph.isNotEmpty()) {
                blocks.add(Block.Paragraph(paragraph))
                paragraph = mutableListOf()
            }
        }

        for ((index, raw) in lines.withIndex()) {
            val lineNo = index + 1
            val line = raw.trimEnd()
            when {
                line.isBlank() -> flushParagraph()
                line.startsWith("# ") -> {
                    flushParagraph()
                    blocks.add(Block.Title(line.removePrefix("# ").trim()))
                }
                line == "\\newpage" -> {
                    flushParagraph()
                    blocks.add(Block.PageBreak)
                }
                line.startsWith("$$") -> {
                    flushParagraph()
                    if (line.length < 4 || !line.endsWith("$$")) {
                        throw LatexParseException("单独一行的公式要以 $$ 开头和结尾", lineNo)
                    }
                    blocks.add(Block.DisplayMath(line.substring(2, line.length - 2).trim(), lineNo))
                }
                else -> paragraph.addAll(parseParagraphLine(line, lineNo))
            }
        }
        flushParagraph()
        return blocks
    }

    private fun parseParagraphLine(line: String, lineNo: Int): List<Span> {
        val spans = mutableListOf<Span>()
        var textStart = 0
        var i = 0
        var mathOpen = false
        while (i < line.length) {
            if (line[i] == '$') {
                if (mathOpen) {
                    spans.add(Span(line.substring(textStart + 1, i), true))
                    mathOpen = false
                    textStart = i + 1
                } else {
                    if (i > textStart) spans.add(Span(line.substring(textStart, i), false))
                    mathOpen = true
                    textStart = i
                }
            }
            i++
        }
        if (mathOpen) throw LatexParseException("缺少配对的 $", lineNo)
        if (textStart < line.length) spans.add(Span(line.substring(textStart), false))
        return spans
    }
}

/** 渲染引擎用到的公式结构占位（解析结果直接复用 Latex 解析器）。 */
typealias MathTree = List<MathNode>
