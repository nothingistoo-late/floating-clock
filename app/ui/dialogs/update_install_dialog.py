"""
Cửa sổ "Cập nhật Floating Clock" — hiện tiến độ tải bộ cài mới, kiểm tra chữ ký,
rồi hỏi lại lần cuối trước khi đóng app để cài đè.

Trạng thái: "working" (đang tải / xác minh) → "ready" (chờ bấm cài) hoặc "error" (báo lỗi + mở GitHub).
Mọi nội dung dựng lại từ trạng thái → đổi theme sáng / tối giữa chừng không mất tiến độ.
"""
import tkinter as tk
from tkinter import ttk

from app.messages import UPDATE_TEXTS as T
from app.services.update_service import UpdateManager
from app.ui.dpi import px
from app.ui.widgets import RoundedButton, ThemedDialog, header, label

MB = 1024 * 1024


class UpdateInstallDialog(ThemedDialog):
    """Điều khiển 1 lượt UpdateInstaller; bấm cài thì gọi on_install(path)."""

    def __init__(self, master_app, update_info, installer, on_install):
        self.update_info = update_info or {}
        self.installer = installer
        self.on_install = on_install
        self.version = self.update_info.get("latest_version", "")
        self.state = "working"
        self.stage = "manifest"
        self.done_bytes = 0
        self.total_bytes = 0
        self.error = ""
        self.path = None
        self._installing = False
        super().__init__(master_app, T["dlg_title"], width=440)
        self.protocol("WM_DELETE_WINDOW", self.close)
        self.show()
        # Gửi kết quả về qua cửa sổ gốc của app (luôn còn sống), kể cả khi hộp thoại này đã đóng
        root = getattr(master_app, "root", master_app)
        started = self.installer.start(
            self.update_info,
            on_progress=self._on_progress,
            on_done=self._on_done,
            dispatcher=lambda fn: root.after(0, fn),
        )
        if not started:
            self._on_done({"ok": False, "cancelled": False, "error": "Đang có một lượt cập nhật khác chạy dở"})

    # ---------------- Dựng giao diện theo trạng thái ----------------
    def build(self, body):
        self._bar = None
        self._status = None
        self._detail = None
        foot = self.footer()
        if self.state == "ready":
            header(body, T["ready_header"].format(version=self.version), wrap=390).pack(fill="x")
            label(body, T["ready_body"], size=10, color="text2", wraplength=390, justify="left").pack(anchor="w", pady=(10, 0))
            RoundedButton(foot, T["btn_install"], command=self._install, variant="primary", height=38).pack(side="right")
            RoundedButton(foot, T["btn_later"], command=self.close, variant="secondary", height=38).pack(side="right", padx=(0, 8))
            return
        if self.state == "error":
            header(body, T["error_header"], wrap=390).pack(fill="x")
            label(body, T["error_body"].format(error=self.error), size=10, color="text2",
                  wraplength=390, justify="left").pack(anchor="w", pady=(10, 0))
            RoundedButton(foot, T["btn_github"], command=self._open_github, variant="primary", height=38).pack(side="right")
            RoundedButton(foot, T["btn_close"], command=self.close, variant="secondary", height=38).pack(side="right", padx=(0, 8))
            return

        header(body, T["header"].format(version=self.version), T["sub"], wrap=390).pack(fill="x")
        self._bar = ttk.Progressbar(body, mode="determinate", maximum=1000, length=px(390))
        self._bar.pack(fill="x", pady=(14, 8))
        row = tk.Frame(body, bg=self.p["surface"])
        row.pack(fill="x")
        self._status = label(row, "", size=10, color="text2", anchor="w")
        self._status.pack(side="left")
        self._detail = label(row, "", size=9, color="text3", anchor="e")
        self._detail.pack(side="right")
        RoundedButton(foot, T["btn_cancel"], command=self.close, variant="secondary", height=36).pack(side="right")
        self._render_progress()

    def _render_progress(self):
        if self._bar is None:
            return
        try:
            if self.stage == "download" and self.total_bytes > 0:
                self._bar.configure(mode="determinate")
                self._bar.stop()
                self._bar["value"] = min(1000, int(self.done_bytes * 1000 / self.total_bytes))
                self._detail.configure(text=T["size_fmt"].format(done=self.done_bytes / MB, total=self.total_bytes / MB))
            elif self.stage == "verify":
                self._bar.configure(mode="determinate")
                self._bar.stop()
                self._bar["value"] = 1000
                self._detail.configure(text="")
            else:
                self._bar.configure(mode="indeterminate")
                self._bar.start(12)
                self._detail.configure(text="")
            self._status.configure(text=T.get(f"stage_{self.stage}", ""))
        except tk.TclError:
            pass

    def _set_state(self, state):
        self.state = state
        try:
            if self.winfo_exists():
                self._build_all()
                self.refit()
        except tk.TclError:
            pass

    # ---------------- Kết quả từ luồng tải ----------------
    def _alive(self):
        try:
            return bool(self.winfo_exists())
        except tk.TclError:
            return False

    def _on_progress(self, stage, done, total):
        if not self._alive():
            return
        stage_changed = stage != self.stage
        self.stage, self.done_bytes, self.total_bytes = stage, done, total
        if stage_changed or stage == "download":
            self._render_progress()

    def _on_done(self, result):
        if result.get("cancelled"):
            return
        if not self._alive():
            # Hộp thoại đã đóng đúng lúc tải xong → bỏ file tải dở / không dùng tới
            self.installer.cleanup()
            return
        if result.get("ok"):
            self.path = result.get("path")
            self.version = result.get("version") or self.version
            self._set_state("ready")
        else:
            self.error = result.get("error") or "Lỗi không rõ"
            self._set_state("error")

    # ---------------- Nút bấm ----------------
    def _install(self):
        if self._installing or not self.path:
            return
        self._installing = True
        path = self.path
        try:
            self.destroy()
        except tk.TclError:
            pass
        self.on_install(path)

    def _open_github(self):
        UpdateManager.open_release_page(self.update_info.get("release_url"))
        self.close()

    def close(self):
        if not self._installing:
            if self.state == "working":
                self.installer.cancel()
            else:
                self.installer.cleanup()
        try:
            if self._bar is not None:
                self._bar.stop()
        except tk.TclError:
            pass
        try:
            self.destroy()
        except tk.TclError:
            pass
