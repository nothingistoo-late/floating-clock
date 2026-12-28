"""Thanh heo đất trên đồng hồ: "iPhone ▬▬▬▬──── 37%", vẽ trên Canvas nhỏ (không dùng ký tự khối nên font nào cũng đẹp)."""
import tkinter as tk

from app.ui import theme
from app.ui.dpi import px
from app.ui.widgets import text_width

MAX_NAME_CHARS = 22


class GoalBar(tk.Canvas):
    BAR_W, GAP, HEIGHT, THICKNESS = 90, 8, 18, 6

    def __init__(self, parent):
        super().__init__(parent, height=px(self.HEIGHT), width=1, highlightthickness=0, bd=0, cursor="hand2")
        self._shown = None      # (tên, %) đang vẽ
        self.width = 0

    def show(self, name, percent):
        if (name, percent) != self._shown:
            self._shown = (name, percent)
            self.redraw()

    def redraw(self):
        if self._shown is None:
            return
        name, percent = self._shown
        name = name if len(name) <= MAX_NAME_CHARS else name[:MAX_NAME_CHARS - 1] + "…"
        p = theme.palette()
        name_font, pct_font = theme.font(self, 9), theme.font(self, 9, "bold")
        bar_w, gap, mid = px(self.BAR_W), px(self.GAP), px(self.HEIGHT) // 2
        x0 = text_width(self, name_font, name) + gap
        self.width = x0 + bar_w + gap + text_width(self, pct_font, "100%")

        self.delete("all")
        self.configure(width=self.width, bg=p["surface"])
        self.create_text(0, mid, text=name, anchor="w", font=name_font, fill=p["text2"])
        cap = px(self.THICKNESS) / 2       # đầu tròn nhô ra nửa bề dày
        line = dict(width=px(self.THICKNESS), capstyle="round")
        self.create_line(x0 + cap, mid, x0 + bar_w - cap, mid, fill=p["border"], **line)
        if percent > 0:
            fill_to = x0 + cap + (bar_w - 2 * cap) * min(100, percent) / 100.0
            self.create_line(x0 + cap, mid, max(x0 + cap + 0.5, fill_to), mid, fill=p["accent"], **line)
        self.create_text(self.width, mid, text=f"{percent}%", anchor="e", font=pct_font, fill=p["accent"])
