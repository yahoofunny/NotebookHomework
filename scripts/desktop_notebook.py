"""Native Windows interface for the notebook text renderer."""

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
from secrets import randbits
import sys
from queue import Empty, SimpleQueue
from tempfile import TemporaryDirectory
from threading import Thread
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
from tkinter.scrolledtext import ScrolledText

from PIL import Image, ImageDraw, ImageTk
from markdown_source import FORMATS, to_notebook_source
from notebook_panels import PaneSplit, ScrollablePanel, SASH_WIDTH
from notebook_preview import LargePreview, ZOOMS, page_photo
from result_store import INVALID_CHARACTERS, folder_name, png_export_stem, publish_image, publish_named_pages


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
    ('spacing_variation', '字距变化', 0, 100, 65, 100, '%', 1),
    ('font_variation', '字库混用', 0, 100, 100, 100, '%', 1),
    ('drift_probability', '起伏概率', 0, 100, 20, 100, '%', 1),
    ('drift_pixels', '起伏幅度', 0, 6, 3, 1, ' 像素', .5),
    ('horizontal_pixels', '左右幅度', 0, 4, 1.5, 1, ' 像素', .5),
    ('ink_width', '墨水粗细', -1, 3, 0, 1, '像素', .25),
    ('photo_blur', '照片模糊', 0, 4, 0, 1, '像素', .1),
)
BACKGROUND = '#eeefea'
PANEL = '#fcfcf8'
SIDEBAR = '#f1f1eb'
STAGE = '#e6e8e0'
INK = '#252d26'
MUTED = '#566257'
RULE = '#d4d9ce'
ACCENT = '#2e6047'
CHOSEN = '#dceade'
PICK_OUTPUT = '每次选择文件夹'
UNTITLED = '未命名原稿'
SOURCE_FILTERS = [('作业原稿（TXT / Markdown / MDX）', tuple('*'+suffix for suffix in FORMATS)),
                  ('所有文件', '*.*')]
LAYOUT_DEFAULTS = {'projects': 214, 'editor': 196, 'inspector': 258}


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
        text = path.read_text(encoding='utf-8-sig')
    except UnicodeDecodeError:
        text = path.read_text(encoding='gb18030')
    return to_notebook_source(text) if path.suffix.lower() in FORMATS[1:] else text


def suggested_export_name(text, source_name=UNTITLED):
    if source_name != UNTITLED:
        return folder_name('', filename=source_name)
    first = next((line.strip() for line in text.splitlines() if line.strip()), '')
    if first.startswith('# '):
        title = first[2:].strip()
        if title:
            return folder_name('', filename=INVALID_CHARACTERS.sub(' ', title)+'.txt')
    return '手写作业'


def render_document(text, destination, materials, settings, *, preview, export_name='手写作业', seed=0):
    import matplotlib
    matplotlib.use('Agg')
    from render_notebook_flow import FlowSettings, render_pages

    params = FlowSettings.from_values(settings)
    geometry = notebook_paper(materials.paper)
    spacing = json.loads(materials.spacing_file.read_text(encoding='utf-8')) if materials.spacing_file else None
    with TemporaryDirectory(prefix='notebook-render-') as directory:
        staging = Path(directory)
        source = staging/'原稿.txt'
        source.write_text(text, encoding='utf-8')
        pages = render_pages(source, staging/'作业.png', materials.font, materials.records,
                             None, settings=params, geometry=geometry, spacing=spacing,
                             first_page_only=preview, seed=seed)
        if preview:
            return [publish_image(pages[0].file, destination, '首页预览.png')]
        return publish_named_pages((page.file for page in pages), destination, export_name)


def read_preferences():
    try:
        result = json.loads(PREFS.read_text(encoding='utf-8'))
        return result if isinstance(result, dict) else {}
    except (OSError, ValueError):
        return {}


def stored_path(value):
    return Path(value) if isinstance(value, str) and value else None


