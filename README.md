# 作业本排版 / NotebookHomework

本地 Windows 排版工具。将 TXT、Markdown 或 MDX 原稿渲染到作业本背景，自动换行、分页并导出 PNG。

## 教程

从 [Releases](https://github.com/yahoofunny/NotebookHomework/releases) 下载 `NotebookHomework.exe` 双击打开，把下面的内容存成 `.txt` 后用「打开原稿」载入，或直接粘贴进编辑区。

原稿按「标题、段落、公式」组织：`#` 开头是标题，空行分段，`$...$` 是行内公式，`$$...$$` 单独占一行。以线性代数为例：

    # 习题 4.4 第 1 题

    设 $Q$ 为正交矩阵，则 $Q^{T}Q = I$。

    $$A = \begin{pmatrix} 1 & -\frac{1}{2} & \frac{1}{3} \\ -\frac{1}{2} & 1 & \frac{1}{2} \\ \frac{1}{3} & \frac{1}{2} & -1 \end{pmatrix}$$

矩阵用 `&` 分列、`\\` 分行，括号和竖线由程序手绘，可选六种环境：

| 环境 | 括号 |
| --- | --- |
| `pmatrix` | 圆括号 `( )` |
| `bmatrix` | 方括号 `[ ]` |
| `Bmatrix` | 花括号 `{ }` |
| `vmatrix` | 单竖线，行列式常用 |
| `Vmatrix` | 双竖线 |
| `matrix` | 无括号 |

求行列式时可以直接用 `vmatrix`，行距用 `\\[4pt]` 调节，矩阵里还能嵌套矩阵；换行时矩阵整体不会被拆开。矩阵要直接写在公式里，不能放进 `\frac`、`\sqrt`、上下标或 `\left…\right` 中，写错时程序会给出带行号的中文提示。

排版前按 `Ctrl+Enter` 预览第一页，满意后按 `Ctrl+Shift+S` 导出 PNG；点「换个笔迹」可以重抽一套随机排法。`\newpage` 明确另起一页。

## 使用

在 GitHub Releases 下载 `NotebookHomework.exe`，双击打开。点击「打开原稿」可导入 `.txt`、`.md`、`.markdown` 或 `.mdx`，也可以直接粘贴正文或载入示例。正文用 `$...$` 插入公式，`$$...$$` 可单独排一行。用 `\newpage` 可以明确另起一页。

公式里可以写矩阵，例如 `$\begin{pmatrix} 1 & 0 \\ 0 & 1 \end{pmatrix}$`：行之间用 `\\` 分隔，列之间用 `&` 分隔，括号和竖线由程序手绘。同样支持 `bmatrix`、`Bmatrix`、`vmatrix`、`Vmatrix` 和不带括号的 `matrix`，矩阵里还可以嵌套矩阵。矩阵要直接写在公式里，不能放进 `\left…\right`、`\frac` 或上下标中。

导入 Markdown 或 MDX 时，常用标题、强调和正文会转换成可编辑的作业原稿。表格按文本排版，内嵌 SVG 显示图示占位。MDX 的网页组件不会运行，公式使用应用内置的数学排版器。

左侧「导入文件夹」可以登记本地项目，双击「项目原稿」中的文件即可打开。底部「保存到」可独立指定任一项目的文件夹，也可以设为「每次选择文件夹」。

底部「导出名称」可修改，默认取原稿文件名或标题。单页导出为 `名称.png`，多页使用 `名称_01.png`、`名称_02.png`。同名内容再次导出时，整批文件会统一加上 `_第2次`，原有文件保留。

可拖动项目栏和设置栏旁的竖分隔线调宽度，拖动原稿与预览之间的横分隔线调高度。退出时会记住各区域尺寸。双击预览可打开大图，查看大图时可再次双击切换适合窗口和原始大小，也可以拖动图片、翻页或按 `Esc` 退出。

窗口较矮时，右侧设置栏可用滚轮或滚动条查看底部素材选项；滚轮仅在指针位于设置栏内时作用于该栏。

右侧可拖动滑块或直接输入数值。「墨水粗细」可以把笔画调粗或调细，「照片模糊」给整张图加上拍照失焦效果。两项设为 `0` 时使用原来的画质。`Ctrl+O` 打开原稿，`Ctrl+Enter` 预览第一页，`Ctrl+Shift+S` 导出 PNG。

「起伏概率」可在 0% 到 100% 之间调节，默认是 20%。上下与左右分别按这个概率抽样，并非每个字都移动；「起伏幅度」控制上下移动，「左右幅度」控制左右移动。两种幅度均可单独设为 0。点击「换个笔迹」可以重新抽取笔形、字距和位置，导出时沿用当前预览的随机结果。

「字距变化」单独控制词内与词间的松紧变化，默认 65%，调到 0 使用原版的字距变化。已有的「备选笔形.json」仍会参与选形，同一字相邻两次出现尽量避开相同笔形。

「字库混用」控制从本地微差字库抽取字形的概率，默认 100%。设置为 100% 时，每次出现的汉字、字母和数字都会从原字体及微差字体中选一套，相同字符连续两次出现会避开同一套；这不会把整行或整页换成另一种字体。设为 0 时只使用所选原字体及其已有备选笔形。没有微差字库清单时仍使用所选字体。

长原稿按页排版，只保留当前页及少量后续行的字形图片；不会在导出首页前先绘制全部页面。

程序自带小赖字体和默认横格，也可以选择本地 TTF 或 OTF 字体及空白作业本照片。已有「作业本细笔 日常全量」的本地项目目录可以继续使用相应的字库和原纸。个人字体、照片和作业原稿只放在自己的电脑上。

## 命令行

```powershell
.\NotebookHomework.exe --render .\原稿.txt --output .\结果 --name 第一部分
```

可以加 `--portable` 使用内置字体和默认横格，或加 `--ink-width 0.5 --photo-blur 1.4` 设置墨水粗细和照片模糊。指定 `--seed 42` 可复现相同的随机排法。排版失败时会在指定结果目录写入 `排版错误.txt`。

`--spacing-variation 0.65` 设置字距变化，`--font-variation 1` 设置字库混用概率，两者范围均为 0 到 1。`--horizontal-pixels 1.5` 设置左右浮动幅度，范围为 0 到 4 像素。本机已有自建字库时，继续优先使用该字库及其备选笔形；`--portable` 用于测试打包素材。

## 从自建字体生成微差字库

用已经校对的本地 TrueType 字体生成三套独立的微差字体：

```powershell
python .\scripts\build_font_bank.py --font "D:\字库\自建字体.ttf" --output "D:\字库\微差字库" --count 3
```

构建器在新文件中对原字形做小幅、平滑的局部轮廓变化。原字体文件保持不变，汉字、字母、数字和原有备选字形保留相同的字符映射及字宽。默认变化幅度为 `0.028`，可用 `--strength` 调整，范围大于 0 且不超过 `0.04`。`--count` 可选 1 到 5。当前构建器要求字体含 TrueType `glyf` 轮廓。

例如，以上命令会生成三份 `自建字体-Variant1.ttf` 至 `自建字体-Variant3.ttf`，以及原字体旁边的 `自建字体.variants.json` 清单。应用选择 `自建字体.ttf` 后会自动读取这份清单；保留原字体、清单和清单指向的微差文件即可。开启「字库混用」后，原字体加三份微差字体一共提供四套笔形。

修改或替换原字体后，请重新生成微差字库。为了降低多字库的内存占用，排版时只加载当前原稿需要的汉字以及公式相关字符。自建字体、微差字体、照片与原稿均保存在本机，不会随公开源码或默认 EXE 打包。

## 从源码构建

用 Windows x64 的 Python 安装 `requirements-desktop.txt` 中的依赖。在 [小赖字体发布页](https://github.com/lxgw/kose-font/releases) 下载 `Xiaolai-Regular.ttf`，放到 `desktop_assets` 目录，然后运行以下命令。成品位于 `dist` 目录。

```powershell
python -m pip install -r requirements-desktop.txt
pwsh -File .\build_desktop.ps1
```

内置小赖字体采用 SIL Open Font License 1.1。许可文本随源码和 EXE 提供。[字体许可](desktop_assets/Xiaolai-OFL.txt)

## 验证

```powershell
python -m unittest discover -s tests -v
```

验证随机选形、微差字库覆盖与字宽、起伏概率、长文分页、重名导出，以及首页预览与导出一致性。使用默认素材的渲染测试需要构建时使用的字体文件。

## Android 版

`android/` 目录是 Android 版（Kotlin + Jetpack Compose），作业本底纸、六种矩阵环境、字库混用、逐字抖动与桌面版一致，内置开源手写字体「霞鹜文楷」（OFL 1.1，许可随附于 `android/app/src/main/assets/fonts/OFL.txt`）。

- 构建：用 Android Studio 打开 `android/` 目录，或命令行 `gradlew assembleDebug`（需要 JDK 17 与 Android SDK）
- APK 输出：`android/app/build/outputs/apk/debug/app-debug.apk`
- 单测：`gradlew testDebugUnitTest`（原稿与公式解析器，纯 JVM）
- 字库包（欧陆词典式）：zip 里放 `.ttf`/`.otf` 字体和可选的 `variants.json` 微差字体清单，在 App 里点「导入字库包」选择 zip 即可安装使用
