"""Màn hình chào lần đầu mở app: chọn nhóm tính năng sẽ dùng, nhóm không chọn thì ẩn khỏi menu cho gọn."""
import tkinter as tk

from app.core import features, shortcuts
from app.messages import WELCOME_TEXTS
from app.ui.widgets import RoundedButton, ThemedDialog, ToggleSwitch, header, label

WRAP = 400


class WelcomeDialog(ThemedDialog):
    def __init__(self, app):
        super().__init__(app, WELCOME_TEXTS["title"], width=WRAP + 2 * ThemedDialog.PAD_X)
        self.app = app
        self._vars = {key: tk.BooleanVar(self, value=True) for key in features.FEATURE_KEYS}
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.show()

    def build(self, body):
        surface = self.p["surface"]
        header(body, WELCOME_TEXTS["header"], WELCOME_TEXTS["sub"], wrap=WRAP).pack(anchor="w")
        box = tk.Frame(body, bg=surface)
        box.pack(fill="x", pady=(14, 0))
        for key, name, note in features.FEATURES:
            ToggleSwitch(box, name, self._vars[key], bg=surface).pack(anchor="w", pady=(6, 0))
            label(box, note, size=9, color="text3", bg=surface, wraplength=WRAP - 54, justify="left").pack(
                anchor="w", padx=(54, 0))
        label(body, shortcuts.fill(WELCOME_TEXTS["hint"], self.app.config), size=9, color="text2", bg=surface,
              wraplength=WRAP, justify="left").pack(anchor="w", pady=(16, 0))
        RoundedButton(self.footer(), WELCOME_TEXTS["start"], command=self._start, variant="primary", height=38).pack(side="right")

    def _start(self):
        for key, var in self._vars.items():
            features.set_on(self.app.config, key, var.get())
        self.close()
        if self._vars["salary"].get():
            self.app.open_control_center("salary")      # phải nhập mức lương thì mới đếm được

    def close(self):
        """Đóng bằng nút X: giữ mọi tính năng đang bật, không hỏi lại lần sau."""
        self.app.config["onboarded"] = True
        self.app.features_changed()
        super().close()
