"""
Theme — bộ quy chuẩn giao diện dùng chung (màu, font, khoảng cách, khung cửa sổ).

- 2 chế độ: "light" (Sáng mềm, mặc định) và "dark" (Than chì), lưu ở config["ui_theme"].
- Màu lấy theo TÊN vai trò (bg, surface, text, accent...) thay vì mã hex rải rác trong từng file.
- Đổi chế độ: theme.toggle() → báo cho mọi cửa sổ đã subscribe() để tự vẽ lại.
- apply_window_chrome(): thanh tiêu đề sáng/tối + bo góc cửa sổ (DWM của Windows 11;
  Windows 10 vẫn đổi được màu thanh tiêu đề, góc giữ vuông).
"""
import ctypes
import glob
import os
import tkinter as tk
import tkinter.font as tkfont
from ctypes import wintypes
from tkinter import ttk

from app.config import BUNDLE_DIR
from app.core.logger import log_exception_throttled
from app.ui.dpi import px

LIGHT = "light"
DARK = "dark"

PALETTES = {
    LIGHT: {
        "bg": "#F2F3F6",          # nền cửa sổ
        "surface": "#FFFFFF",     # thẻ / hộp thoại
        "surface2": "#F6F7F9",    # ô nhập, ô phụ bên trong thẻ
        "border": "#E1E4EA",
        "border_strong": "#C9CED8",
        "text": "#1D2430",        # chữ chính
        "text2": "#566072",       # chữ phụ
        "text3": "#98A1B0",       # chữ mờ / nhãn
        "accent": "#3B6FE0",
        "accent_hover": "#2F5FCC",
        "on_accent": "#FFFFFF",
        "success": "#1E9E6A",
        "warn": "#C98A12",
        "danger": "#D64545",
        "extra": "#7A5AF8",
    },
    DARK: {
        "bg": "#1C1D20",
        "surface": "#25262A",
        "surface2": "#2E3034",
        "border": "#3A3C41",
        "border_strong": "#4A4D53",
        "text": "#F1F2F4",
        "text2": "#B3B7BF",
        "text3": "#7D828C",
        "accent": "#6B9BF2",
        "accent_hover": "#82ABF5",
        "on_accent": "#0E1626",
        "success": "#4CC38A",
        "warn": "#E8B54A",
        "danger": "#F07171",
        "extra": "#A08CFF",
    },
}

# Khoảng cách chuẩn (px)
SPACE_XS, SPACE_S, SPACE_M, SPACE_L, SPACE_XL = 4, 8, 12, 16, 24
RADIUS_S, RADIUS_M, RADIUS_L = 8, 10, 16

_state = {"config": None, "save": None, "listeners": {}, "next_id": 1, "fonts": None, "root": None}


# ---------------- Chế độ sáng / tối ----------------
def init(config, save_callback=None, root=None):
    """Gắn theme với config của app (gọi 1 lần lúc khởi động)."""
    _state["config"] = config
    _state["save"] = save_callback
    _state["root"] = root
    if config.get("ui_theme") not in PALETTES:
        config["ui_theme"] = LIGHT
    if root is not None:
        apply_ttk_styles(root)


def mode():
    cfg = _state["config"]
    m = cfg.get("ui_theme", LIGHT) if cfg is not None else LIGHT
    return m if m in PALETTES else LIGHT


def is_dark():
    return mode() == DARK


def palette():
    """Bảng màu của chế độ hiện tại (dict tên vai trò → mã màu)."""
    return PALETTES[mode()]


def set_mode(new_mode):
    if new_mode not in PALETTES or new_mode == mode():
        return
    if _state["config"] is not None:
        _state["config"]["ui_theme"] = new_mode
        if _state["save"]:
            _state["save"]()
    refresh()


def refresh():
    """Cho mọi cửa sổ đang mở vẽ lại theo giao diện hiện tại (vừa đổi Sáng / Tối, vừa nhập cài đặt)."""
    if _state["root"] is not None:
        apply_ttk_styles(_state["root"])
    for callback in list(_state["listeners"].values()):
        try:
            callback()
        except Exception:
            log_exception_throttled(source="ThemeChange")


def toggle():
    set_mode(LIGHT if is_dark() else DARK)


def subscribe(callback):
    """Đăng ký hàm vẽ lại khi đổi chế độ. Trả token để unsubscribe."""
    token = _state["next_id"]
    _state["next_id"] += 1
    _state["listeners"][token] = callback
    return token


def unsubscribe(token):
    _state["listeners"].pop(token, None)


