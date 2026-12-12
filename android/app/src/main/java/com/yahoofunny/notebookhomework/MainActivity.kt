package com.yahoofunny.notebookhomework

import android.os.Bundle
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.material3.MaterialTheme
import androidx.lifecycle.lifecycleScope
import com.yahoofunny.notebookhomework.engine.render.FontBank
import com.yahoofunny.notebookhomework.engine.render.PageRenderer
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)

        // 命令行/自动化导出入口：am start --es auto_export 1（渲染内置示例并保存 PNG 后退出）
        if (intent.getStringExtra("auto_export") != null) {
            lifecycleScope.launch(Dispatchers.Default) {
                runCatching {
                    val context = applicationContext
                    val bank = FontBank(context)
                    val entry = bank.list().first()
                    val renderer = PageRenderer(context, bank, entry, seed = 20261213)
                    val pages = renderer.render(renderer.parse(SAMPLE_SOURCE))
                    val dir = File(context.getExternalFilesDir(null), "作业本排版")
                    val files = renderer.savePages(pages, dir, "手写作业")
                    Log.i("AutoExport", "exported ${files.size} pages to ${dir.absolutePath}")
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
