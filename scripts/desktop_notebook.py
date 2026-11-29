"""Native Windows interface for the notebook text renderer."""

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import sys
from queue import Empty, SimpleQueue
from tempfile import TemporaryDirectory
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from PIL import Image, ImageTk


TITLE = '作业本排版'
ROOT = Path(__file__).resolve().parents[1]
ASSETS = Path(getattr(sys, '_MEIPASS', ROOT))/'desktop_assets'
PREFS = Path(os.environ.get('LOCALAPPDATA', Path.home()))/'NotebookHomework'/'settings.json'
SAMPLE = ('# 概率论练习\n从八个球中不放回抽取三个，记抽到的红球数为 $X$。\n'
          '总取法为 $C_8^3=56$。\n'
          '$P(X=k)=\\frac{C_5^k C_3^{3-k}}{C_8^3}$\n其中 $k=0,1,2,3$。')
CONTROLS = (
    ('font_scale', '字号', 80, 120, 100, 100, '%', 1),
    ('letter_spacing', '额外字距', -6, 10, 0, 100, '%', 1),
    ('line_scale', '行距', 82, 125, 100, 100, '%', 1),
    ('drift_probability', '单字起伏', 0, 100, 20, 100, '%', 1),
    ('drift_pixels', '起伏幅度', 0, 6, 3, 1, ' 像素', .5),
)


@dataclass(frozen=True)
class Materials:
    font: Path
    paper: Path | None
    records: Path | None = None
    spacing_file: Path | None = None


def default_materials(*, portable=False):
    if not portable:
        executable_dir = Path(sys.executable).resolve().parent
        projects = (ROOT, executable_dir, executable_dir.parent, Path('D:/LocalHomeworkImageAI'))
        for project in projects:
            font_dir = project/'字库验收'/'按样张全量版'/'日常笔迹版'
            font = font_dir/'NotebookPen-Example-Everyday-Regular.ttf'
            if font.is_file():
                paper = project/'references'/'user_20261127'/'IMG20261127105835.jpg'
                records = font_dir/'备选笔形.json'
                spacing = font_dir/'参考字距.json'
                if not spacing.is_file():
                    spacing = project/'字库验收'/'完整字库'/'参考字距.json'
                return Materials(font, paper if paper.is_file() else None,
                                 records if records.is_file() else None,
                                 spacing if spacing.is_file() else None)
    font = ASSETS/'Xiaolai-Regular.ttf'
    if not font.is_file():
        raise FileNotFoundError('找不到默认字体 Xiaolai-Regular.ttf。')
    return Materials(font, None)


def notebook_paper(path=None):
    import cv2
    import numpy as np
    from PIL import ImageDraw, ImageOps
    from fit_notebook_lines import ORIGINAL_NOTEBOOK_RULES, trace_rules

    width, height = 1536, 2048
    if path is None:
        paper = Image.new('RGB', (width, height), '#fff9ed')
        draw = ImageDraw.Draw(paper)
        lines = range(143, 1890, 76)
        for y in lines:
            draw.line((86, y, width-81, y), fill='#b8adbb', width=2)
        return paper, [np.full(width, y, dtype=float) for y in lines]

    with Image.open(path) as original:
        small = ImageOps.exif_transpose(original).convert('RGB').resize((768, 1024), Image.Resampling.LANCZOS)
    if path.name == 'IMG20261127105835.jpg' and path.parent.name == 'user_20261127':
        anchors = ORIGINAL_NOTEBOOK_RULES
    else:
        gray = np.asarray(small.convert('L'), dtype=np.float32)
        contrast = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, np.ones((15, 3), np.uint8))-gray
        signal = contrast[:, 180:584].mean(axis=1)
        peaks = [y for y in range(76, 965) if signal[y] == max(signal[y-3:y+4]) and signal[y] > 3]
        anchors = []
        for peak in sorted(peaks, key=lambda y: signal[y], reverse=True):
            if all(abs(peak-y) >= 23 for y in anchors):
                anchors.append(peak)
        anchors.sort()
        if len(anchors) < 9:
            raise ValueError('没能辨认出足够的横格。请选择横线清楚的空白作业本照片，或使用默认横格。')
    rules = trace_rules(small, anchors)
    return small.resize((width, height), Image.Resampling.LANCZOS), [
        np.interp(np.arange(width)/2, np.arange(768), line)*2 for line in rules]


def read_source(path):
    try:
        return path.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError:
        return path.read_text(encoding='gb18030')


