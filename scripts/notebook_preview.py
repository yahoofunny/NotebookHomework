"""A separate, zoomable window for rendered notebook pages."""

import tkinter as tk
from tkinter import ttk

from PIL import Image, ImageTk


ZOOMS = ('适合窗口', '50%', '75%', '100%')


def page_photo(page, zoom, available, master):
    if zoom == ZOOMS[0]:
        page = page.copy()
        page.thumbnail(available, Image.Resampling.LANCZOS)
    elif zoom != '100%':
        ratio = int(zoom.rstrip('%'))/100
        size = tuple(max(1, round(edge*ratio)) for edge in page.size)
        page = page.resize(size, Image.Resampling.LANCZOS)
    return ImageTk.PhotoImage(page, master=master)


class LargePreview:
    def __init__(self, parent, stage_color):
        self.window = window = tk.Toplevel(parent)
        self.window.minsize(420, 300)
        self.page = self.photo = self.redraw = None
        top = ttk.Frame(window, padding=(12, 8))
        top.pack(fill='x')
        self.title = ttk.Label(top, style='Heading.TLabel')
        self.title.pack(side='left')
        ttk.Button(top, text='关闭', command=window.destroy).pack(side='right')
        self.zoom = ttk.Combobox(top, values=ZOOMS, state='readonly', width=8)
        self.zoom.current(0)
        self.zoom.pack(side='right', padx=8)
        self.zoom.bind('<<ComboboxSelected>>', self.reset_view)
        self.next = ttk.Button(top, text='下一页', command=lambda: self.turn(1))
        self.next.pack(side='right')
        self.previous = ttk.Button(top, text='上一页', command=lambda: self.turn(-1))
        self.previous.pack(side='right', padx=(5, 4))

        stage = ttk.Frame(window)
        stage.pack(fill='both', expand=True)
        stage.rowconfigure(0, weight=1)
        stage.columnconfigure(0, weight=1)
        self.canvas = canvas = tk.Canvas(stage, background=stage_color, highlightthickness=0, takefocus=True)
        canvas.grid(row=0, column=0, sticky='nsew')
        vertical = ttk.Scrollbar(stage, orient='vertical', command=canvas.yview)
        horizontal = ttk.Scrollbar(stage, orient='horizontal', command=canvas.xview)
        vertical.grid(row=0, column=1, sticky='ns')
        horizontal.grid(row=1, column=0, sticky='ew')
        canvas.configure(xscrollcommand=horizontal.set, yscrollcommand=vertical.set)
        canvas.bind('<Configure>', self.schedule_draw)
        canvas.bind('<ButtonPress-1>', lambda event: canvas.scan_mark(event.x, event.y))
        canvas.bind('<B1-Motion>', lambda event: canvas.scan_dragto(event.x, event.y, gain=1))
        canvas.bind('<Double-Button-1>', self.toggle_zoom)
        canvas.bind('<MouseWheel>', lambda event: canvas.yview_scroll(-int(event.delta/120)*3, 'units'))
        canvas.bind('<Shift-MouseWheel>', lambda event: canvas.xview_scroll(-int(event.delta/120)*3, 'units'))
        window.bind('<Escape>', lambda _event: window.destroy())
        window.bind('<Prior>', lambda _event: self.turn(-1))
        window.bind('<Next>', lambda _event: self.turn(1))
        window.bind('<Destroy>', self.cancel_pending_draw)
        window.state('zoomed')

    def show(self, paths, index):
        self.paths, self.index = tuple(paths), index
        self.load_page()
        self.window.deiconify()
        self.window.lift()
        self.canvas.focus_set()

    def turn(self, step):
        index = max(0, min(len(self.paths)-1, self.index+step))
        if index != self.index:
            self.index = index
            self.load_page()

    def load_page(self):
        self.previous.configure(state='normal' if self.index > 0 else 'disabled')
        self.next.configure(state='normal' if self.index+1 < len(self.paths) else 'disabled')
        title = f'作业预览 · {self.index+1}/{len(self.paths)}'
        self.title.configure(text=title)
        self.window.title(title)
        self.page = None
        try:
            with Image.open(self.paths[self.index]) as page:
                self.page = page.copy()
        except OSError:
            pass
        self.reset_view()

    def toggle_zoom(self, event):
        if self.page is None:
            return
        canvas = self.canvas
        if self.zoom.current() == 0:
            left, top = canvas.coords(self.image_item)
            x = (canvas.canvasx(event.x)-left)/self.photo.width()
            y = (canvas.canvasy(event.y)-top)/self.photo.height()
            self.zoom.set('100%')
            self.draw()
            left, top = canvas.coords(self.image_item)
            _, _, width, height = map(float, canvas.cget('scrollregion').split())
            canvas.xview_moveto((left+x*self.photo.width()-event.x)/width)
            canvas.yview_moveto((top+y*self.photo.height()-event.y)/height)
        else:
            self.zoom.current(0)
            self.reset_view()
        return 'break'

    def reset_view(self, _event=None):
        self.draw()
        self.canvas.xview_moveto(0)
        self.canvas.yview_moveto(0)

    def schedule_draw(self, _event):
        if self.redraw is not None:
            self.window.after_cancel(self.redraw)
        self.redraw = self.window.after(90, self.draw)

    def cancel_pending_draw(self, event):
        if event.widget == self.window and self.redraw is not None:
            self.window.after_cancel(self.redraw)
            self.redraw = None

    def draw(self):
        if self.redraw is not None:
            self.window.after_cancel(self.redraw)
            self.redraw = None
        canvas = self.canvas
        canvas.delete('all')
        width, height = max(1, canvas.winfo_width()), max(1, canvas.winfo_height())
        if self.page is None:
            self.photo = None
            canvas.configure(scrollregion=(0, 0, width, height))
            canvas.create_text(width/2, height/2, text='找不到预览图片，请重新生成。')
            return
        self.photo = page_photo(self.page, self.zoom.get(), (max(1, width-32), max(1, height-32)), canvas)
        region_width = max(width, self.photo.width()+32)
        region_height = max(height, self.photo.height()+32)
        canvas.configure(scrollregion=(0, 0, region_width, region_height))
        self.image_item = canvas.create_image((region_width-self.photo.width())//2,
                                              (region_height-self.photo.height())//2,
                                              image=self.photo, anchor='nw')
