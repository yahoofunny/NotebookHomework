# 作业本排版 / NotebookHomework

本地 Windows 排版工具。将 TXT、Markdown 或 MDX 原稿渲染到作业本背景，自动换行、分页并导出 PNG。

## 使用

在 GitHub Releases 下载 `NotebookHomework.exe`，双击打开。点击「打开原稿」可导入 `.txt`、`.md`、`.markdown` 或 `.mdx`，也可以直接粘贴正文或载入示例。正文用 `$...$` 插入公式，`$$...$$` 可单独排一行。用 `\newpage` 可以明确另起一页。

公式里可以写矩阵，例如 `$\begin{pmatrix} 1 & 0 \\ 0 & 1 \end{pmatrix}$`：行之间用 `\\` 分隔，列之间用 `&` 分隔，括号和竖线由程序手绘。同样支持 `bmatrix`、`Bmatrix`、`vmatrix`、`Vmatrix` 和不带括号的 `matrix`，矩阵里还可以嵌套矩阵。矩阵要直接写在公式里，不能放进 `\left…\right`、`\frac` 或上下标中。

导入 Markdown 或 MDX 时，常用标题、强调和正文会转换成可编辑的作业原稿。表格按文本排版，内嵌 SVG 显示图示占位。MDX 的网页组件不会运行，公式使用应用内置的数学排版器。

左侧「导入文件夹」可以登记本地项目，双击「项目原稿」中的文件即可打开。底部「保存到」可独立指定任一项目的文件夹，也可以设为「每次选择文件夹」。

底部「导出名称」可修改，默认取原稿文件名或标题。单页导出为 `名称.png`，多页使用 `名称_01.png`、`名称_02.png`。同名内容再次导出时，整批文件会统一加上 `_第2次`，原有文件保留。

可拖动项目栏和设置栏旁的竖分隔线调宽度，拖动原稿与预览之间的横分隔线调高度。退出时会记住各区域尺寸。双击预览可打开大图，查看大图时可再次双击切换适合窗口和原始大小，也可以拖动图片、翻页或按 `Esc` 退出。

右侧可拖动滑块或直接输入数值。「墨水粗细」可以把笔画调粗或调细，「照片模糊」给整张图加上拍照失焦效果。两项设为 `0` 时使用原来的画质。`Ctrl+O` 打开原稿，`Ctrl+Enter` 预览第一页，`Ctrl+Shift+S` 导出 PNG。

「起伏概率」可在 0% 到 100% 之间调节，默认是 20%。它决定每个字有多大概率轻微上移或下移。字距也有少量随机变化。点击「换个笔迹」可以查看同一原稿的另一种排法，导出时沿用当前预览的随机结果。

程序自带小赖字体和默认横格，也可以选择本地 TTF 或 OTF 字体及空白作业本照片。已有「作业本细笔 日常全量」的本地项目目录可以继续使用相应的字库和原纸。个人字体、照片和作业原稿只放在自己的电脑上。

## 命令行

```powershell
.\NotebookHomework.exe --render .\原稿.txt --output .\结果 --name 第一部分
```

可以加 `--portable` 使用内置字体和默认横格，或加 `--ink-width 0.5 --photo-blur 1.4` 设置墨水粗细和照片模糊。指定 `--seed 42` 可复现相同的随机排法。排版失败时会在指定结果目录写入 `排版错误.txt`。

## 从源码构建

用 Windows x64 的 Python 安装 `requirements-desktop.txt` 中的依赖。在 [小赖字体发布页](https://github.com/lxgw/kose-font/releases) 下载 `Xiaolai-Regular.ttf`，放到 `desktop_assets` 目录，然后运行以下命令。成品位于 `dist` 目录。

```powershell
python -m pip install -r requirements-desktop.txt
pwsh -File .\build_desktop.ps1
```

内置小赖字体采用 SIL Open Font License 1.1。许可文本随源码和 EXE 提供。[字体许可](desktop_assets/Xiaolai-OFL.txt)
