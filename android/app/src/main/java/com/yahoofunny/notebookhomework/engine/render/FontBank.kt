package com.yahoofunny.notebookhomework.engine.render

import android.content.Context
import android.graphics.Typeface
import android.util.Log
import java.io.File

/**
 * 字体库：内置开源字体 + 用户导入的字库包（欧陆词典式）。
 * 每个字库可含多套变体（variants），渲染时按种子混用，
 * 同一字符相邻出现尽量避开同一套 —— 与桌面版字库混用行为一致。
 */
class FontBank(private val context: Context) {

    data class Entry(
        val name: String,
        val dir: File,
        val fonts: List<File>,
        val isBundled: Boolean = false,
    )

    private val typefaceCache = HashMap<String, Typeface>()

    /** 重新扫描内置 + 已导入的字库包（导入/删除后调用）。 */
    fun list(): List<Entry> = buildList {
        add(
            Entry(
                name = "内置字体（霞鹜文楷）",
                dir = File(""),
                fonts = emptyList(),
                isBundled = true,
            )
        )
        val root = File(context.filesDir, "fontpacks")
        root.listFiles()?.forEach { pack ->
            if (pack.isDirectory) {
                val manifest = File(pack, "variants.json")
                val ordered: List<File> = runCatching {
                    if (!manifest.isFile()) return@runCatching emptyList()
                    val fonts = org.json.JSONObject(manifest.readText()).optJSONArray("fonts") ?: return@runCatching emptyList()
                    (0 until fonts.length()).mapNotNull { i ->
                        // 兼容桌面版的 Windows 路径分隔符
                        File(pack, fonts.optString(i).replace('\\', '/')).takeIf { it.isFile }
                    }
                }.getOrDefault(emptyList())
                val rest = pack.listFiles()
                    ?.filter { it.extension.equals("ttf", true) || it.extension.equals("otf", true) }
                    ?.filterNot { ordered.contains(it) }
                    ?.sortedBy { it.name } ?: emptyList()
                val fonts = ordered + rest
                if (fonts.isNotEmpty()) add(Entry(pack.name, pack, fonts))
            }
        }
    }

    fun typeface(file: File?): Typeface {
        if (file == null) return bundledTypeface()
        val key = file.absolutePath
        return typefaceCache.getOrPut(key) {
            runCatching { Typeface.createFromFile(file) }.getOrElse {
                Log.w("FontBank", "无法加载字体 $file", it)
                bundledTypeface()
            }
        }
    }

    private var bundled: Typeface? = null
    fun bundledTypeface(): Typeface =
        bundled ?: Typeface.createFromAsset(context.assets, "fonts/LXGWWenKai-Regular.ttf")
            .also { bundled = it }
}
