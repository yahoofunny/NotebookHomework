package com.yahoofunny.notebookhomework

import android.os.Bundle
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.material3.MaterialTheme
import androidx.lifecycle.lifecycleScope
import com.yahoofunny.notebookhomework.engine.render.FontBank
import com.yahoofunny.notebookhomework.engine.render.FontPackImporter
import com.yahoofunny.notebookhomework.engine.render.PageRenderer
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        // 命令行/自动化入口：
        //   --es auto_export 1                         渲染内置示例并保存 PNG 后退出
        //   --es import_pack /sdcard/Download/字库.zip  先导入该字库包再用它渲染
        if (intent.getStringExtra("auto_export") != null) {
            lifecycleScope.launch(Dispatchers.Default) {
                runCatching {
                    val context = applicationContext
                    val bank = FontBank(context)
                    var entry = bank.list().first()
                    intent.getStringExtra("import_pack")?.let { path ->
                        val file = File(path)
                        if (!file.isFile()) error("字库包不存在：$path")
                        val imported = file.inputStream().use {
                            FontPackImporter.importZip(context, file.nameWithoutExtension, it)
                        }
                        Log.i("AutoExport", "imported ${imported.name} (${imported.fontCount} fonts)")
                        entry = bank.list().first { it.name == imported.name }
                    }
                    val renderer = PageRenderer(context, bank, entry, seed = 20261213)
                    val pages = renderer.render(renderer.parse(SAMPLE_SOURCE))
                    val dir = File(context.getExternalFilesDir(null), "作业本排版")
                    val files = renderer.savePages(pages, dir, "手写作业-${entry.name}")
                    Log.i("AutoExport", "exported ${files.size} pages with '${entry.name}' to ${dir.absolutePath}")
                }.onFailure { Log.e("AutoExport", "failed", it) }
                withContext(Dispatchers.Main) { finish() }
            }
            return
        }

        setContent {
            MaterialTheme {
                HomeScreen()
            }
        }
    }
}
