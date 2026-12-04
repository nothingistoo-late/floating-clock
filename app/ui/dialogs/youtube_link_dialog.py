"""
Dialog dán link YouTube để xem khi rê chuột vào đồng hồ
"""
from app.services.youtube_player import parse_youtube_url
from app.ui.widgets import RoundedButton, ThemedDialog, entry, header, label


class YouTubeLinkDialog(ThemedDialog):
    """Nhập / dán link YouTube → phát trong popup hover của đồng hồ."""

    def __init__(self, master_app, initial_url=""):
        super().__init__(master_app, "Xem YouTube khi rê chuột", width=480)
        self.app = master_app
        self._url = initial_url or self._clipboard_youtube_url() or ""
        self._err = ""
        self.bind("<Return>", lambda e: self._confirm())
        self.show()
        try:
            self.ent_url.focus_set()
            self.ent_url.select_range(0, "end")
        except Exception:
            pass

    def build(self, body):
        header(body, "Xem YouTube khi rê chuột",
               "Giữ chuột trên đồng hồ khoảng 3 giây để hiện video, rê ra ngoài là ẩn và tạm dừng. "
               "Dán được cả link playlist / Mix. Phát trực tuyến, không tải video về máy.", wrap=430).pack(fill="x")
        self.ent_url = entry(body, width=50, size=10)
        self.ent_url.pack(fill="x", pady=(16, 0))
        self.ent_url.insert(0, self._url)
        self.lbl_err = label(body, self._err, size=9, color="danger", wraplength=430, justify="left")
        self.lbl_err.pack(anchor="w", pady=(6, 0))

        foot = self.footer(pady=(12, 0))
        RoundedButton(foot, "Phát", command=self._confirm, variant="primary", width=96, height=38).pack(side="right")
        RoundedButton(foot, "Huỷ", command=self.close, variant="secondary", height=38).pack(side="right", padx=(0, 8))

    def get_state(self):
        return self.ent_url.get()

    def set_state(self, state):
        if state is not None:
            self.ent_url.delete(0, "end")
            self.ent_url.insert(0, state)

    def _clipboard_youtube_url(self):
        """Clipboard đang chứa link YouTube thì điền sẵn luôn cho tiện."""
        try:
            txt = self.clipboard_get()
        except Exception:
            return ""
        return txt.strip() if parse_youtube_url(txt) else ""

    def _confirm(self):
        raw = self.ent_url.get().strip()
        if not parse_youtube_url(raw):
            self._err = "Link không hợp lệ — dán link dạng youtube.com/watch?v=... hoặc youtu.be/..."
            self.lbl_err.configure(text=self._err)
            return
        # Đóng dialog trước để popup video không bị dialog che / tranh focus
        self.destroy()
        self.app.play_youtube_url(raw)
