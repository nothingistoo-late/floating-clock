"""
Alert Notification Dialog (Alarm, Timer, and Target Time triggers)
Chấm tròn nhịp đập + tiêu đề lớn, nút Tắt chuông nổi bật; Esc / Enter / Space đều tắt.
"""
import tkinter as tk

from app.core.logger import log_exception_throttled
from app.services.sound_service import sound_mgr
from app.ui import theme
from app.ui.dpi import px
from app.ui.widgets import RoundedButton, ThemedDialog, aa_circle, label


class AlertNotificationDialog(ThemedDialog):
    def __init__(self, master, title_text, message_text, on_dismiss=None, on_snooze=None, on_restart=None):
        super().__init__(master, title_text, width=420, close_on_escape=False)
        self.title_text = title_text
        self.message_text = message_text
        self.on_dismiss = on_dismiss
        self.on_snooze = on_snooze
        self.on_restart = on_restart
        self.flash_timer = None
        self._pulse = 0

        self.protocol("WM_DELETE_WINDOW", self.dismiss)
        for key in ("<Escape>", "<Return>", "<space>"):
            self.bind(key, lambda e: self.dismiss())
        self.show()
        self._flash()

    def build(self, body):
        head = tk.Frame(body, bg=self.p["surface"])
        head.pack(fill="x")
        self.dot = tk.Canvas(head, width=px(22), height=px(22), bg=self.p["surface"], highlightthickness=0, bd=0)
        self.dot.pack(side="left", padx=(0, 12))
        label(head, self.title_text, size=16, weight="bold", kind="display", wraplength=330, justify="left").pack(side="left", anchor="w")

        label(body, self.message_text, size=11, color="text2", wraplength=372, justify="left").pack(anchor="w", pady=(12, 0))

        foot = self.footer()
        # Nút chính ngoài cùng bên phải (pack side=right theo thứ tự từ phải sang trái)
        RoundedButton(foot, "Tắt chuông", command=self.dismiss, variant="primary", height=38, width=120).pack(side="right")
        if self.on_snooze:
            RoundedButton(foot, "Báo lại 5 phút", command=self.snooze, variant="secondary", height=38).pack(side="right", padx=(0, 8))
        if self.on_restart:
            RoundedButton(foot, "Lặp lại", command=self.restart, variant="secondary", height=38).pack(side="right", padx=(0, 8))
        self._draw_dot()

    # ---- chấm nhịp đập thay cho viền / chữ nhấp nháy ----
    def _draw_dot(self):
        try:
            p = self.p
            self.dot.delete("all")
            mid, r_out = px(11), px(10 if self._pulse % 2 == 0 else 8)
            halo = theme.tint("warn", 0.35)
            aa_circle(self.dot, mid, mid, r_out, fill=halo)
            aa_circle(self.dot, mid, mid, px(5), fill=p["warn"], under=halo)
        except Exception:
            pass

    def _flash(self):
        try:
            if self.winfo_exists():
                self._pulse += 1
                self._draw_dot()
                self.flash_timer = self.after(450, self._flash)
        except Exception:
            pass

    def _cleanup_timer(self):
        if self.flash_timer is not None:
            try:
                self.after_cancel(self.flash_timer)
            except Exception:
                pass
            self.flash_timer = None

    def _finish(self, callback):
        sound_mgr.stop_alarm()
        self._cleanup_timer()
        if callback:
            try:
                callback()
            except Exception:
                log_exception_throttled(source="AlertCallback")
        try:
            self.destroy()
        except Exception:
            pass

    def dismiss(self):
        self._finish(self.on_dismiss)

    def snooze(self):
        self._finish(self.on_snooze)

    def restart(self):
        self._finish(self.on_restart)

    def close(self):
        self.dismiss()
