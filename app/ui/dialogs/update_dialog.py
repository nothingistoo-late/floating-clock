"""
Update Notification Dialog
Displays release notes and provides direct link to download the new version.
"""
import tkinter as tk
import webbrowser
from tkinter import ttk

from app.core.text_utils import strip_emoji
from app.services.update_service import UpdateManager
from app.ui.widgets import RoundedButton, ThemedDialog, header, label


class UpdateNotificationDialog(ThemedDialog):
    """Cửa sổ thông báo có phiên bản mới với changelog và nút tải về"""

    def __init__(self, master, update_info, extra_note=None):
        self.update_info = update_info or {}
        latest = self.update_info.get("latest_version", "mới nhất")
        super().__init__(master, f"Có bản cập nhật mới ({latest})", width=520)
        self.extra_note = strip_emoji(extra_note) if extra_note else None
        self.show()

    def build(self, body):
        latest = self.update_info.get("latest_version", "mới nhất")
        curr = self.update_info.get("current_version", "")
        header(body, "Đã có phiên bản mới", f"Đang dùng {curr}  →  bản mới nhất {latest}", wrap=470).pack(fill="x")
        if self.extra_note:
            label(body, self.extra_note, size=9, color="success", wraplength=470, justify="left").pack(anchor="w", pady=(6, 0))

        rel_title = strip_emoji(self.update_info.get("title", ""))
        if rel_title and rel_title != latest:
            label(body, rel_title, size=11, weight="bold").pack(anchor="w", pady=(14, 0))

        label(body, "Những thay đổi", size=10, weight="bold", color="text2").pack(anchor="w", pady=(14, 6))
        box = tk.Frame(body, bg=self.p["surface2"], highlightthickness=1, highlightbackground=self.p["border"])
        box.pack(fill="both", expand=True)
        scroll = ttk.Scrollbar(box, orient="vertical")
        scroll.pack(side="right", fill="y")
        txt = tk.Text(box, height=12, width=60, font=self.font(10), bg=self.p["surface2"], fg=self.p["text"],
                      wrap="word", padx=12, pady=10, relief="flat", bd=0, highlightthickness=0,
                      yscrollcommand=scroll.set)
        txt.pack(side="left", fill="both", expand=True)
        scroll.configure(command=txt.yview)
        changelog = self.update_info.get("changelog", "").strip() or "Bản cập nhật tối ưu hiệu năng và sửa các lỗi nhỏ (づ｡◕‿‿◕｡)づ"
        txt.insert("1.0", changelog)
        txt.configure(state="disabled")

        foot = self.footer()
        RoundedButton(foot, "Tải bản mới (GitHub)", command=self._open_download, variant="primary", height=38).pack(side="right")
        RoundedButton(foot, "Để sau", command=self.close, variant="secondary", height=38).pack(side="right", padx=(0, 8))

    def _open_download(self):
        # Chỉ mở link GitHub hợp lệ (chống link lạ trong phản hồi API)
        url = UpdateManager.sanitize_release_url(self.update_info.get("release_url"))
        try:
            webbrowser.open(url)
        except Exception:
            pass
        self.destroy()
