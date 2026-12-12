package com.yahoofunny.notebookhomework.engine.render

import android.content.Context
import android.net.Uri
import android.util.Log
import java.io.File
import java.util.zip.ZipInputStream

/**
 * 字库包导入（欧陆词典式）：选择 zip → 解压到应用字库目录 → 立即可用。
 *
 * 字库包是一个 zip，里面至少一个 .ttf/.otf 字体，可选：
 *  - variants.json：{"fonts": ["主字体.ttf", "Variant1.ttf", ...]} 微差字库清单
 *  - 备选笔形.json / 参考字距.json（后续版本使用）
 *  - paper.jpg 作业本底纸照片（后续版本使用）
 */
object FontPackImporter {

    private fun packsDir(context: Context) = File(context.filesDir, "fontpacks")

    data class ImportResult(val name: String, val fontCount: Int)

    fun importZip(context: Context, uri: Uri): Result<ImportResult> = runCatching {
        val displayName = uri.lastPathSegment?.substringAfterLast('/') ?: "字库包"
        val baseName = displayName.substringBeforeLast('.').ifBlank { "字库包" }
        val safeName = baseName.replace(Regex("[\\\\/:*?\"<>|]"), "_").trim()
        val target = File(packsDir(context), safeName)
        if (target.exists()) target.deleteRecursively()
        target.mkdirs()

        var fontCount = 0
        context.contentResolver.openInputStream(uri)?.use { input ->
            ZipInputStream(input).use { zip ->
                var entry = zip.nextEntry
                while (entry != null) {
                    val entryName = entry.name.replace('\\', '/')
                    if (entry.isDirectory || entryName.contains("..")) {
                        zip.closeEntry()
                        entry = zip.nextEntry
                        continue
                    }
                    val out = File(target, entryName.substringAfterLast('/'))
                    if (out.name.isNotBlank()) {
                        out.outputStream().use { zip.copyTo(it) }
                        if (out.extension.equals("ttf", true) || out.extension.equals("otf", true)) {
                            fontCount++
                        }
                    }
                    zip.closeEntry()
                    entry = zip.nextEntry
                }
            }
        } ?: error("无法打开所选文件")

        if (fontCount == 0) {
            target.deleteRecursively()
            error("字库包里没有找到 .ttf 或 .otf 字体文件")
        }
        Log.i("FontPackImporter", "导入字库包 $safeName，共 $fontCount 套字体")
        ImportResult(safeName, fontCount)
    }

    fun delete(context: Context, name: String) {
        File(packsDir(context), name).deleteRecursively()
    }
}
