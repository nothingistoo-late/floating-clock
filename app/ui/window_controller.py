"""
Cửa sổ đồng hồ ở mức "khung": vị trí & kéo thả, độ trong suốt & tự làm mờ, xuyên chuột, tàng hình khi
chia sẻ màn hình, luôn trên cùng, và chống "tự biến mất".

Đồng hồ không có nút taskbar nên mọi chỗ ẩn / hiện đều phải đi qua đây để không bị kẹt ở trạng thái vô hình.
"""
import time
import tkinter as tk

from app.core.logger import log_exception_throttled
from app.core.screen_privacy import set_hidden_from_capture, supports_hide_from_capture
from app.core.win32_utils import (
    force_topmost,
    get_virtual_screen_rect,
    hide_from_taskbar,
    is_click_through_active,
    is_popup_menu_open,
    is_window_visible_win32,
    raise_topmost_noactivate,
    set_click_through,
)
from app.messages import CAPTURE_TEXTS
from app.ui import dpi
from app.ui.dpi import px

FRAME_EXTRA_W, FRAME_EXTRA_H = 12, 4       # chừa thêm quanh khung nội dung
MIN_ALPHA = 0.15                           # mờ nhất vẫn còn nhìn thấy
DIM_FLOOR, DIM_RATIO = 0.40, 0.40          # tự làm mờ: còn 40% độ đậm, không dưới 40%