class NotebookWindow:
    def __init__(self, root):
        self.root = root
        self.root.title(TITLE)
        width = min(1360, max(980, root.winfo_screenwidth() - 90))
        height = min(880, max(640, root.winfo_screenheight() - 125))
        self.root.geometry(f'{width}x{height}')
        self.root.minsize(980, 640)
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
        self.preview_items = {}
        self.large_preview = None
        self.view_mode = 'single'
        self.completed_view = None
        self.writing_seed = randbits(64)
        self.busy = False
        self.redraw_task = None
        self.controls = {}
        self.commit_controls = []
        self.destination = Path.home()/'Documents'
        self.exported_directory = None
        candidates = self.preferences.get('projects', [])
        self.projects = list(dict.fromkeys(path for item in candidates
                                           if (path := stored_path(item)))) if isinstance(candidates, list) else []
        self.project = stored_path(self.preferences.get('active_project'))
        if self.project not in self.projects:
            self.project = self.projects[0] if self.projects else None
        self.output_project = stored_path(self.preferences.get('output_project'))
        if self.output_project not in self.projects:
            self.output_project = None
        self.source_files = []
        self.source_name = tk.StringVar(value=UNTITLED)
        self.export_suggestion = '手写作业'
        self.export_name = tk.StringVar(value=self.export_suggestion)
        self.document_size = tk.StringVar(value='0 字')
        layout = self.preferences.get('layout')
        if not isinstance(layout, dict):
            layout = {}
        self.layout = {key: size if type(size := layout.get(key)) is int and size > 0 else default
                       for key, default in LAYOUT_DEFAULTS.items()}
        for key in ('font', 'paper'):
            saved = stored_path(self.preferences.get(key))
            if saved and saved.is_file():
                self.set_material(key, saved, update=False)
        if self.preferences.get('paper') == 'built-in':
            self.set_material('paper', None, update=False)
        saved_dir = stored_path(self.preferences.get('destination'))
        if saved_dir and saved_dir.is_dir():
            self.destination = saved_dir
        self.build()
        self.root.protocol('WM_DELETE_WINDOW', self.close)

    def build(self):
        style = ttk.Style(self.root)
        style.theme_use('clam')
        self.root.configure(background=BACKGROUND)
        style.configure('.', font=('Microsoft YaHei UI', 10), background=PANEL, foreground=INK)
        style.configure('Title.TLabel', font=('Microsoft YaHei UI', 18, 'bold'))
        style.configure('Heading.TLabel', font=('Microsoft YaHei UI', 11, 'bold'))
        style.configure('File.TLabel', foreground=MUTED)
        style.configure('Muted.TLabel', foreground=MUTED, font=('Microsoft YaHei UI', 9))
        style.configure('Side.TFrame', background=SIDEBAR)
        style.configure('Side.TLabel', background=SIDEBAR, foreground=MUTED)
        style.configure('TSeparator', background=RULE)
        style.configure('Sash', sashthickness=SASH_WIDTH, sashpad=0, background=RULE, borderwidth=0)
        style.configure('TButton', padding=(9, 5), width=0, borderwidth=1, background=PANEL,
                        bordercolor=RULE, lightcolor=PANEL, darkcolor=PANEL)
        style.map('TButton', background=[('active', SIDEBAR)], foreground=[('disabled', '#7b857c')])
        style.configure('Accent.TButton', background=ACCENT, foreground='white', padding=(13, 6),
                        bordercolor=ACCENT, lightcolor=ACCENT, darkcolor=ACCENT)
        style.map('Accent.TButton', background=[('disabled', '#d0dbd1'), ('active', '#3b7357')],
                  foreground=[('disabled', '#4a594d'), ('!disabled', 'white')])
        style.configure('TSpinbox', arrowsize=9, padding=3, background=PANEL, fieldbackground='#ffffff',
                        bordercolor=RULE, lightcolor=PANEL, darkcolor=PANEL)
        style.configure('Horizontal.TProgressbar', background=ACCENT, troughcolor=STAGE)
        self.slider_style(style)

        header = ttk.Frame(self.root, padding=(15, 10))
        header.pack(fill='x')
        ttk.Label(header, text=TITLE, style='Title.TLabel').pack(side='left')
        self.export_button = ttk.Button(header, text='导出 PNG', style='Accent.TButton', command=lambda: self.start(False))
        self.export_button.pack(side='right')
        self.preview_button = ttk.Button(header, text='预览第一页', command=lambda: self.start(True))
        self.preview_button.pack(side='right', padx=(7, 8))
        self.reroll_button = ttk.Button(header, text='换个笔迹', command=self.reroll_writing)
        self.reroll_button.pack(side='right', padx=(7, 0))
        self.inspector_button = ttk.Button(header, text='收起设置', command=self.toggle_inspector)
        self.inspector_button.pack(side='right')
        ttk.Separator(self.root).pack(fill='x')

        self.workspace = workspace = PaneSplit(self.root, 'horizontal', (148, 450, 234))
        workspace.pack(fill='both', expand=True)
        self.project_pane = project_pane = ttk.Frame(workspace, padding=(12, 13), style='Side.TFrame')
        workspace.add(project_pane, weight=0)
        self.build_projects(project_pane)

        self.central = central = PaneSplit(workspace, 'vertical', (106, 150))
        workspace.add(central, weight=1)
        self.editor = editor = ttk.Frame(central, padding=(14, 9))
        viewer = ttk.Frame(central, padding=(12, 8))
        central.add(editor, weight=0)
        central.add(viewer, weight=1)
        self.build_editor(editor)
        self.build_viewer(viewer)

        self.inspector = ttk.Frame(workspace, padding=(14, 10))
        workspace.add(self.inspector, weight=0)
        self.inspector_scroll = ScrollablePanel(self.inspector, background=PANEL)
        self.inspector_scroll.pack(fill='both', expand=True)
        self.build_inspector(self.inspector_scroll.content)
        self.inspector_scroll.bind_mousewheel()

        dock = ttk.Frame(self.root, padding=(13, 9))
        ttk.Separator(self.root).pack(fill='x')
        dock.pack(fill='x')
        self.status = ttk.Label(dock, text='就绪', width=25, style='Muted.TLabel')
        self.status.pack(side='left', fill='x', expand=True)
        self.progress = ttk.Progressbar(dock, mode='indeterminate', length=74)
        self.open_output_button = ttk.Button(dock, text='打开结果目录', command=self.open_output, state='disabled')
        self.open_output_button.pack(side='right')
        self.output_choice = ttk.Combobox(dock, state='readonly', width=22)
        self.output_choice.pack(side='right', padx=(6, 8))
        self.output_choice.bind('<<ComboboxSelected>>', self.select_output_project)
        ttk.Label(dock, text='保存到', style='Muted.TLabel').pack(side='right')
        self.export_name_entry = ttk.Entry(dock, textvariable=self.export_name, width=19)
        self.export_name_entry.pack(side='right', padx=(6, 12))
        ttk.Label(dock, text='导出名称', style='Muted.TLabel').pack(side='right')
        self.refresh_projects()
        self.root.bind('<Control-o>', lambda _event: self.keyboard(self.open_text))
        self.root.bind('<Control-Return>', lambda _event: self.keyboard(lambda: self.start(True)))
        self.root.bind('<Control-Shift-S>', lambda _event: self.keyboard(lambda: self.start(False)))
        self.workspace.restore_once(self.layout['projects'], self.layout['inspector'])
        self.central.restore_once(self.layout['editor'])
        self.draw_preview()

    def keyboard(self, action):
        action()
        return 'break'

    def slider_style(self, style):
        track = Image.new('RGBA', (18, 14))
        ImageDraw.Draw(track).rounded_rectangle((0, 5, 17, 8), radius=2, fill=RULE)
        knob = Image.new('RGBA', (14, 14))
        ImageDraw.Draw(knob).ellipse((2, 2, 11, 11), fill=ACCENT)
        images = ImageTk.PhotoImage(track), ImageTk.PhotoImage(knob)
        self.slider_images = images
        style.element_create('Notebook.Scale.trough', 'image', images[0], border=(6, 0, 6, 0), sticky='ew')
        style.element_create('Notebook.Scale.slider', 'image', images[1])
        style.layout('Horizontal.Notebook.TScale', [('Notebook.Scale.trough', {
            'sticky': 'ew', 'children': [('Notebook.Scale.slider', {'side': 'left', 'sticky': ''})]
        })])

    def build_projects(self, parent):
        ttk.Label(parent, text='项目', font=('Microsoft YaHei UI', 11, 'bold'), style='Side.TLabel').pack(anchor='w')
        ttk.Button(parent, text='+  导入文件夹', command=self.import_project).pack(fill='x', pady=(8, 9))
        self.project_list = self.sidebar_list(parent, 1)
        self.project_list.pack(fill='x')
        self.project_list.bind('<<ListboxSelect>>', self.select_project)
        self.project_path_label = ttk.Label(parent, text='尚未导入项目', style='Side.TLabel', wraplength=181)
        self.project_path_label.pack(fill='x', pady=(7, 8))
        parent.bind('<Configure>', lambda event: self.project_path_label.configure(wraplength=max(80, event.width-24)))
        self.forget_button = ttk.Button(parent, text='移出列表', command=self.forget_project, state='disabled')
        self.forget_button.pack(anchor='w')
        ttk.Separator(parent).pack(fill='x', pady=12)
        ttk.Label(parent, text='项目原稿', style='Side.TLabel').pack(anchor='w', pady=(0, 5))
        files = ttk.Frame(parent, style='Side.TFrame')
        files.pack(fill='both', expand=True)
        self.file_list = self.sidebar_list(files, 8)
        self.file_list.pack(side='left', fill='both', expand=True)
        scroll = ttk.Scrollbar(files, orient='vertical', command=self.file_list.yview)
        scroll.pack(side='right', fill='y')
        self.file_list.configure(yscrollcommand=scroll.set)
        self.file_list.bind('<Double-Button-1>', self.open_project_text)
        self.file_list.bind('<Return>', self.open_project_text)

    @staticmethod
    def sidebar_list(parent, height):
        return tk.Listbox(parent, width=21, height=height, exportselection=False, relief='flat',
                          highlightthickness=0, background=SIDEBAR, foreground=INK,
                          activestyle='none', selectbackground=CHOSEN, selectforeground=INK,
                          font=('Microsoft YaHei UI', 10))

    def build_editor(self, editor):
        toolbar = ttk.Frame(editor)
        toolbar.pack(fill='x', pady=(0, 7))
        ttk.Label(toolbar, text='原稿', style='Heading.TLabel').pack(side='left')
        ttk.Label(toolbar, textvariable=self.source_name, style='File.TLabel', width=18).pack(side='left', padx=9)
        ttk.Button(toolbar, text='打开原稿', command=self.open_text).pack(side='right')
        ttk.Button(toolbar, text='示例', command=lambda: self.set_text(SAMPLE, '抽样示例')).pack(side='right', padx=5)
        self.text = ScrolledText(editor, wrap='word', width=30, height=5, undo=True,
                                 font=('Microsoft YaHei UI', 11), padx=9, pady=8,
                                 background='#ffffff', foreground=INK, insertbackground=INK,
                                 selectbackground=CHOSEN, relief='flat', highlightthickness=1,
                                 highlightbackground=RULE, highlightcolor=ACCENT)
        self.text.pack(fill='both', expand=True)
        self.text.bind('<<Modified>>', self.text_changed)
        hint = ttk.Frame(editor)
        hint.pack(fill='x', pady=(5, 0))
        ttk.Label(hint, text='用 $…$ 插入公式', style='Muted.TLabel').pack(side='left')
        ttk.Label(hint, textvariable=self.document_size, style='Muted.TLabel').pack(side='right')

    def build_inspector(self, parent):
        ttk.Label(parent, text='排版设置', style='Heading.TLabel').pack(anchor='w')
        ttk.Separator(parent).pack(fill='x', pady=6)
        saved_controls = self.preferences.get('controls', {})
        if not isinstance(saved_controls, dict):
            saved_controls = {}
        for name, controls in (('版式', CONTROLS[:3]), ('笔迹与照片', CONTROLS[3:])):
            settings = ttk.Frame(parent)
            settings.pack(fill='x', pady=(0, 5))
            ttk.Label(settings, text=name, style='Muted.TLabel').pack(anchor='w', pady=(0, 2))
            for control in controls:
                self.build_slider(settings, control, saved_controls)
        ttk.Button(parent, text='恢复默认', command=self.reset).pack(anchor='w', pady=(0, 7))
        ttk.Separator(parent).pack(fill='x', pady=(3, 8))
        ttk.Label(parent, text='素材', style='Heading.TLabel').pack(anchor='w')
        self.current_font_label = ttk.Label(parent, style='Muted.TLabel', width=23)
        self.current_font_label.pack(anchor='w', pady=(4, 3))
        ttk.Button(parent, text='选择字体', command=lambda: self.choose_material('font')).pack(anchor='w')
        self.current_paper_label = ttk.Label(parent, style='Muted.TLabel', width=23)
        self.current_paper_label.pack(anchor='w', pady=(6, 3))
        paper = ttk.Frame(parent)
        paper.pack(fill='x')
        ttk.Button(paper, text='选择背景', command=lambda: self.choose_material('paper')).pack(side='left')
        ttk.Button(paper, text='默认横格', command=lambda: self.set_material('paper', None)).pack(side='left', padx=4)
        self.show_materials()

    def build_slider(self, settings, control, saved_controls):
        key, label, low, high, initial, _, unit, step = control
        row = ttk.Frame(settings)
        row.pack(fill='x', pady=1)
        ttk.Label(row, text=label, width=9).pack(side='left')
        value = tk.DoubleVar(value=initial)
        field = tk.StringVar()
        spin = ttk.Spinbox(row, from_=low, to=high, increment=step, textvariable=field, width=5)
        ttk.Label(row, text=unit.strip(), style='Muted.TLabel', width=3, anchor='e').pack(side='right')
        spin.pack(side='right', padx=(4, 0))
        ttk.Scale(row, from_=low, to=high, length=71, variable=value,
                  style='Horizontal.Notebook.TScale').pack(side='left', expand=True, fill='x')
        saved = saved_controls.get(key, initial)
        if type(saved) in (int, float) and low <= saved <= high:
            value.set(saved)
        self.controls[key] = value

        def update_field(*_args):
            field.set(f'{round(value.get()/step)*step:g}')
            self.preview_status()

        def commit(_event=None):
            try:
                count = float(field.get())
                if low <= count <= high:
                    value.set(round(count/step)*step)
            except ValueError:
                pass
            update_field()

        spin.configure(command=commit)
        spin.bind('<Return>', commit)
        spin.bind('<FocusOut>', commit)
        value.trace_add('write', update_field)
        self.commit_controls.append(commit)
        update_field()

    def build_viewer(self, viewer):
        nav = ttk.Frame(viewer)
        nav.pack(fill='x', pady=(0, 7))
        self.title_preview = ttk.Label(nav, text='预览', style='Heading.TLabel')
        self.title_preview.pack(side='left')
        self.preview_indicator = ttk.Label(nav, text='', style='Muted.TLabel')
        self.preview_indicator.pack(side='left', padx=8)
        self.next_page = ttk.Button(nav, text='下一页', command=lambda: self.turn(1), state='disabled')
        self.next_page.pack(side='right')
        self.previous_page = ttk.Button(nav, text='上一页', command=lambda: self.turn(-1), state='disabled')
        self.previous_page.pack(side='right', padx=4)
        self.zoom = ttk.Combobox(nav, state='readonly', values=ZOOMS, width=8)
        self.zoom.current(0)
        self.zoom.pack(side='right', padx=4)
        self.zoom.bind('<<ComboboxSelected>>', self.refresh_view)
        self.compare_button = ttk.Button(nav, text='调参对比', command=self.toggle_preview, state='disabled')
        self.compare_button.pack(side='right', padx=4)

        stage = ttk.Frame(viewer)
        stage.pack(fill='both', expand=True)
        stage.columnconfigure(0, weight=1)
        stage.rowconfigure(0, weight=1)
        self.preview_area = tk.Canvas(stage, background=STAGE, highlightthickness=0, width=420, height=200,
                                      takefocus=True)
        self.preview_area.grid(row=0, column=0, sticky='nsew')
        self.scroll_y = ttk.Scrollbar(stage, orient='vertical', command=self.preview_area.yview)
        self.scroll_x = ttk.Scrollbar(stage, orient='horizontal', command=self.preview_area.xview)
        self.preview_area.configure(yscrollcommand=self.scroll_y.set, xscrollcommand=self.scroll_x.set)
        self.preview_area.bind('<Configure>', self.schedule_redraw)
        self.preview_area.bind('<MouseWheel>', lambda e: self.preview_area.yview_scroll(-int(e.delta/120)*3, 'units'))
        self.preview_area.bind('<Shift-MouseWheel>', lambda e: self.preview_area.xview_scroll(-int(e.delta/120)*3, 'units'))
        self.preview_area.bind('<Double-Button-1>', self.open_large_preview)
        self.preview_area.bind('<Return>', lambda _event: self.open_large_preview())

    def open_large_preview(self, event=None):
        if not self.pages:
            return
        paths, index = self.pages, self.page_index
        if event is not None:
            canvas = self.preview_area
            x, y = canvas.canvasx(event.x), canvas.canvasy(event.y)
            for item in canvas.find_overlapping(x, y, x+1, y+1):
                if self.preview_items.get(item) == self.comparison and self.comparison is not None:
                    paths, index = [self.comparison], 0
                    break
        if self.large_preview is None or not self.large_preview.window.winfo_exists():
            self.large_preview = LargePreview(self.root, STAGE)
        self.large_preview.show(paths, index)
        return 'break'

    def toggle_inspector(self):
        if str(self.inspector) in self.workspace.panes():
            self.layout['inspector'] = self.inspector.winfo_width()
            self.workspace.forget(self.inspector)
            self.inspector_button.configure(text='排版设置')
        else:
            projects = self.project_pane.winfo_width()
            self.workspace.add(self.inspector, weight=0)
            self.root.after_idle(lambda: self.workspace.set_sizes(projects, self.layout['inspector'])
                                 if str(self.inspector) in self.workspace.panes() else None)
            self.inspector_button.configure(text='收起设置')

    def toggle_preview(self):
        self.view_mode = 'single' if self.view_mode == 'compare' else 'compare'
        self.refresh_view()

    def refresh_view(self, _event=None):
        self.preview_area.xview_moveto(0)
        self.preview_area.yview_moveto(0)
        self.draw_preview()

    def preview_status(self):
        if not hasattr(self, 'preview_indicator') or self.completed_view is None:
            return
        text = self.text.get('1.0', 'end-1c')
        current = (text, self.materials), (self.current_values(), self.writing_seed)
        self.preview_indicator.configure(text='' if current == self.completed_view else '待更新')

    def text_changed(self, _event=None):
        if self.text.edit_modified():
            self.text.edit_modified(False)
            content = self.text.get('1.0', 'end-1c')
            self.document_size.set(f'{sum(not char.isspace() for char in content):,} 字')
            suggestion = suggested_export_name(content, self.source_name.get())
            if self.export_name.get().strip() in ('', self.export_suggestion):
                self.export_name.set(suggestion)
            self.export_suggestion = suggestion
            self.preview_status()

    def import_project(self):
        selected = filedialog.askdirectory(parent=self.root, title='选择要导入的项目文件夹', mustexist=True,
                                             initialdir=self.project or self.destination)
        if not selected:
            return
        project = Path(selected).resolve()
        first = not self.projects
        if project not in self.projects:
            self.projects.append(project)
        self.project = project
        if first:
            self.output_project = project
        self.refresh_projects()
        self.save_preferences()

    def refresh_projects(self):
        labels = []
        names = [path.name or str(path) for path in self.projects]
        self.project_list.delete(0, 'end')
        for project, name in zip(self.projects, names, strict=True):
            label = name if names.count(name) == 1 else f'{name} · {project.parent}'
            labels.append(label)
            self.project_list.insert('end', label)
        if self.project in self.projects:
            index = self.projects.index(self.project)
            self.project_list.selection_set(index)
            self.project_list.see(index)
        self.project_list.configure(height=max(1, min(len(self.projects), 6)))
        self.output_choice.configure(values=(PICK_OUTPUT, *labels))
        self.output_choice.current(self.projects.index(self.output_project)+1 if self.output_project in self.projects else 0)
        self.refresh_project_files()

    def refresh_project_files(self):
        self.source_files = []
        self.file_list.delete(0, 'end')
        self.forget_button.configure(state='normal' if self.project else 'disabled')
        if not self.project:
            self.project_path_label.configure(text='尚未导入项目')
            return
        self.project_path_label.configure(text=str(self.project))
        try:
            self.source_files = sorted((file for file in self.project.iterdir()
                                        if file.suffix.lower() in FORMATS and file.is_file() and not file.is_symlink()),
                                       key=lambda file: file.name.casefold())
        except OSError:
            self.file_list.insert('end', '无法打开此文件夹')
            return
        if not self.source_files:
            self.file_list.insert('end', '此文件夹暂无 TXT、Markdown 或 MDX')
        for file in self.source_files:
            self.file_list.insert('end', file.name)

    def select_project(self, _event=None):
        selected = self.project_list.curselection()
        if selected:
            self.project = self.projects[selected[0]]
            self.refresh_project_files()
            self.save_preferences()

    def select_output_project(self, _event=None):
        selected = self.output_choice.current()
        self.output_project = self.projects[selected-1] if selected > 0 else None
        self.save_preferences()

    def forget_project(self):
        if self.project not in self.projects:
            return
        self.projects.remove(self.project)
        if self.output_project == self.project:
            self.output_project = None
        self.project = self.projects[0] if self.projects else None
        self.refresh_projects()
        self.save_preferences()

    def open_project_text(self, _event=None):
        selected = self.file_list.curselection()
        if selected and selected[0] < len(self.source_files):
            self.load_text(self.source_files[selected[0]])

    def open_output(self):
        if self.exported_directory and self.exported_directory.is_dir():
            os.startfile(self.exported_directory)

    def show_materials(self):
        font_name = '作业本细笔 日常全量' if 'Example-Everyday' in self.materials.font.name else self.materials.font.stem
        paper = self.materials.paper.name if self.materials.paper else '默认横格'
        self.current_font_label.configure(text=font_name)
        self.current_paper_label.configure(text=paper)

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
            self.preview_status()

    def choose_material(self, kind):
        filters = [('字体文件', '*.ttf *.otf')] if kind == 'font' else [('纸面图片', '*.png *.jpg *.jpeg')]
        if path := filedialog.askopenfilename(parent=self.root, filetypes=filters):
            self.set_material(kind, Path(path))

    def open_text(self):
        if filename := filedialog.askopenfilename(parent=self.root, title='打开作业原稿',
                                                  initialdir=self.project or self.destination, filetypes=SOURCE_FILTERS):
            self.load_text(Path(filename))

    def load_text(self, file):
        try:
            self.set_text(read_source(file), file.name)
        except (OSError, UnicodeError) as exc:
            messagebox.showerror(TITLE, str(exc), parent=self.root)

    def set_text(self, text, name=UNTITLED):
        self.writing_seed = randbits(64)
        self.text.delete('1.0', 'end')
        self.text.insert('1.0', text)
        self.text.edit_reset()
        self.source_name.set(name)
        self.export_suggestion = suggested_export_name(text, name)
        self.export_name.set(self.export_suggestion)
        self.text_changed()

    def reset(self):
        for key, _, _, _, value, *_ in CONTROLS:
            self.controls[key].set(value)

    def current_values(self):
        return {key: round(self.controls[key].get()/step)*step/scale
                for key, _, _, _, _, scale, _, step in CONTROLS}

    def reroll_writing(self):
        if not self.busy:
            self.writing_seed = randbits(64)
            self.preview_status()
            self.start(True)

    def start(self, preview):
        if self.busy:
            return
        text = self.text.get('1.0', 'end-1c')
        if not text.strip():
            self.status.configure(text='请先打开原稿或输入正文。')
            self.text.focus_set()
            return
        destination = Path(self.preview_folder.name)
        export_name = self.export_suggestion
        if not preview:
            try:
                export_name = png_export_stem(self.export_name.get().strip() or self.export_suggestion)
            except ValueError as exc:
                messagebox.showerror(TITLE, str(exc), parent=self.root)
                self.export_name_entry.focus_set()
                return
            if self.output_project is not None:
                destination = self.output_project
            else:
                path = filedialog.askdirectory(parent=self.root, initialdir=self.destination, title='选择 PNG 保存文件夹')
                if not path:
                    return
                destination = Path(path)
            if not destination.is_dir():
                self.status.configure(text='保存项目的文件夹不可用，请重新选择。')
                return
            self.destination = destination
        for commit in self.commit_controls:
            commit()
        settings = self.current_values()
        materials = self.materials
        seed = self.writing_seed
        self.busy = True
        self.preview_button.state(['disabled'])
        self.export_button.state(['disabled'])
        self.reroll_button.state(['disabled'])
        self.status.configure(text='正在生成首页预览…' if preview else '正在排版并导出全部页面…')
        self.progress.pack(side='left', padx=6)
        self.progress.start(12)

        def work():
            try:
                pages = render_document(text, destination, materials, settings, preview=preview,
                                        export_name=export_name, seed=seed)
                self.events.put((pages, None))
            except Exception as exc:
                self.events.put((None, str(exc)))

        Thread(target=work, daemon=True).start()
        self.root.after(100, self.finished, preview, (text, materials), (settings, seed))

    def finished(self, preview, identity, style):
        try:
            pages, error = self.events.get_nowait()
        except Empty:
            self.root.after(100, self.finished, preview, identity, style)
            return
        self.busy = False
        self.progress.stop()
        self.progress.pack_forget()
        self.preview_button.state(['!disabled'])
        self.export_button.state(['!disabled'])
        self.reroll_button.state(['!disabled'])
        if error:
            self.status.configure(text='生成失败。')
            messagebox.showerror(TITLE, error, parent=self.root)
            return
        self.comparison = None
        if preview:
            if self.keep_preview and self.keep_preview[0] == identity and self.keep_preview[1] != style:
                self.comparison = self.keep_preview[2]
            self.keep_preview = identity, style, pages[0]
            self.status.configure(text='首页预览已更新')
        else:
            self.exported_directory = pages[0].parent
            self.open_output_button.configure(state='normal')
            batch = pages[0].name if len(pages) == 1 else pages[0].stem.rsplit('_', 1)[0]
            self.status.configure(text=f'已导出 {len(pages)} 页 · {batch}')
        self.pages, self.page_index = pages, 0
        self.view_mode = 'compare' if self.comparison else 'single'
        self.completed_view = identity, style
        self.preview_status()
        self.refresh_view()
        self.save_preferences()

    def turn(self, step):
        self.page_index = max(0, min(self.page_index+step, len(self.pages)-1))
        self.refresh_view()

    def schedule_redraw(self, _event):
        if self.redraw_task is not None:
            self.root.after_cancel(self.redraw_task)
        self.redraw_task = self.root.after(120, self.draw_preview)

    def draw_preview(self):
        self.cancel_preview_redraw()
        canvas = self.preview_area
        canvas.delete('all')
        self.photos = []
        self.preview_items.clear()
        count = len(self.pages)
        self.previous_page.configure(state='normal' if self.page_index else 'disabled')
        self.next_page.configure(state='normal' if self.page_index+1 < count else 'disabled')
        self.title_preview.configure(text=f'预览 · {self.page_index+1}/{count}' if count else '预览')
        self.compare_button.configure(text='单页显示' if self.view_mode == 'compare' else '调参对比',
                                      state='normal' if self.comparison else 'disabled')
        zoom_fit = self.zoom.current() == 0
        if zoom_fit or not count:
            self.scroll_y.grid_remove()
            self.scroll_x.grid_remove()
        else:
            self.scroll_y.grid(row=0, column=1, sticky='ns')
            self.scroll_x.grid(row=1, column=0, sticky='ew')
        width, height = max(1, canvas.winfo_width()), max(1, canvas.winfo_height())
        if not count:
            mid_x, mid_y = width/2, height/2
            canvas.create_rectangle(mid_x-19, mid_y-46, mid_x+19, mid_y-1, outline='#9ca99c', width=1)
            for i in range(3):
                y = mid_y-32+i*8
                canvas.create_line(mid_x-11, y, mid_x+11, y, fill='#9ca99c')
            canvas.create_text(mid_x, mid_y+22, text='点「预览第一页」查看排版效果', fill=MUTED,
                               font=('Microsoft YaHei UI', 10))
            canvas.configure(scrollregion=(0, 0, width, height))
            return
        comparing = self.view_mode == 'compare' and self.comparison is not None
        items = ([('上次预览', self.comparison)] if comparing else []) + [
            ('本次预览' if comparing else '', self.pages[self.page_index])]
        max_width = max(60, (width-36)//len(items)-10)
        max_height = max(60, height-(61 if comparing else 40))
        scale = self.zoom.get()
        for _, path in items:
            try:
                with Image.open(path) as page:
                    self.photos.append(page_photo(page, scale, (max_width, max_height), canvas))
            except OSError:
                canvas.create_text(width/2, height/2, text='预览图片已移走，请重新预览。', fill=MUTED)
                return
        gap = 20
        images_width = sum(photo.width() for photo in self.photos)+gap*(len(self.photos)-1)
        images_height = max(photo.height() for photo in self.photos)
        scroll_width = max(width, images_width+36)
        scroll_height = max(height, images_height+(61 if comparing else 40))
        x = (scroll_width-images_width)/2
        y = (scroll_height-images_height)/2+(12 if comparing else 0)
        for (label, path), picture in zip(items, self.photos, strict=True):
            if label:
                canvas.create_text(x+picture.width()/2, y-10, anchor='s', text=label, fill=MUTED,
                                   font=('Microsoft YaHei UI', 9))
            canvas.create_rectangle(x+3, y+4, x+picture.width()+3, y+picture.height()+4,
                                    fill='#cbd0c4', width=0)
            item = canvas.create_image(x, y, image=picture, anchor='nw')
            self.preview_items[item] = path
            x += picture.width()+gap
        canvas.configure(scrollregion=(0, 0, scroll_width, scroll_height))

    def cancel_preview_redraw(self):
        if self.redraw_task is not None:
            self.root.after_cancel(self.redraw_task)
            self.redraw_task = None

    def save_preferences(self):
        try:
            for name, pane in (('projects', self.project_pane), ('editor', self.editor), ('inspector', self.inspector)):
                size = pane.winfo_height() if name == 'editor' else pane.winfo_width()
                if pane.winfo_ismapped() and size > 1:
                    self.layout[name] = size
            PREFS.parent.mkdir(parents=True, exist_ok=True)
            data = {'font': str(self.materials.font) if self.materials.font != self.defaults.font else '',
                    'paper': str(self.materials.paper) if self.materials.paper else 'built-in',
                    'destination': str(self.destination),
                    'projects': [str(project) for project in self.projects],
                    'active_project': str(self.project) if self.project else '',
                    'output_project': str(self.output_project) if self.output_project else '',
                    'controls': {key: value.get() for key, value in self.controls.items()}, 'layout': self.layout}
            temporary = PREFS.with_suffix('.tmp')
            temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
            temporary.replace(PREFS)
        except OSError:
            pass

    def close(self):
        if self.busy:
            self.status.configure(text='请等这一轮排版完成后，再关闭窗口。')
            return
        self.cancel_preview_redraw()
        self.save_preferences()
        self.preview_folder.cleanup()
        self.root.destroy()


def main():
    parser = argparse.ArgumentParser(description=TITLE)
    parser.add_argument('--render', type=Path, help='直接排版 TXT、Markdown 或 MDX 原稿')
    parser.add_argument('--output', type=Path, help='PNG 导出文件夹')
    parser.add_argument('--name', help='导出的 PNG 名称，多页使用同一名称加页码')
    parser.add_argument('--ink-width', type=float, default=0, help='笔画粗细增减，单位为像素')
    parser.add_argument('--photo-blur', type=float, default=0, help='整张照片模糊程度，单位为像素')
    parser.add_argument('--seed', type=int, help='用相同的随机种子复现字距和单字起伏')
    parser.add_argument('--spacing-variation', type=float, default=.65,
                        help='词内和词间字距变化，0 到 1，0 保留原排版')
    parser.add_argument('--font-variation', type=float, default=1., help='微差字库混用概率，0 到 1')
    parser.add_argument('--horizontal-pixels', type=float, default=1.5, help='单字左右浮动幅度，0 到 4 像素')
    parser.add_argument('--portable', action='store_true', help='使用打包的字体和默认横格')
    args = parser.parse_args()
    if args.render:
        if not args.output:
            parser.error('--render 需要指定 --output')
        args.output.mkdir(parents=True, exist_ok=True)
        try:
            text = read_source(args.render)
            export_name = args.name or suggested_export_name(text, args.render.name)
            effects = {'ink_width': args.ink_width, 'photo_blur': args.photo_blur,
                       'spacing_variation': args.spacing_variation, 'font_variation': args.font_variation,
                       'horizontal_pixels': args.horizontal_pixels}
            render_document(text, args.output, default_materials(portable=args.portable), effects,
                            preview=False, export_name=export_name, seed=randbits(64) if args.seed is None else args.seed)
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
