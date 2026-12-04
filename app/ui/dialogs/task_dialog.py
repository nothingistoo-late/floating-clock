"""
Quick Task Dialog (Focus MIT) — 1 mục tiêu quan trọng nhất trong ngày hiển thị cạnh đồng hồ.
"""
import tkinter as tk

from app.ui.widgets import RoundedButton, ThemedDialog, ToggleSwitch, entry, header


class QuickTaskDialog(ThemedDialog):
    def __init__(self, master_app):
        super().__init__(master_app, "Việc quan trọng hôm nay", width=460)
        self.app = master_app
        task_cfg = self.app.config.get("focus_task", {})
        self._text = task_cfg.get("text", "")
        self.var_enable = tk.BooleanVar(value=task_cfg.get("enabled", True))
        self.bind("<Return>", lambda e: self.save_task())
        self.show(focus_widget=None)
        try:
            self.ent_task.focus_set()
            self.ent_task.icursor("end")
        except Exception:
            pass

    def build(self, body):
        header(body, "Việc quan trọng nhất hôm nay",
               "Giữ đúng 1 mục tiêu hiển thị cạnh đồng hồ để không bị xao nhãng.", wrap=410).pack(fill="x")
        self.ent_task = entry(body, width=44, size=11)
        self.ent_task.pack(fill="x", pady=(16, 10))
        self.ent_task.insert(0, self._text)
        ToggleSwitch(body, "Hiện việc này trên đồng hồ", variable=self.var_enable).pack(anchor="w")

        foot = self.footer()
        RoundedButton(foot, "Lưu", command=self.save_task, variant="primary", width=96, height=38).pack(side="right")
        RoundedButton(foot, "Xoá / Hoàn thành", command=self.clear_task, variant="ghost", height=38).pack(side="right", padx=(0, 6))

    def get_state(self):
        return self.ent_task.get()

    def set_state(self, state):
        if state is not None:
            self.ent_task.delete(0, "end")
            self.ent_task.insert(0, state)

    def save_task(self):
        txt = self.ent_task.get().strip()
        self.app.config.setdefault("focus_task", {})
        self.app.config["focus_task"]["text"] = txt
        self.app.config["focus_task"]["enabled"] = self.var_enable.get() and bool(txt)
        self.app.save_config()
        self.app.update_extra_info_visibility()
        self.destroy()

    def clear_task(self):
        self.app.config.setdefault("focus_task", {})
        self.app.config["focus_task"]["text"] = ""
        self.app.config["focus_task"]["enabled"] = False
        self.app.save_config()
        self.app.update_extra_info_visibility()
        self.destroy()
