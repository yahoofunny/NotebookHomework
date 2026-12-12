"""Draggable desktop dividers with minimum sizes for their neighboring panels."""

import tkinter as tk
from tkinter import ttk


SASH_WIDTH = 7


class ScrollablePanel(ttk.Frame):
    """A settings body that scrolls without binding wheel events outside its subtree."""

    def __init__(self, parent, *, background):
        super().__init__(parent)
        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)
        self.canvas = tk.Canvas(self, background=background, highlightthickness=0,
                                width=210, height=1, yscrollincrement=20)
        self.scrollbar = ttk.Scrollbar(self, orient='vertical', command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.grid(row=0, column=0, sticky='nsew')
        self.scrollbar.grid(row=0, column=1, sticky='ns', padx=(4, 0))
        self.content = ttk.Frame(self.canvas)
        self.window = self.canvas.create_window((0, 0), window=self.content, anchor='nw')
        self.content.bind('<Configure>', self.update_region)
        self.canvas.bind('<Configure>', self.update_region)
        self.wheel_tag = f'NotebookSettingsWheel{str(self).replace(".", "_")}'
        for sequence in ('<MouseWheel>', '<Button-4>', '<Button-5>'):
            self.bind_class(self.wheel_tag, sequence, self.scroll_wheel)

    def update_region(self, _event=None):
        width = max(1, self.canvas.winfo_width())
        self.canvas.itemconfigure(self.window, width=width)
        height = self.content.winfo_reqheight()
        # One scroll unit of bottom padding prevents increment snapping from clipping buttons.
        region_height = height+20 if height > self.canvas.winfo_height() else self.canvas.winfo_height()
        self.canvas.configure(scrollregion=(0, 0, width, region_height))
        if height > self.canvas.winfo_height():
            self.scrollbar.grid()
        else:
            self.scrollbar.grid_remove()

    def bind_mousewheel(self):
        def bind(widget):
            tags = widget.bindtags()
            if self.wheel_tag not in tags:
                widget.bindtags((self.wheel_tag, *tags))
            for child in widget.winfo_children():
                bind(child)
        bind(self)

    def scroll_wheel(self, event):
        # Windows may deliver a wheel event to a focused child after the pointer leaves.
        try:
            hovered = self.winfo_containing(event.x_root, event.y_root)
        except tk.TclError:
            return
        while hovered is not None and hovered is not self:
            hovered = hovered.master
        if hovered is None:
            return
        number = getattr(event, 'num', None)
        if number in (4, 5):
            steps = -3 if number == 4 else 3
        else:
            delta = getattr(event, 'delta', 0)
            if not delta:
                return
            steps = (-1 if delta > 0 else 1)*max(1, abs(int(delta))//120)*3
        self.canvas.yview_scroll(steps, 'units')
        return 'break'


class PaneSplit(ttk.Panedwindow):
    def __init__(self, parent, orientation, minimums):
        super().__init__(parent, orient=orientation)
        self.horizontal = orientation == 'horizontal'
        self.minimums = minimums
        self.drag = None
        self.bind('<ButtonPress-1>', self.begin_drag)
        self.bind('<B1-Motion>', self.move_drag)
        self.bind('<ButtonRelease-1>', self.end_drag)
        self.bind('<Configure>', lambda _event: self.after_idle(self.keep_minimums))

    def restore_once(self, first, last=None):
        def mapped(_event):
            self.unbind('<Map>', binding)
            self.after_idle(self.set_sizes, first, last)

        binding = self.bind('<Map>', mapped)

    def length(self):
        return self.winfo_width() if self.horizontal else self.winfo_height()

    def keep_minimums(self):
        count = len(self.panes())
        if count >= 2:
            last = self.length()-self.sashpos(1)-SASH_WIDTH if count == 3 else None
            self.set_sizes(self.sashpos(0), last)

    def set_sizes(self, first, last=None):
        available = self.length()-SASH_WIDTH*(len(self.panes())-1)
        first_min, center_min, *end_min = self.minimums
        reserved = center_min+(end_min[0] if last is not None else 0)
        if available < first_min+reserved:
            return
        first = min(max(first_min, first), available-reserved)
        if last is None:
            self.sashpos(0, first)
            return
        last = min(max(end_min[0], last), available-first-center_min)
        end = self.length()-last-SASH_WIDTH
        if first < self.sashpos(1):
            self.sashpos(0, first)
            self.sashpos(1, end)
        else:
            self.sashpos(1, end)
            self.sashpos(0, first)

    def begin_drag(self, event):
        index = self.identify(event.x, event.y)
        if index != '':
            index = int(index)
            coordinate = event.x if self.horizontal else event.y
            self.drag = index, coordinate-self.sashpos(index)
            return 'break'
        self.drag = None

    def move_drag(self, event):
        if self.drag is None:
            return
        index, offset = self.drag
        coordinate = event.x if self.horizontal else event.y
        start = self.sashpos(index-1)+SASH_WIDTH if index > 0 else 0
        end = self.sashpos(index+1) if index+2 < len(self.panes()) else self.length()
        lower = start+self.minimums[index]
        upper = end-SASH_WIDTH-self.minimums[index+1]
        if lower <= upper:
            self.sashpos(index, min(max(lower, coordinate-offset), upper))
        return 'break'

    def end_drag(self, _event):
        if self.drag is not None:
            self.drag = None
            return 'break'
