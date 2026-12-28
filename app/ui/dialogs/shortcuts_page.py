"""Bảng điều khiển → trang Phím tắt: xem & đổi phím, chặn phím trùng."""
import tkinter as tk

from app.core import shortcuts
from app.ui.widgets import RoundedButton, label

NO_KEY = "chưa đặt"
MODIFIER_KEYSYMS = ("Control_L", "Control_R", "Shift_L", "Shift_R", "Alt_L", "Alt_R", "Win_L", "Win_R", "Caps_Lock")


class ShortcutsPage:
    """Phần trang Phím tắt của ControlCenterDialog (dùng self.app, self.p, self._card... của hộp thoại đó)."""

    _capturing = None           # thao tác đang chờ nhấn phím mới
    _key_bound = False          # trang có thể dựng lại nhiều lần, chỉ gắn sự kiện phím 1 lần

    def _page_shortcuts(self, page):
        self._key_buttons = {}
        self._capturing = None
        c = self._card(page, "Phím trên đồng hồ", "Bấm vào ô phím rồi nhấn phím mới. Esc để thôi. "
                       "Phím chỉ có tác dụng khi vừa bấm vào đồng hồ, trừ phím xuyên chuột dùng được ở mọi nơi.")
        grid = tk.Frame(c, bg=self.p["surface"])
        grid.pack(fill="x")
        grid.grid_columnconfigure(0, weight=1)
        for i, (action, _default, text) in enumerate(shortcuts.ACTIONS):
            label(grid, text, bg=self.p["surface"], wraplength=420, justify="left").grid(row=i, column=0, sticky="w", pady=4)
            button = RoundedButton(grid, "", command=lambda a=action: self._capture_key(a), width=130, height=30,
                                   font_size=9, bg=self.p["surface"])
            button.grid(row=i, column=1, sticky="e", padx=(12, 0), pady=4)
            self._key_buttons[action] = button
        row = self._row(c, (12, 0))
        self.lbl_key_status = label(row, "", size=9, bg=self.p["surface"], wraplength=400, justify="left")
        self.lbl_key_status.pack(side="left")
        self._btn(row, "Về mặc định", self._reset_keys, "ghost", height=32, font_size=9).pack(side="right")
        if not self._key_bound:
            self.bind("<KeyPress>", self._on_key_captured, add="+")
            self._key_bound = True
        self._refresh_keys()

    def _refresh_keys(self):
        for action, key in shortcuts.resolve(self.app.config).items():
            waiting = action == self._capturing
            self._key_buttons[action].configure_button("Nhấn phím..." if waiting else key or NO_KEY,
                                                       "primary" if waiting else "secondary")

    def _key_status(self, text, role="text2"):
        self.lbl_key_status.configure(text=text, fg=self.p[role])

    def _capture_key(self, action):
        self._capturing = None if self._capturing == action else action
        self._key_status("")
        self._refresh_keys()
        self.focus_set()        # ô nhập ở trang khác đang giữ con trỏ thì phím sẽ rơi vào đó

    def cancel_key_capture(self):
        """Đang chờ nhấn phím thì thôi. Trả True nếu vừa hủy (Esc lúc đó không đóng bảng)."""
        if self._capturing is None:
            return False
        self._capturing = None
        self._refresh_keys()
        return True

    def _on_key_captured(self, event):
        action = self._capturing
        if action is None or event.keysym in MODIFIER_KEYSYMS or event.keysym == "Escape":
            return None
        key = shortcuts.from_event(event.keysym, event.state)
        error = shortcuts.check(self.app.config, action, key)
        if error:
            self._key_status(error, "danger")
            return "break"
        shortcuts.assign(self.app.config, action, key)
        self._capturing = None
        self._apply_keys()
        if action in shortcuts.GLOBAL_ACTIONS and not self.app.hotkey_mgr.registered:
            self._key_status(f"Đã lưu, nhưng phím {key} đang bị app khác chiếm nên chưa dùng được. Hãy chọn phím khác.",
                             "warn")
        else:
            self._key_status("Đã lưu, dùng được ngay.", "success")
        return "break"

    def _reset_keys(self):
        shortcuts.reset(self.app.config)
        self._capturing = None
        self._apply_keys()
        mgr = self.app.hotkey_mgr
        if mgr.key and not mgr.registered:
            # Phím toàn hệ thống mặc định (vd F8) có thể đang bị app khác giữ → báo như lúc tự chọn phím
            self._key_status(f"Đã đưa mọi phím về mặc định, nhưng phím {mgr.key} đang bị app khác chiếm nên chưa dùng "
                             f"được. Hãy chọn phím khác cho mục này.", "warn")
        else:
            self._key_status("Đã đưa mọi phím về mặc định.", "success")

    def _apply_keys(self):
        self.app.save_config()
        self.app.apply_shortcuts()
        self._refresh_keys()
        self._drop_page("help")      # bảng phím ở trang Hướng dẫn dựng lại theo phím mới
