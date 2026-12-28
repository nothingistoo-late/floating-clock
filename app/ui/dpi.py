"""
Màn hình phóng to (125%, 150%...): cho chữ & nút sắc nét thay vì để Windows phóng ảnh cả cửa sổ lên (nhòe).

- enable()     : gọi TRƯỚC khi tạo tk.Tk(), báo Windows là app tự lo việc phóng to.
- setup(root)  : đo tỉ lệ màn hình. Font tính theo point nên Tk tự phóng; còn khoảng cách tính theo pixel thì:
    + padx / pady / ipadx / ipady / wraplength / minsize: tự nhân tỉ lệ (xem _install_spacing_hook)
    + kích thước tự vẽ trên Canvas, bề rộng cửa sổ...: code gọi px(n)
- Quy ước: hằng số kích thước trong code luôn viết theo màn hình 100%.

Màn hình 100% thì px(n) == n và không cài gì thêm.
Thử giao diện ở tỉ lệ khác mà không đổi cài đặt Windows: đặt biến môi trường FLOATING_CLOCK_UI_SCALE=1.5
"""
import ctypes
import os
import tkinter as tk

SCALE_ENV = "FLOATING_CLOCK_UI_SCALE"
MIN_SCALE, MAX_SCALE = 1.0, 4.0
BASE_DPI = 96.0
PROCESS_SYSTEM_DPI_AWARE = 1
SPACING_OPTIONS = frozenset(("padx", "pady", "ipadx", "ipady", "wraplength", "minsize"))

_state = {"scale": 1.0, "hooked": False}


def enable():
    """
    Khai báo System DPI aware (kéo sang màn hình phụ có tỉ lệ khác thì Windows tự phóng cho khớp).
    Trả False nếu Windows không cho (vd đã khai báo từ trước trong manifest).
    """
    try:
        return ctypes.windll.shcore.SetProcessDpiAwareness(PROCESS_SYSTEM_DPI_AWARE) == 0
    except (AttributeError, OSError):
        try:
            return bool(ctypes.windll.user32.SetProcessDPIAware())   # Windows 7 / 8
        except (AttributeError, OSError):
            return False


def _forced_scale():
    try:
        return float(os.environ[SCALE_ENV])
    except (KeyError, ValueError):
        return None


def setup(root):
    """Đo tỉ lệ phóng của màn hình (gọi 1 lần, ngay sau khi tạo cửa sổ gốc)."""
    forced = _forced_scale()
    if forced:
        root.tk.call("tk", "scaling", forced * BASE_DPI / 72.0)
    set_scale(forced or root.winfo_fpixels("1i") / BASE_DPI)


def set_scale(value):
    _state["scale"] = max(MIN_SCALE, min(MAX_SCALE, float(value)))
    if _state["scale"] != 1.0:
        _install_spacing_hook()


def scale():
    return _state["scale"]


def px(value):
    """Pixel theo màn hình 100% → pixel thật. Số dương không bao giờ bị làm tròn về 0."""
    if not value:
        return value
    out = int(round(value * _state["scale"]))
    return out or (1 if value > 0 else -1)


def unpx(value):
    """Pixel thật → pixel theo màn hình 100% (để lưu vào config, không phụ thuộc màn hình)."""
    return int(round(value / _state["scale"]))


def _scale_spacing(value):
    if isinstance(value, (tuple, list)):
        return tuple(_scale_spacing(v) for v in value)
    return px(value) if isinstance(value, (int, float)) else value


def _install_spacing_hook():
    """
    Mọi widget & pack / grid của tkinter đều đổi tham số qua Misc._options → nhân tỉ lệ cho các tham số
    khoảng cách ngay tại đó, khỏi phải bọc px(...) ở hàng trăm chỗ padx / pady trong các hộp thoại.
    """
    if _state["hooked"]:
        return
    _state["hooked"] = True
    original = tk.Misc._options

    def _options(self, cnf, kw=None):
        merged = tk._cnfmerge((cnf, kw)) if kw else tk._cnfmerge(cnf)
        scaled = {k: _scale_spacing(v) if k in SPACING_OPTIONS else v for k, v in (merged or {}).items()}
        return original(self, scaled)

    tk.Misc._options = _options
