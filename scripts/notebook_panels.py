"""Draggable desktop dividers with minimum sizes for their neighboring panels."""

from tkinter import ttk


SASH_WIDTH = 7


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
