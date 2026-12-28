"""
Cửa sổ nhỏ "Đang kiểm tra cập nhật..." — cho người dùng biết app đang làm gì trong lúc chờ
(kiểm tra bản app mới trên GitHub + cập nhật yt-dlp có thể mất vài chục giây).
"""
import tkinter as tk
from tkinter import ttk

from app.core.text_utils import strip_emoji
from app.ui import theme
from app.ui.dpi import px
from app.ui.widgets import RoundedButton, ThemedDialog, aa_circle, label


class UpdateProgressDialog(ThemedDialog):
    """Hiện trạng thái từng phần, có thanh chạy. Bấm "Ẩn" thì vẫn kiểm tra ngầm và báo kết quả khi xong."""

    def __init__(self, master_app):
        super().__init__(master_app, "Kiểm tra cập nhật", width=420)
        self.app = master_app
        self._rows = {
            "app": ["Ứng dụng: đang hỏi GitHub phiên bản mới nhất...", False],
            "ytdlp": ["yt-dlp (trình lấy video YouTube): đang chuẩn bị...", False],
        }
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.show()

    def build(self, body):
        label(body, "Đang kiểm tra cập nhật", size=15, weight="bold", kind="display").pack(anchor="w")
        self.bar = ttk.Progressbar(body, mode="indeterminate", length=px(370))
        self.bar.pack(fill="x", pady=(12, 14))
        self.bar.start(12)
        self._widgets = {}
        for key in ("app", "ytdlp"):
            row = tk.Frame(body, bg=self.p["surface"])
            row.pack(fill="x", pady=3)
            dot = tk.Canvas(row, width=px(12), height=px(12), bg=self.p["surface"], highlightthickness=0, bd=0)
            dot.pack(side="left", padx=(0, 10))
            lbl = label(row, "", size=10, color="text2", anchor="w", justify="left", wraplength=340)
            lbl.pack(side="left", fill="x")
            self._widgets[key] = (dot, lbl)
            self._render_row(key)

        foot = self.footer(pady=(16, 0))
        RoundedButton(foot, "Ẩn (vẫn kiểm tra ngầm)", command=self.close, variant="secondary", height=34, font_size=9).pack(side="right")

    def _render_row(self, key):
        text, done = self._rows[key]
        dot, lbl = self._widgets[key]
        dot.delete("all")
        aa_circle(dot, px(6), px(6), px(5), fill=self.p["success"] if done else theme.tint("accent", 0.55))
        lbl.configure(text=text, fg=self.p["text"] if done else self.p["text2"])

    # ---------------- Cập nhật trạng thái ----------------
    def set_app_status(self, text, done=False):
        self._set("app", text, done)

    def set_ytdlp_status(self, text, done=False):
        self._set("ytdlp", text, done)

    def _set(self, key, text, done):
        self._rows[key] = [strip_emoji(text), done]
        try:
            if self.winfo_exists():
                self._render_row(key)
        except Exception:
            pass

    def close(self):
        try:
            self.bar.stop()
        except Exception:
            pass
        try:
            self.destroy()
        except Exception:
            pass