class WindowController:
    AUTOHIDE_POLL_SEC = 0.3
    F8_DEBOUNCE_SEC = 0.25                 # giữ / nhấn dồn phím không đảo trạng thái 2 lần liên tiếp

    def __init__(self, app):
        self.app = app
        self.root = app.root
        self.config = app.config
        self.hidden_for_video = False
        self.hidden_for_dialog = False
        self.drag_moved = False
        self._drag_offset = (0, 0)
        self._menu = None
        self._menu_open = False
        self._menu_generation = 0
        self._autohide_after = None
        self._last_autohide_poll = 0.0
        self._last_click_through_toggle = 0.0
        self._warned_hotkey_missing = False

    # ---------------- Dựng cửa sổ ----------------
    def setup(self):
        # Tool window: không nút taskbar và không vào Alt+Tab. Đặt trước overrideredirect để Tk tạo khung đúng kiểu
        self.root.attributes("-toolwindow", True)
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", self._full_opacity())
        # Tự làm mờ và Xuyên chuột loại trừ nhau
        if self.config.get("click_through", False):
            self.config["auto_hide"] = False
        self._migrate_position()

    def _migrate_position(self):
        """Bản ≤ v3.2 để Windows phóng ảnh nên tọa độ lưu theo màn hình 100% → đổi sang pixel thật (1 lần)."""
        if not self.config.get("pos_physical") and self.config.get("x") is not None:
            for key in ("x", "y"):
                self.config[key] = int(self.config.get(key, 0) * dpi.scale())
        self.config["pos_physical"] = True

    def on_mapped(self):
        """Sau deiconify (Tk ghi đè style Win32 lúc map cửa sổ): ẩn taskbar, gắn lại xuyên chuột / tàng hình."""
        hide_from_taskbar(self.root)
        if self.config.get("click_through", False):
            self.apply_click_through(True)
        self.apply_capture_privacy()

    # ---------------- Kích thước & vị trí ----------------
    def _wanted_size(self):
        self.root.update_idletasks()
        frame = self.app.view.frame
        return frame.winfo_reqwidth() + px(FRAME_EXTRA_W), frame.winfo_reqheight() + px(FRAME_EXTRA_H)

    def place_initial(self):
        w, h = self._wanted_size()
        x, y = self.config.get("x"), self.config.get("y", 10)
        if x is None:
            x, y = (self.root.winfo_screenwidth() - w) // 2, px(y)
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        # Config cũ có thể lưu tọa độ màn hình đã tháo → kéo vào desktop ảo
        self.root.after(100, self._clamp_on_screen)

    def fit(self):
        """Co giãn cửa sổ theo nội dung, giữ nguyên góc trên trái."""
        w, h = self._wanted_size()
        # CHỈ gọi geometry khi kích thước thực sự đổi, tránh DWM vẽ lại liên tục gây giật
        if (w, h) != (self.root.winfo_width(), self.root.winfo_height()):
            self.root.geometry(f"{w}x{h}+{self.root.winfo_x()}+{self.root.winfo_y()}")

    def move_to(self, corner):
        """corner: "top_center" | "top_right" | "top_left" | "bottom_center"."""
        w, h = self._wanted_size()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        x = {"top_left": px(20), "top_right": sw - w - px(20)}.get(corner, (sw - w) // 2)
        y = sh - h - px(50) if corner == "bottom_center" else px(10)
        self.root.geometry(f"{w}x{h}+{x}+{y}")
        self.root.update_idletasks()
        self.app.save_config()

    def _clamp_on_screen(self):
        """Đồng hồ nằm hoàn toàn ngoài desktop ảo (tháo màn hình / đổi độ phân giải) thì kéo lại vào."""
        margin = px(24)
        w, h = self._wanted_size()
        x, y = self.root.winfo_x(), self.root.winfo_y()
        vx, vy, vw, vh = get_virtual_screen_rect()
        if vw <= 0 or vh <= 0:
            return False
        if vx + margin - w <= x <= vx + vw - margin and vy + margin - h <= y <= vy + vh - margin:
            return False
        new_x = max(vx + margin, min(x, vx + vw - w - margin))
        new_y = max(vy + margin, min(y, vy + vh - h - margin))
        self.root.geometry(f"{w}x{h}+{new_x}+{new_y}")
        self.root.update_idletasks()
        return True

    # ---------------- Kéo thả ----------------
    def start_drag(self, event):
        self.drag_moved = False
        self._drag_offset = (event.x_root - self.root.winfo_x(), event.y_root - self.root.winfo_y())
        return "break"

    def do_drag(self, event):
        if not self.config.get("locked", False):
            self.drag_moved = True
            dx, dy = self._drag_offset
            self.root.geometry(f"+{event.x_root - dx}+{event.y_root - dy}")
        return "break"

    def stop_drag(self, _event=None):
        """Trả True nếu vừa kéo thật (không phải chỉ bấm). Chỉ lưu config khi vị trí đổi."""
        moved, self.drag_moved = self.drag_moved, False
        if moved:
            self.app.save_config()
        return moved

    # ---------------- Độ trong suốt & tự làm mờ ----------------
    def _full_opacity(self):
        try:
            opacity = float(self.config.get("opacity", 0.90))
        except (TypeError, ValueError):
            opacity = 0.90
        return max(MIN_ALPHA, min(1.0, opacity))

    def set_alpha(self, alpha):
        # Đang xem video / đang mở bảng: mọi nơi muốn chỉnh alpha (tự làm mờ, đổi độ trong...) đều giữ tàng hình
        hidden = self.hidden_for_video or self.hidden_for_dialog
        target = 0.0 if hidden else max(MIN_ALPHA, min(1.0, float(alpha)))
        if abs(float(self.root.attributes("-alpha")) - target) >= 0.02:   # không gọi lặp vô ích (gây giật)
            self.root.attributes("-alpha", target)

    def set_opacity(self, opacity):
        self.config["opacity"] = opacity
        self.set_alpha(opacity)
        self.app.save_config()

    def pointer_over_clock(self):
        x, y = self.root.winfo_pointerxy()
        left, top = self.root.winfo_rootx(), self.root.winfo_rooty()
        w, h = self.root.winfo_width(), self.root.winfo_height()
        return w > 1 and h > 1 and left <= x < left + w and top <= y < top + h

    def sync_alpha(self):
        """Đặt độ đậm theo vị trí chuột (tự làm mờ đang bật) hoặc về đúng độ đậm đã chọn."""
        self._autohide_after = None
        full = self._full_opacity()
        if not self.config.get("auto_hide", False):
            self.set_alpha(full)
        elif not self.menu_is_open():
            self.set_alpha(full if self.pointer_over_clock() else max(DIM_FLOOR, full * DIM_RATIO))

    def poll_autohide(self):
        """Gọi mỗi vòng lặp chính. Dò vị trí chuột là nguồn chính, <Enter>/<Leave> chỉ giúp phản ứng nhanh hơn."""
        if self.config.get("auto_hide", False) and time.monotonic() - self._last_autohide_poll >= self.AUTOHIDE_POLL_SEC:
            self._last_autohide_poll = time.monotonic()
            self.sync_alpha()

    def _cancel_autohide_timer(self):
        if self._autohide_after is not None:
            self.root.after_cancel(self._autohide_after)
            self._autohide_after = None

    def on_mouse_enter(self, _event):
        if self.config.get("auto_hide", False) and not self.menu_is_open():
            self._cancel_autohide_timer()
            self.set_alpha(self._full_opacity())

    def on_mouse_leave(self, _event):
        # Hoãn rồi đo lại: chỉ làm mờ khi chuột đã ra ngoài cả khung đồng hồ, không phải chỉ sang widget bên cạnh
        if self.config.get("auto_hide", False) and not self.menu_is_open():
            self._cancel_autohide_timer()
            self._autohide_after = self.root.after(60, self.sync_alpha)

    def set_autohide(self, enabled):
        self.config["auto_hide"] = bool(enabled)
        if enabled and self.config.get("click_through", False):
            self.config["click_through"] = False
            self.apply_click_through(False)
        self.app.save_config()
        self._cancel_autohide_timer()
        # Đợi menu đóng hẳn rồi mới áp
        self.root.after(200, self._apply_autohide)

    def _apply_autohide(self):
        self._forget_menu()
        self.sync_alpha()

    # ---------------- Menu chuột phải ----------------
    def popup_menu(self, menu, x, y):
        """
        Mở menu đúng chỗ bấm chuột (Windows tự lật menu khi sát mép màn hình). Lúc menu mở thì không ép
        đồng hồ lên trên cùng, kẻo đè lên menu.
        """
        self.close_menu()
        self._menu, self._menu_open = menu, True
        self._menu_generation += 1
        generation = self._menu_generation

        def dismissed():
            if self._menu_generation == generation:      # chưa mở menu khác trong lúc chờ
                self._forget_menu()
                self.root.after(80, self.sync_alpha)

        menu.bind("<Unmap>", lambda e: self.root.after(50, dismissed))
        try:
            menu.tk_popup(int(x), int(y))
        finally:
            menu.grab_release()
        # Trên Windows tk_popup chờ tới khi menu đóng mới trả về (không có <Unmap>) → gỡ cờ tại đây
        if not is_popup_menu_open():
            self.root.after(50, dismissed)

    def close_menu(self):
        menu = self._menu
        self._forget_menu()
        if menu is not None:
            try:
                menu.unpost()
            except tk.TclError:
                pass

    def _forget_menu(self):
        self._menu, self._menu_open = None, False

    def menu_is_open(self):
        """
        Menu còn mở thật không. Tự gỡ cờ bị kẹt: kẹt thì tự làm mờ ngừng chạy và đồng hồ không được khôi phục.
        Menu trên Windows là menu gốc của hệ điều hành, Tk báo "không mapped" cả khi đang hiện → hỏi thẳng Windows.
        """
        if self._menu_open and not is_popup_menu_open():
            self._forget_menu()
        return self._menu_open

    # ---------------- Tạm ẩn khi có video / bảng ----------------
    def hide_for_video(self):
        """Video YouTube đang hiện → đồng hồ tàng hình hẳn (tránh hai lớp chồng nhau gây nhiễu)."""
        self.hidden_for_video = True
        self.set_alpha(0.0)

    def restore_after_video(self):
        if self.hidden_for_video:
            self.hidden_for_video = False
            self.sync_alpha()
            self.root.attributes("-topmost", True)
            self._raise_dialogs_above()

    def set_hidden_for_dialog(self, hidden):
        if hidden == self.hidden_for_dialog:
            return
        self.hidden_for_dialog = hidden
        if hidden:
            self.app.mascot.close_bubble()
            self.set_alpha(0.0)
        else:
            self.set_alpha(self._full_opacity())
            self.ensure_visible(restore_alpha=True)

    # ---------------- Chống "tự biến mất" ----------------
    def force_show(self):
        """
        Bắt đồng hồ hiện lại bằng mọi giá (người dùng mở app lần nữa / bấm biểu tượng khay vì không thấy đồng hồ):
        gỡ hết các cờ tàng hình, cất popup video, trả độ đậm & topmost. Các bảng đang mở vẫn giữ nguyên.
        """
        if self.app.closing:
            return
        self.app.youtube.hide_if_shown()
        self.hidden_for_video = self.hidden_for_dialog = False
        self._forget_menu()
        if self.root.state() != "normal":
            self.root.deiconify()
        self.set_alpha(self._full_opacity())
        self.ensure_visible(restore_alpha=True)
        force_topmost(self.root)

    def _raise_dialogs_above(self):
        """
        Đưa các cửa sổ con topmost đang hiện lên TRÊN đồng hồ: Windows xếp cửa sổ topmost theo thứ tự ai gọi sau
        nằm trên, nên mỗi lần đồng hồ tự ép topmost là nó đè lên hộp thoại.
        `wm stackorder` (dưới → trên) giữ nguyên thứ tự giữa các hộp thoại; không cướp focus bàn phím.
        """
        # splitlist trả về Tcl object (không phải str) → ép str để so sánh / nametowidget được
        for name in map(str, self.root.tk.splitlist(self.root.tk.call("wm", "stackorder", "."))):
            if name == ".":
                continue
            try:
                win = self.root.nametowidget(name)
                if win.winfo_viewable() and int(win.attributes("-topmost")):
                    raise_topmost_noactivate(win)
            except (KeyError, tk.TclError):
                pass     # cửa sổ vừa đóng, hoặc không phải do tkinter tạo

    def ensure_visible(self, restore_alpha=False):
        """
        Khôi phục đồng hồ khi bị withdraw sau hộp thoại, mất topmost sau sleep / fullscreen, alpha về 0,
        hoặc tọa độ lệch khỏi mọi màn hình.
        """
        # Đang mở menu, xem video hoặc mở bảng: đồng hồ cố ý nằm dưới / tàng hình → để yên
        if self.app.closing or self.menu_is_open() or self.hidden_for_video or self.hidden_for_dialog:
            return
        try:
            remap = (self.root.state() == "withdrawn" or not self.root.winfo_viewable()
                     or not is_window_visible_win32(self.root))
            if remap:
                self.root.deiconify()
                hide_from_taskbar(self.root)
            if self.root.winfo_width() < 20 or self.root.winfo_height() < 10:
                self.fit()      # kích thước đổ sập về 1px (hiếm, sau lỗi layout)
            if self._clamp_on_screen():
                self.app.save_config()

            self.root.attributes("-topmost", True)
            if remap:
                force_topmost(self.root)
            self._raise_dialogs_above()
            if restore_alpha or float(self.root.attributes("-alpha")) <= 0.05:
                self.sync_alpha()
        except tk.TclError:
            log_exception_throttled(source="EnsureVisible")

    # ---------------- Xuyên chuột ----------------
    def on_hotkey(self):
        if time.monotonic() - self._last_click_through_toggle >= self.F8_DEBOUNCE_SEC:
            self.toggle_click_through()

    def toggle_click_through(self):
        self._last_click_through_toggle = time.monotonic()
        want = not self.config.get("click_through", False)
        self.config["click_through"] = want
        if want and self.config.get("auto_hide", False):
            self.config["auto_hide"] = False
        if not self.apply_click_through(want):
            # Win32 không áp được → trả config về như cũ để menu không nói dối
            self.config["click_through"] = not want
            self.apply_click_through(not want)
        elif want:
            # Đợi luồng phím tắt đăng ký xong rồi mới cảnh báo
            self.root.after(400, self._warn_if_hotkey_missing)
        self.app.save_config()

    def apply_click_through(self, enable):
        hwnd = self.root.winfo_id()
        ok = set_click_through(hwnd, enable)
        self.set_alpha(self._full_opacity())
        self.app.mascot.update_sprite(force=True)
        return ok or bool(enable) == is_click_through_active(hwnd)

    def _warn_if_hotkey_missing(self):
        """Đang xuyên chuột mà phím tắt bị app khác chiếm → chỉ cho người dùng cách tắt khác (nhắc 1 lần)."""
        if (self._warned_hotkey_missing or self.app.hotkey_mgr.registered
                or not self.config.get("click_through", False)):
            return
        self._warned_hotkey_missing = True
        self.app.dialogs.message(
            "showwarning", "Xuyên chuột",
            f"Đã bật xuyên chuột nhưng phím {self.app.hotkey_mgr.key} đang bị app khác chiếm.\n"
            "Muốn tắt lại: bấm phải vào biểu tượng Floating Clock ở khay hệ thống (cạnh đồng hồ Windows) "
            "rồi bỏ chọn Xuyên chuột.",
        )

    # ---------------- Tàng hình khi chia sẻ màn hình (Pro) ----------------
    def capture_privacy_active(self):
        return bool(self.config.get("hide_from_capture", False) and self.app.license.is_pro)

    def apply_capture_privacy(self, window=None):
        """
        Áp tàng hình (hoặc bỏ) cho đồng hồ + các cửa sổ nổi đi kèm (bong bóng thoại, popup YouTube).
        window: chỉ áp cho 1 cửa sổ vừa tạo. Trả về True nếu đồng hồ chính áp được.
        """
        enable = self.capture_privacy_active()
        if window is not None:
            return set_hidden_from_capture(window, True) if enable else True
        if not enable and not supports_hide_from_capture():
            return True
        ok = set_hidden_from_capture(self.root, enable)
        for extra in (self.app.mascot.bubble, self.app.youtube.win):
            if extra is not None and extra.winfo_exists():
                set_hidden_from_capture(extra, enable)
        return ok

    def toggle_hide_from_capture(self):
        name = CAPTURE_TEXTS["menu"]
        if not self.app.license.is_pro:
            self.app.open_pro_dialog(name)
            return
        if not supports_hide_from_capture():
            self.app.dialogs.message("showwarning", name, CAPTURE_TEXTS["unsupported"])
            return
        want = not self.config.get("hide_from_capture", False)
        self.config["hide_from_capture"] = want
        if not self.apply_capture_privacy() and want:
            self.config["hide_from_capture"] = False
            self.app.dialogs.message("showwarning", name, CAPTURE_TEXTS["failed"])
        elif want:
            self.app.mascot.say(CAPTURE_TEXTS["on_toast"])
        self.app.save_config()
