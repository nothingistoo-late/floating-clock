"""
Dialog nhập giờ bắt đầu tăng ca
"""
import tkinter as tk
from datetime import datetime
from tkinter import messagebox

from app.core.salary_calculator import resolve_ot_multiplier, set_ot_start
from app.ui.widgets import RoundedButton, ThemedDialog, entry, header, label


class OvertimeStartDialog(ThemedDialog):
    """Nhập giờ bắt đầu OT — tiền OT = (now - start) × đơn giá giờ × hệ số."""

    def __init__(self, master_app, default_time="17:45"):
        super().__init__(master_app, "Bắt đầu tăng ca", width=420)
        self.app = master_app
        now = datetime.now()
        self._mult, self._kind = resolve_ot_multiplier(now, self.app.config)
        self._time = (default_time or now.strftime("%H:%M"))[:5]
        self.bind("<Return>", lambda e: self._confirm())
        self.show()
        try:
            self.ent_time.focus_set()
            self.ent_time.select_range(0, "end")
        except Exception:
            pass

    def build(self, body):
        header(body, "Bắt đầu tăng ca",
               "Tiền tăng ca = thời gian từ giờ bắt đầu đến hiện tại × đơn giá giờ × hệ số.", wrap=370).pack(fill="x")

        row = tk.Frame(body, bg=self.p["surface"])
        row.pack(fill="x", pady=(18, 0))
        label(row, "Giờ bắt đầu", size=10, color="text2").pack(side="left")
        self.ent_time = entry(row, width=7, size=14, justify="center", numeric=True)
        self.ent_time.pack(side="left", padx=(12, 0))
        self.ent_time.insert(0, self._time)
        label(row, f"Hệ số hôm nay  ×{self._mult:g}  ({self._kind})", size=10, color="warn").pack(side="right")

        foot = self.footer()
        RoundedButton(foot, "Bắt đầu đếm", command=self._confirm, variant="primary", height=38).pack(side="right")
        RoundedButton(foot, "Huỷ", command=self.close, variant="secondary", height=38).pack(side="right", padx=(0, 8))

    def get_state(self):
        return self.ent_time.get()

    def set_state(self, state):
        if state is not None:
            self.ent_time.delete(0, "end")
            self.ent_time.insert(0, state)

    def _confirm(self):
        raw = self.ent_time.get().strip()
        try:
            set_ot_start(self.app.config, raw, datetime.now())
            self.app.save_config()
            if hasattr(self.app, "update_extra_info_visibility"):
                self.app.update_extra_info_visibility()
            self.destroy()
        except Exception as e:
            messagebox.showerror("Lỗi", str(e), parent=self)
