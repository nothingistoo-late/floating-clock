"""
Quản lý các bảng / hộp thoại của đồng hồ:
- Mỗi loại bảng chỉ mở 1 cái: đang mở rồi thì đưa lên trên.
- Xếp chồng: mở bảng mới thì bảng cũ & đồng hồ tạm ẩn; đóng bảng (nút X) thì bảng trước hiện lại,
  hết bảng thì đồng hồ hiện lại. Tắt được ở Bảng điều khiển → Giao diện.
- Đóng hộp thoại xong luôn kéo đồng hồ hiện lại (lỗi Tk: cửa sổ không viền hay biến mất sau khi đóng cửa sổ con).
"""
import tkinter as tk
from tkinter import messagebox

from app.core.logger import log_exception_throttled


def is_alive(dialog):
    try:
        return dialog is not None and bool(dialog.winfo_exists())
    except tk.TclError:
        return False


class DialogManager:
    def __init__(self, app):
        self.app = app
        self.root = app.root
        self._single = {}         # loại bảng → cửa sổ đang mở
        self._tracked = set()     # mọi bảng đang mở (kể cả bảng tự bật lên)
        self._stack = []          # thứ tự các bảng người dùng tự mở, cuối danh sách = trên cùng
        self._stashed = set()     # bảng đang tạm cất

    # ---------------- Mở / đóng ----------------
    def get(self, key):
        """Bảng loại `key` đang mở, không có → None."""
        dialog = self._single.get(key)
        return dialog if is_alive(dialog) else None

    def open(self, key, factory, stack=True):
        """Mở bảng loại `key` (đang mở rồi thì đưa lên trên). Trả về cửa sổ."""
        dialog = self.get(key)
        if dialog is not None:
            self.show(dialog)
            return dialog
        dialog = factory()
        self._single[key] = dialog
        self.track(dialog, stack)
        return dialog

    def after_close(self, *callbacks):
        """Hàm gắn vào nút của hộp thoại: chạy các callback rồi kéo đồng hồ hiện lại."""
        def _runner(*_args):
            for callback in callbacks:
                try:
                    callback()
                except Exception:
                    log_exception_throttled(source="DialogCallback")
            self._restore_clock_soon()
        return _runner

    def message(self, kind, title, text):
        """messagebox (kind: showinfo / showwarning / showerror) rồi luôn kéo đồng hồ hiện lại."""
        try:
            return getattr(messagebox, kind)(title, text, parent=self.root)
        finally:
            self._restore_clock_soon()

    def _restore_clock_soon(self):
        if not self.app.closing:
            self.root.after(50, self.app.window.ensure_visible)

    # ---------------- Xếp chồng ----------------
    def stacking_enabled(self):
        return bool(self.app.config.get("hide_clock_with_dialogs", True))

    def track(self, dialog, stack=True):
        """
        Ghi nhận 1 bảng vừa mở.
        stack=True (bảng người dùng tự mở): bảng đang ở trên cùng tạm cất đi, đóng bảng mới thì hiện lại.
        stack=False (bảng tự bật lên: nhắc uống nước, cập nhật...): không cất bảng đang dùng.
        """
        self._tracked.add(dialog)
        if stack:
            previous = self._top()
            self._stack.append(dialog)
            if previous is not None and previous is not dialog and self.stacking_enabled():
                self._stash(previous)

        # add="+": giữ nguyên các <Destroy> riêng của hộp thoại (hủy đăng ký theme, đóng hộp con...)
        def when_self(action):
            return lambda e: action() if e.widget is dialog else None
        for sequence in ("<Map>", "<Unmap>"):
            dialog.bind(sequence, when_self(self.refresh), add="+")
        dialog.bind("<Destroy>", when_self(lambda: self._on_closed(dialog)), add="+")
        self.refresh()

    def show(self, dialog):
        """
        Mở lại 1 bảng đang có sẵn: đưa nó lên đầu chồng, bảng đang ở trên cùng tạm cất.
        Bảng đã bị cất / thu nhỏ cũng hiện ra được (lift() thường không làm được việc này).
        """
        top = self._top()
        if dialog in self._stack and top is not dialog:
            self._stack.remove(dialog)
            self._stack.append(dialog)
            if top is not None and self.stacking_enabled():
                self._stash(top)
        self._unstash(dialog)
        self.refresh()

    def _top(self):
        self._stack[:] = [d for d in self._stack if is_alive(d)]
        return self._stack[-1] if self._stack else None

    def _stash(self, dialog):
        """Tạm cất 1 bảng (withdraw nên không xuất hiện ở taskbar), nhớ lại để hiện ra sau."""
        try:
            if dialog.state() == "normal":
                dialog.withdraw()
                self._stashed.add(dialog)
        except tk.TclError:
            pass

    def _unstash(self, dialog, focus=True):
        self._stashed.discard(dialog)
        try:
            if dialog.state() != "normal":
                dialog.deiconify()
            dialog.lift()
            if focus:
                dialog.focus_force()
        except tk.TclError:
            pass

    def _on_closed(self, dialog):
        """Đóng 1 bảng: nếu nó đang trên cùng thì hiện lại bảng ngay trước đó."""
        was_stashed = dialog in self._stashed
        self._tracked.discard(dialog)
        self._stashed.discard(dialog)
        was_top = bool(self._stack) and self._stack[-1] is dialog
        if dialog in self._stack:
            self._stack.remove(dialog)
        if self.app.closing:
            return
        if was_top and not was_stashed:
            previous = self._top()
            if previous in self._stashed:
                self._unstash(previous)
        self._restore_clock_soon()
        self.root.after(60, self.refresh)

    def _any_showing(self):
        """Còn bảng nào đang hiện trên màn hình không (bảng thu nhỏ / đang cất / đã đóng thì không tính)."""
        self._tracked = {d for d in self._tracked if is_alive(d)}
        return any(d.state() == "normal" and d.winfo_viewable() for d in self._tracked)

    def refresh(self):
        """Ẩn / hiện đồng hồ theo các bảng đang mở."""
        if self.app.closing:
            return
        stacking = self.stacking_enabled()
        if not stacking:
            for dialog in list(self._stashed):
                if is_alive(dialog):
                    self._unstash(dialog, focus=False)
            self._stashed.clear()
        self.app.window.set_hidden_for_dialog(stacking and self._any_showing())
