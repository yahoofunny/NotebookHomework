package com.yahoofunny.notebookhomework

import android.content.Context
import android.graphics.Bitmap
import android.net.Uri
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.yahoofunny.notebookhomework.engine.render.FontBank
import com.yahoofunny.notebookhomework.engine.render.FontPackImporter
import com.yahoofunny.notebookhomework.engine.render.PageRenderer
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.io.File

val SAMPLE_SOURCE = """# 习题 4.4 第 1 题

设 ${'$'}Q${'$'} 为正交矩阵，则 ${'$'}Q^{T}Q = I${'$'}。

${'$'}${'$'}A = \begin{pmatrix} 1 & -\frac{1}{2} & \frac{1}{3} \\ -\frac{1}{2} & 1 & \frac{1}{2} \\ \frac{1}{3} & \frac{1}{2} & -1 \end{pmatrix}${'$'}${'$'}

行列式：

${'$'}${'$'}\left|A-\lambda I\right| = \begin{vmatrix} 1-\lambda & 1 \\ -1 & 1-\lambda \end{vmatrix}${'$'}${'$'}
"""

@Composable
fun HomeScreen() {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val bank = remember { FontBank(context) }
    var packs by remember { mutableStateOf(bank.list()) }
    var selectedPack by remember { mutableStateOf(packs.first().name) }
    var source by remember { mutableStateOf(SAMPLE_SOURCE) }
    var pages by remember { mutableStateOf<List<Bitmap>>(emptyList()) }
    var pageIndex by remember { mutableStateOf(0) }
    var error by remember { mutableStateOf<String?>(null) }
    var rendering by remember { mutableStateOf(false) }

    val pickZip = rememberLauncherForActivityResult(
        ActivityResultContracts.OpenDocument()
    ) { uri: Uri? ->
        uri ?: return@rememberLauncherForActivityResult
        // 解压大字体包放后台线程，避免界面卡死
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                FontPackImporter.importZip(context, uri)
            }
            result.onSuccess { imported ->
                packs = bank.list()
                selectedPack = imported.name
                error = null
                Toast.makeText(context, "已导入字库包：${imported.name}（${imported.fontCount} 套字体）", Toast.LENGTH_LONG).show()
            }.onFailure { e ->
                Toast.makeText(context, "导入失败：${e.message}", Toast.LENGTH_LONG).show()
            }
        }
    }

    fun render() {
        if (rendering) return
        val packName = selectedPack
        val packList = packs
        rendering = true
        scope.launch {
            val result = withContext(Dispatchers.Default) {
                runCatching {
                    val entry = packList.firstOrNull { it.name == packName } ?: packList.first()
                    val renderer = PageRenderer(context, bank, entry, seed = 20261213)
                    renderer.render(renderer.parse(source))
                }
            }
            result.onSuccess { newPages ->
                pages = newPages
                pageIndex = 0
                error = null
            }.onFailure { e ->
                pages = emptyList()
                error = e.message ?: "排版失败"
            }
            rendering = false
        }
    }

    fun export() {
        if (pages.isEmpty() || rendering) return
        val currentPages = pages
        scope.launch {
            val result = withContext(Dispatchers.IO) {
                runCatching {
                    val dir = File(context.getExternalFilesDir(null), "作业本排版")
                    val renderer = PageRenderer(context, bank, packs.first(), seed = 20261213)
                    renderer.savePages(currentPages, dir, "手写作业")
                }
            }
            result.onSuccess { files ->
                Toast.makeText(context, "已导出 ${files.size} 页", Toast.LENGTH_LONG).show()
            }.onFailure { e ->
                Toast.makeText(context, "导出失败：${e.message}", Toast.LENGTH_LONG).show()
            }
        }
    }

    // 启动即用示例原稿渲染一遍，打开就能看到效果
    LaunchedEffect(Unit) { render() }

    MaterialTheme {
        Surface(Modifier.fillMaxSize()) {
            Column(
                Modifier
                    .fillMaxSize()
                    .verticalScroll(rememberScrollState())
                    .padding(12.dp)
            ) {
                Text("作业本排版（Android 版）", fontSize = 20.sp)
                Spacer(Modifier.height(8.dp))
                Row(Modifier.horizontalScroll(rememberScrollState()), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Button(onClick = { render() }, enabled = !rendering) { Text("预览") }
                    Button(onClick = { export() }, enabled = !rendering && pages.isNotEmpty()) { Text("导出 PNG") }
                    Button(onClick = { pickZip.launch(arrayOf("application/zip", "application/x-zip-compressed", "application/octet-stream")) }, enabled = !rendering) { Text("导入字库包") }
                }
                Spacer(Modifier.height(4.dp))
                Row(
                    Modifier
                        .background(MaterialTheme.colorScheme.secondaryContainer)
                        .clickable(enabled = !rendering) {
                            val index = packs.indexOfFirst { it.name == selectedPack }
                            selectedPack = packs[(index + 1).mod(packs.size)].name
                            render()
                        }
                        .padding(horizontal = 12.dp, vertical = 8.dp)
                ) {
                    Text("字库：$selectedPack（点击切换）", fontSize = 14.sp)
                }
                if (rendering) {
                    Text("渲染中…（首次切换字库需加载字体，请稍候）", color = MaterialTheme.colorScheme.primary, fontSize = 13.sp)
                }
                Spacer(Modifier.height(8.dp))
                OutlinedTextField(
                    value = source,
                    onValueChange = { source = it },
                    modifier = Modifier
                        .fillMaxWidth()
                        .height(260.dp),
                    label = { Text("原稿（# 标题 / \$…\$ 公式 / pmatrix 矩阵）") },
                )
                Spacer(Modifier.height(8.dp))
                error?.let {
                    Text("排版错误：$it", color = MaterialTheme.colorScheme.error, fontSize = 14.sp)
                    Spacer(Modifier.height(8.dp))
                }
                if (pages.isNotEmpty()) {
                    Image(
                        bitmap = pages[pageIndex].asImageBitmap(),
                        contentDescription = "预览第 ${pageIndex + 1} 页",
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable { pageIndex = (pageIndex + 1) % pages.size },
                    )
                    Text("第 ${pageIndex + 1} / ${pages.size} 页（点图翻页）", fontSize = 13.sp)
                }
            }
        }
    }
}