# ---------------- Màu ----------------
def blend(fg, bg, alpha):
    """Trộn màu fg lên bg với độ đậm alpha (0..1) — giả lập nền trong suốt nhẹ (Tk không có alpha màu)."""
    f = [int(fg[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(bg[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(b[i] + (f[i] - b[i]) * alpha):02X}" for i in range(3))


def tint(role, alpha=0.16, on="surface"):
    """Nền nhạt của một màu trạng thái (vd: tint('danger') cho ô ngày nghỉ)."""
    p = palette()
    return blend(p[role], p[on], alpha)


def time_colors():
    """
    Màu số giờ theo thời gian còn lại (chế độ Màu động) — đọc rõ trên cả nền sáng lẫn tối.
    :return: list (ngưỡng_giờ, màu) theo thứ tự giảm dần; dưới mọi ngưỡng dùng màu chữ chính.
    """
    if is_dark():
        return [(6.0, "#F07171"), (3.0, "#F29A55"), (2.0, "#E8B54A"), (1.0, "#4CC38A")]
    return [(6.0, "#D64545"), (3.0, "#D9692B"), (2.0, "#B7800F"), (1.0, "#1E9E6A")]


# ---------------- ttk (combobox, bảng, thanh cuộn, thanh tiến độ) ----------------
def apply_ttk_styles(widget):
    """Tô ttk theo chế độ hiện tại. ttk tự vẽ lại khi style đổi → không cần dựng lại cửa sổ."""
    try:
        p = palette()
        st = ttk.Style(widget)
        st.theme_use("clam")
        f_text = font(widget, 10)
        st.configure(".", background=p["surface"], foreground=p["text"], font=f_text,
                     bordercolor=p["border"], lightcolor=p["surface"], darkcolor=p["surface"],
                     troughcolor=p["surface2"], focuscolor=p["accent"])
        # Combobox
        st.configure("TCombobox", fieldbackground=p["surface2"], background=p["surface2"], foreground=p["text"],
                     arrowcolor=p["text2"], bordercolor=p["border"], lightcolor=p["surface2"], darkcolor=p["surface2"],
                     padding=(px(8), px(5)))
        st.map("TCombobox",
               fieldbackground=[("readonly", p["surface2"])],
               foreground=[("readonly", p["text"])],
               bordercolor=[("focus", p["accent"]), ("hover", p["border_strong"])],
               arrowcolor=[("hover", p["accent"])])
        widget.option_add("*TCombobox*Listbox.background", p["surface"])
        widget.option_add("*TCombobox*Listbox.foreground", p["text"])
        widget.option_add("*TCombobox*Listbox.selectBackground", p["accent"])
        widget.option_add("*TCombobox*Listbox.selectForeground", p["on_accent"])
        widget.option_add("*TCombobox*Listbox.font", f_text)
        # Bảng (Treeview)
        st.configure("Treeview", background=p["surface"], fieldbackground=p["surface"], foreground=p["text"],
                     rowheight=px(30), bordercolor=p["border"], borderwidth=0, font=f_text)
        st.map("Treeview", background=[("selected", tint("accent", 0.18))], foreground=[("selected", p["text"])])
        st.configure("Treeview.Heading", background=p["surface2"], foreground=p["text2"], relief="flat",
                     font=font(widget, 9, "bold"), bordercolor=p["border"], padding=(px(8), px(6)))
        st.map("Treeview.Heading", background=[("active", p["surface2"])])
        # Thanh cuộn mảnh
        for orient in ("Vertical", "Horizontal"):
            st.configure(f"{orient}.TScrollbar", background=p["border"], troughcolor=p["surface"],
                         bordercolor=p["surface"], lightcolor=p["border"], darkcolor=p["border"],
                         arrowcolor=p["text3"], gripcount=0, arrowsize=px(10))
            st.map(f"{orient}.TScrollbar", background=[("active", p["border_strong"])])
        # Thanh tiến độ
        st.configure("Horizontal.TProgressbar", background=p["accent"], troughcolor=p["surface2"],
                     bordercolor=p["surface2"], lightcolor=p["accent"], darkcolor=p["accent"], thickness=px(6))
    except Exception:
        log_exception_throttled(source="TtkStyles")


# ---------------- Font ----------------
# Be Vietnam Pro (giấy phép OFL, gói kèm ở app/assets/fonts) — thiết kế riêng cho tiếng Việt.
# Nạp kiểu FR_PRIVATE: chỉ app này thấy, không cài vào Windows của người dùng.
UI_FAMILY = "Be Vietnam Pro"
_FR_PRIVATE = 0x10
_fonts_loaded = {"done": False}


def load_bundled_fonts():
    """Nạp các file .ttf trong app/assets/fonts (gọi nhiều lần không sao)."""
    if _fonts_loaded["done"]:
        return
    _fonts_loaded["done"] = True
    try:
        font_dir = os.path.join(BUNDLE_DIR, "app", "assets", "fonts")
        for path in glob.glob(os.path.join(font_dir, "*.ttf")):
            ctypes.windll.gdi32.AddFontResourceExW(path, _FR_PRIVATE, 0)
    except Exception:
        log_exception_throttled(source="BundledFonts")


def _resolve_fonts(widget):
    load_bundled_fonts()
    try:
        families = set(tkfont.families(widget))
    except Exception:
        families = set()
    if UI_FAMILY in families:
        semibold = f"{UI_FAMILY} SemiBold" if f"{UI_FAMILY} SemiBold" in families else UI_FAMILY
        return {"text": UI_FAMILY, "display": UI_FAMILY, "semibold": semibold,
                "semibold_weight": "normal" if semibold != UI_FAMILY else "bold"}
    # Không nạp được font gói kèm → font hệ thống
    return {"text": "Segoe UI", "display": "Segoe UI", "semibold": "Segoe UI Semibold" if "Segoe UI Semibold" in families else "Segoe UI",
            "semibold_weight": "normal" if "Segoe UI Semibold" in families else "bold"}


# Tỉ lệ chiều cao "mắt nhìn" của chữ so với em (Be Vietnam Pro: chữ hoa 0.74, chữ thường 0.53)
# → lấy trung bình 0.69 cho câu có cả chữ hoa / số / chữ thường
_OPTICAL_RATIO = 0.69
_dy_cache = {}


def text_dy(widget, font_spec):
    """
    Số px cần đẩy chữ LÊN để trông cân giữa trong ô (nút, ô nhập, viên thuốc...).
    Be Vietnam Pro chừa rất nhiều chỗ phía trên cho dấu tiếng Việt (ascent 1261 vs descent 265 / 1000),
    Tk căn giữa theo cả dòng (ascent + descent) nên số & chữ thường bị tụt xuống 2–4px.
    """
    key = str(font_spec)
    if key in _dy_cache:
        return _dy_cache[key]
    try:
        f = tkfont.Font(root=widget, font=font_spec)
        asc, desc = f.metrics("ascent"), f.metrics("descent")
        size = int(f.actual("size"))
        em_px = abs(size) if size < 0 else size * widget.winfo_fpixels("1i") / 72.0
        dy = max(0, int(round((asc - desc) / 2.0 - _OPTICAL_RATIO * em_px / 2.0)))
    except Exception:
        dy = 0
    _dy_cache[key] = dy
    return dy


def font(widget, size=10, weight="normal", kind="text"):
    """
    Font chuẩn: kind="text" cho nội dung, "display" cho tiêu đề / số lớn.
    - weight "bold" ở chữ nội dung dùng bản SemiBold (đậm vừa, mềm mắt hơn Bold)
    - tiêu đề / số lớn (kind="display") dùng Bold thật
    Cỡ tối thiểu 9 để dễ đọc.
    """
    if _state["fonts"] is None:
        _state["fonts"] = _resolve_fonts(widget)
    f = _state["fonts"]
    size = max(9, int(size))
    if weight == "bold" and kind != "display":
        return (f["semibold"], size, f["semibold_weight"])
    return (f[kind], size, weight)


# ---------------- Khung cửa sổ (Windows DWM) ----------------
_DWMWA_USE_IMMERSIVE_DARK_MODE = 20
_DWMWA_WINDOW_CORNER_PREFERENCE = 33
_DWMWA_BORDER_COLOR = 34
_DWMWCP_ROUND = 2
_SWP_FRAME_REFRESH = 0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020  # NOSIZE|NOMOVE|NOZORDER|NOACTIVATE|FRAMECHANGED


def round_corners(win, border=None):
    """
    Bo góc cửa sổ không viền (đồng hồ, bong bóng lời thoại, popup...). Windows 10 giữ góc vuông.
    :param border: màu viền mảnh "#RRGGBB" do Windows vẽ; None = để mặc định
    """
    try:
        win.update_idletasks()
        hwnd = wintypes.HWND(ctypes.windll.user32.GetParent(win.winfo_id()) or win.winfo_id())
        dwm = ctypes.windll.dwmapi
        corner = ctypes.c_int(_DWMWCP_ROUND)
        dwm.DwmSetWindowAttribute(hwnd, _DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(corner), ctypes.sizeof(corner))
        if border:
            r, g, b = (int(border[i:i + 2], 16) for i in (1, 3, 5))
            color = ctypes.c_uint(r | (g << 8) | (b << 16))     # COLORREF = 0x00BBGGRR
            dwm.DwmSetWindowAttribute(hwnd, _DWMWA_BORDER_COLOR, ctypes.byref(color), ctypes.sizeof(color))
    except (OSError, tk.TclError):
        pass       # trang trí thôi, không có thì vẫn dùng bình thường


def apply_window_chrome(win, dark=None):
    """Thanh tiêu đề theo chế độ sáng/tối + bo góc (Win11). Gọi lại được khi đổi chế độ."""
    if dark is None:
        dark = is_dark()
    try:
        win.update_idletasks()
        user32 = ctypes.windll.user32
        hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
        dwm = ctypes.windll.dwmapi
        val = ctypes.c_int(1 if dark else 0)
        dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), _DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(val), ctypes.sizeof(val))
        corner = ctypes.c_int(_DWMWCP_ROUND)
        dwm.DwmSetWindowAttribute(wintypes.HWND(hwnd), _DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(corner), ctypes.sizeof(corner))
        # Ép Windows vẽ lại khung để màu thanh tiêu đề đổi ngay
        user32.SetWindowPos(wintypes.HWND(hwnd), None, 0, 0, 0, 0, _SWP_FRAME_REFRESH)
    except Exception:
        pass