def render_document(text, destination, materials, settings, *, preview):
    import matplotlib
    matplotlib.use('Agg')
    from render_notebook_flow import FlowSettings, render_pages
    from result_store import publish_image

    params = FlowSettings.from_values(settings)
    geometry = notebook_paper(materials.paper)
    spacing = json.loads(materials.spacing_file.read_text(encoding='utf-8')) if materials.spacing_file else None
    with TemporaryDirectory(prefix='notebook-render-') as directory:
        staging = Path(directory)
        source = staging/'原稿.txt'
        source.write_text(text, encoding='utf-8')
        pages = render_pages(source, staging/'作业.png', materials.font, materials.records,
                             None, settings=params, geometry=geometry, spacing=spacing,
                             first_page_only=preview)
        return [publish_image(page.file, destination, f'{"首页预览" if preview else "手写作业"}_{index:02d}.png')
                for index, page in enumerate(pages, 1)]


def read_preferences():
    try:
        result = json.loads(PREFS.read_text(encoding='utf-8'))
        return result if isinstance(result, dict) else {}
    except (OSError, ValueError):
        return {}


class NotebookWindow:
    def __init__(self, root):
        self.root = root
        self.root.title(TITLE)
        self.root.geometry('1180x790')
        self.root.minsize(880, 610)
        self.defaults = default_materials()
        self.materials = self.defaults
        self.preferences = read_preferences()
        self.preview_folder = TemporaryDirectory(prefix='notebook-preview-')
        self.events = SimpleQueue()
        self.pages = []
        self.page_index = 0
        self.keep_preview = None
        self.comparison = None
        self.photos = []
        self.busy = False
        self.redraw_task = None
        self.controls = {}
        self.destination = Path.home()/'Documents'
        for key in ('font', 'paper'):
            saved = self.preferences.get(key)
            if saved and Path(saved).is_file():
                self.set_material(key, Path(saved), update=False)
        if self.preferences.get('paper') == 'built-in':
            self.set_material('paper', None, update=False)
        saved_dir = self.preferences.get('destination')
        if saved_dir and Path(saved_dir).is_dir():
            self.destination = Path(saved_dir)
        self.build()
        self.root.protocol('WM_DELETE_WINDOW', self.close)

    def build(self):
        style = ttk.Style(self.root)
        style.theme_use('clam')
        self.root.configure(background='#eff3ee')
        style.configure('.', font=('Microsoft YaHei UI', 10), background='#eff3ee', foreground='#23342b')
        style.configure('Title.TLabel', font=('Microsoft YaHei UI', 20, 'bold'))
        style.configure('Accent.TButton', background='#255746', foreground='white', padding=(12, 7))
        style.map('Accent.TButton', background=[('disabled', '#a8b7ad'), ('active', '#356d5a')])
        style.configure('TButton', padding=(8, 5))
        style.configure('TLabelframe', background='#eff3ee', padding=12)

        shell = ttk.Frame(self.root, padding=(18, 14))
        shell.pack(fill='both', expand=True)
        header = ttk.Frame(shell)
        header.pack(fill='x', pady=(0, 10))
        ttk.Label(header, text=TITLE, style='Title.TLabel').pack(side='left')
        ttk.Button(header, text='选择背景', command=lambda: self.choose_material('paper')).pack(side='right')
        ttk.Button(header, text='选择字体', command=lambda: self.choose_material('font')).pack(side='right', padx=6)
        ttk.Button(header, text='用默认横格', command=lambda: self.set_material('paper', None)).pack(side='right')
        self.material_label = ttk.Label(shell)
        self.material_label.pack(anchor='w', pady=(0, 8))
        self.show_materials()

        split = ttk.Panedwindow(shell, orient='horizontal')
        split.pack(fill='both', expand=True)
        left, right = ttk.Frame(split, padding=(0, 0, 12, 0)), ttk.Frame(split, padding=(10, 0, 0, 0))
        split.add(left, weight=1)
        split.add(right, weight=2)
        toolbar = ttk.Frame(left)
        toolbar.pack(fill='x')
        ttk.Button(toolbar, text='打开 TXT', command=self.open_text).pack(side='left')
        ttk.Button(toolbar, text='载入示例', command=lambda: self.set_text(SAMPLE)).pack(side='left', padx=6)
        self.text = ScrolledText(left, wrap='word', width=36, height=10, undo=True,
                                 font=('Microsoft YaHei UI', 11), padx=10, pady=9,
                                 background='#fffefa', foreground='#24352b', relief='flat')
        self.text.pack(fill='both', expand=True, pady=(9, 10))

        settings = ttk.Labelframe(left, text='排版参数')
        settings.pack(fill='x')
        settings.columnconfigure(1, weight=1)
        saved_controls = self.preferences.get('controls', {})
        if not isinstance(saved_controls, dict):
            saved_controls = {}
        for row, (key, label, low, high, initial, _, unit, step) in enumerate(CONTROLS):
            ttk.Label(settings, text=label).grid(row=row, column=0, sticky='w', padx=(0, 9), pady=3)
            value = tk.DoubleVar(value=initial)
            output = ttk.Label(settings, width=9, anchor='e')
            output.grid(row=row, column=2, sticky='e', padx=(8, 0))
            ttk.Scale(settings, from_=low, to=high, variable=value, length=124).grid(row=row, column=1, sticky='ew')
            saved = saved_controls.get(key, initial)
            if type(saved) in (int,float) and low <= saved <= high:
                value.set(saved)
            self.controls[key] = value
            value.trace_add('write', lambda *_args, v=value, suffix=unit, t=output, s=step:
                            t.configure(text=f'{round(v.get()/s)*s:g}{suffix}'))
            output.configure(text=f'{round(value.get()/step)*step:g}{unit}')
        ttk.Button(settings, text='恢复默认', command=self.reset).grid(row=len(CONTROLS), column=2, pady=(5, 0), sticky='e')
        buttons = ttk.Frame(left)
        buttons.pack(fill='x', pady=(10, 0))
        self.preview_button = ttk.Button(buttons, text='预览第一页', command=lambda: self.start(True))
        self.preview_button.pack(side='left')
        self.export_button = ttk.Button(buttons, text='导出全部 PNG', style='Accent.TButton', command=lambda: self.start(False))
        self.export_button.pack(side='left', padx=7)

        nav = ttk.Frame(right)
        nav.pack(fill='x', pady=(0, 8))
        self.title_preview = ttk.Label(nav, text='预览')
        self.title_preview.pack(side='left')
        self.next_page = ttk.Button(nav, text='下一页', command=lambda: self.turn(1), state='disabled')
        self.next_page.pack(side='right')
        self.previous_page = ttk.Button(nav, text='上一页', command=lambda: self.turn(-1), state='disabled')
        self.previous_page.pack(side='right', padx=5)
        self.preview_area = ttk.Frame(right)
        self.preview_area.pack(fill='both', expand=True)
        self.preview_area.bind('<Configure>', self.schedule_redraw)
        self.status = ttk.Label(shell, text='打开 TXT 或粘贴原稿，点预览查看效果。')
        self.status.pack(anchor='w', pady=(12, 0))
        self.draw_preview()

    def show_materials(self):
        font_name = '作业本细笔 日常全量' if 'Example-Everyday' in self.materials.font.name else self.materials.font.stem
        paper = self.materials.paper.name if self.materials.paper else '默认横格'
        self.material_label.configure(text=f'{font_name}   ·   {paper}')

    def set_material(self, kind, value, *, update=True):
        current = self.materials
        if kind == 'font':
            records = value.with_name('备选笔形.json')
            choices = self.defaults.records if value == self.defaults.font else records if records.is_file() else None
            self.materials = Materials(value, current.paper, choices,
                                       self.defaults.spacing_file if value == self.defaults.font else None)
        else:
            self.materials = Materials(current.font, value, current.records, current.spacing_file)
        if update:
            self.show_materials()

    def choose_material(self, kind):
        filters = [('字体文件', '*.ttf *.otf')] if kind == 'font' else [('纸面图片', '*.png *.jpg *.jpeg')]
        if path := filedialog.askopenfilename(parent=self.root, filetypes=filters):
            self.set_material(kind, Path(path))

    def open_text(self):
        if filename := filedialog.askopenfilename(parent=self.root, filetypes=[('文本文件', '*.txt'), ('所有文件', '*.*')]):
            try:
                self.set_text(read_source(Path(filename)))
            except (OSError, UnicodeError) as exc:
                messagebox.showerror(TITLE, str(exc), parent=self.root)

    def set_text(self, text):
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', text)

    def reset(self):
        for key, _, _, _, value, *_ in CONTROLS:
            self.controls[key].set(value)

    def current_values(self):
        return {key: round(self.controls[key].get()/step)*step/scale
                for key, _, _, _, _, scale, _, step in CONTROLS}

    def start(self, preview):
        if self.busy:
            return
        text = self.text.get('1.0', 'end-1c')
        if not text.strip():
            self.status.configure(text='请先打开 TXT 或输入原稿。')
            self.text.focus_set()
            return
        destination = Path(self.preview_folder.name)
        if not preview:
            path = filedialog.askdirectory(parent=self.root, initialdir=self.destination, title='选择 PNG 保存文件夹')
            if not path:
                return
            self.destination = destination = Path(path)
        settings = self.current_values()
        materials = self.materials
        self.busy = True
        self.preview_button.state(['disabled'])
        self.export_button.state(['disabled'])
        self.status.configure(text='正在生成首页预览…' if preview else '正在排版并导出全部页面…')

        def work():
            try:
                pages = render_document(text, destination, materials, settings, preview=preview)
                self.events.put((pages, None))
            except Exception as exc:
                self.events.put((None, str(exc)))

        Thread(target=work, daemon=True).start()
        self.root.after(100, self.finished, preview, (text, materials), settings)

    def finished(self, preview, identity, settings):
        try:
            pages, error = self.events.get_nowait()
        except Empty:
            self.root.after(100, self.finished, preview, identity, settings)
            return
        self.busy = False
        self.preview_button.state(['!disabled'])
        self.export_button.state(['!disabled'])
        if error:
            self.status.configure(text='生成失败。')
            messagebox.showerror(TITLE, error, parent=self.root)
            return
        self.comparison = None
        if preview:
            if self.keep_preview and self.keep_preview[:2] != (identity, settings) and self.keep_preview[0] == identity:
                self.comparison = self.keep_preview[2]
            self.keep_preview = identity, settings, pages[0]
            self.status.configure(text='预览已更新。调参后可再次预览对比。')
        else:
            self.status.configure(text=f'已导出 {len(pages)} 页 · {self.destination}')
        self.pages, self.page_index = pages, 0
        self.draw_preview()
        self.save_preferences()

    def turn(self, step):
        self.page_index = max(0, min(self.page_index+step, len(self.pages)-1))
        self.draw_preview()

    def schedule_redraw(self, _event):
        if self.redraw_task is not None:
            self.root.after_cancel(self.redraw_task)
        self.redraw_task = self.root.after(120, self.draw_preview)

    def draw_preview(self):
        self.redraw_task = None
        for widget in self.preview_area.winfo_children():
            widget.destroy()
        self.photos = []
        count = len(self.pages)
        self.previous_page.configure(state='normal' if self.page_index else 'disabled')
        self.next_page.configure(state='normal' if self.page_index+1 < count else 'disabled')
        self.title_preview.configure(text=f'第 {self.page_index+1} / {count} 页' if count > 1 else '预览')
        if not count:
            ttk.Label(self.preview_area, text='排版结果会显示在这里。').place(relx=.5, rely=.48, anchor='center')
            return
        items = ([('上次预览', self.comparison)] if self.comparison else []) + [
            ('本次预览' if self.comparison else '', self.pages[self.page_index])]
        width = max(120, self.preview_area.winfo_width()//len(items)-14)
        height = max(120, self.preview_area.winfo_height()-31)
        for label, path in items:
            cell = ttk.Frame(self.preview_area)
            cell.pack(side='left', fill='both', expand=True)
            if label:
                ttk.Label(cell, text=label, anchor='center').pack(fill='x')
            with Image.open(path) as page:
                page.thumbnail((width, height), Image.Resampling.LANCZOS)
                picture = ImageTk.PhotoImage(page)
            self.photos.append(picture)
            ttk.Label(cell, image=picture, anchor='center').pack(fill='both', expand=True)

    def save_preferences(self):
        try:
            PREFS.parent.mkdir(parents=True, exist_ok=True)
            data = {'font': str(self.materials.font) if self.materials.font != self.defaults.font else '',
                    'paper': str(self.materials.paper) if self.materials.paper else 'built-in',
                    'destination': str(self.destination),
                    'controls': {key: value.get() for key, value in self.controls.items()}}
            temporary = PREFS.with_suffix('.tmp')
            temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
            temporary.replace(PREFS)
        except OSError:
            pass

    def close(self):
        if self.busy:
            self.status.configure(text='请等这一轮排版完成后，再关闭窗口。')
            return
        self.save_preferences()
        self.preview_folder.cleanup()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument('--render', type=Path, help='直接排版一个 TXT 文件')
    parser.add_argument('--output', type=Path, help='PNG 导出文件夹')
    parser.add_argument('--portable', action='store_true', help='使用打包的字体和默认横格')
    args = parser.parse_args()
    if args.render:
        if not args.output:
            parser.error('--render 需要指定 --output')
        args.output.mkdir(parents=True, exist_ok=True)
        try:
            render_document(read_source(args.render), args.output, default_materials(portable=args.portable), {}, preview=False)
        except Exception as exc:
            (args.output/'排版错误.txt').write_text(str(exc), encoding='utf-8')
            return 1
        return 0
    root = tk.Tk()
    NotebookWindow(root)
    root.mainloop()
    return 0


if __name__ == '__main__':
    sys.exit(main())
