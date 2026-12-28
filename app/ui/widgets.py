"""
Widget dùng chung theo bộ quy chuẩn giao diện (app/ui/theme.py).

Tk không bo góc / không có công tắc → các widget ở đây tự vẽ trên Canvas, màu luôn lấy theo theme:
- rounded_rect()      : vẽ khung bo góc lên Canvas có sẵn
- RoundedButton       : nút bo góc 4 kiểu primary / secondary / ghost / danger, đổi màu khi rê / nhấn
- ToggleSwitch        : công tắc bật / tắt có hiệu ứng trượt (thay Checkbutton)
- Segmented           : nhóm lựa chọn 1-trong-n dạng viên thuốc (thay Radiobutton)
- entry() / spinbox() : ô nhập có viền sáng màu nhấn khi đang gõ
- label() / header()  : chữ theo vai trò màu
- card() / FormGrid   : thẻ nội dung & hàng "nhãn — ô nhập" thẳng cột
- ScrollFrame         : vùng cuộn dọc, lăn chuột ở đâu trong vùng cũng cuộn
- Tooltip             : khung chú thích nổi khi rê chuột (danh sách "tên — giá trị" hoặc một đoạn chữ)
- InfoIcon            : biểu tượng (i) nhỏ cạnh ô cài đặt, rê chuột vào hiện giải thích
- ThemedDialog        : khuôn hộp thoại chung (thanh tiêu đề sáng/tối, bo góc, hiện mờ dần, tự vẽ lại khi đổi theme)

Kích thước truyền vào (width, height, radius...) viết theo màn hình 100%, widget tự nhân tỉ lệ màn hình (app/ui/dpi.py).
"""
import ctypes
import math
import sys
import tkinter as tk
import tkinter.font as tkfont
from ctypes import wintypes
from tkinter import ttk

from app.core.logger import log_exception_throttled
from app.core.win32_utils import get_monitor_work_area
from app.ui import theme
from app.ui.dpi import px


# =====================================================================
# Vẽ cơ bản
# =====================================================================
# ---------------------------------------------------------------------
# Hình bo góc KHỬ RĂNG CƯA
# Canvas của Tk không làm mịn cạnh → bo tròn nhìn "gãy gãy". Ở đây tự tính độ phủ của
# từng điểm ảnh theo khoảng cách tới mép hình (signed distance), pha màu với nền bên dưới
# rồi đặt vào canvas như 1 ảnh nhỏ. Không cần thư viện ngoài; ảnh được lưu đệm theo
# (kích thước, bán kính, màu) nên rê chuột / bật tắt không phải tính lại.
# ---------------------------------------------------------------------
_AA_CACHE = {}
_AA_CACHE_MAX = 800


def _rgb(color):
    c = color.lstrip("#")
    if len(c) == 3:
        c = "".join(ch * 2 for ch in c)
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _resolve_color(widget, color):
    """Màu tên (vd 'white') hoặc #rgb → #rrggbb để pha được."""
    if isinstance(color, str) and color.startswith("#") and len(color) in (4, 7):
        return color
    try:
        r, g, b = widget.winfo_rgb(color)
        return f"#{r >> 8:02X}{g >> 8:02X}{b >> 8:02X}"
    except Exception:
        return "#000000"


def _aa_image(widget, w, h, r, fill, outline, ow, under):
    key = (w, h, round(r, 2), fill, outline, ow, under)
    img = _AA_CACHE.get(key)
    if img is not None:
        return img
    if len(_AA_CACHE) >= _AA_CACHE_MAX:
        _AA_CACHE.clear()
    fr, fg_, fb = _rgb(fill)
    orr, og, ob = _rgb(outline)
    ur, ug, ub = _rgb(under)
    hw, hh = w / 2.0, h / 2.0
    ix, iy = hw - r, hh - r
    under_px = bytes((ur, ug, ub))

    def pixel(x, y):
        dx = abs(x + 0.5 - hw) - ix
        dy = abs(y + 0.5 - hh) - iy
        # khoảng cách có dấu tới mép hình chữ nhật bo góc (âm = bên trong)
        if dx > 0 and dy > 0:
            d = math.hypot(dx, dy) - r
        else:
            d = max(dx, dy) - r
        a_out = 0.5 - d
        if a_out <= 0:
            return under_px
        a_out = 1.0 if a_out >= 1 else a_out
        a_in = 0.5 - (d + ow)
        a_in = 0.0 if a_in <= 0 else (1.0 if a_in >= 1 else a_in)
        # lớp viền phủ lên nền, rồi lớp ruột phủ lên viền
        cr = ur + (orr - ur) * a_out
        cg = ug + (og - ug) * a_out
        cb = ub + (ob - ub) * a_out
        cr += (fr - cr) * a_in
        cg += (fg_ - cg) * a_in
        cb += (fb - cb) * a_in
        return bytes((int(cr + 0.5), int(cg + 0.5), int(cb + 0.5)))

    # Chỉ tính vùng góc: phần giữa mỗi hàng 1 màu; nửa phải = gương nửa trái; nửa dưới = gương nửa trên
    edge = min(w // 2, int(math.ceil(r + ow)) + 2)
    mid_n = max(0, w - 2 * edge)
    top = []
    for y in range((h + 1) // 2):
        left = [pixel(x, y) for x in range(edge)]
        mid = pixel(w // 2, y) * mid_n
        top.append(b"".join(left) + mid + b"".join(reversed(left)))
    rows = top + top[: h // 2][::-1]
    # Nạp ảnh dạng PPM nhị phân: nhanh hơn put() chuỗi màu ~100 lần
    img = tk.PhotoImage(master=widget, data=b"P6 %d %d 255\n" % (w, h) + b"".join(rows), format="PPM")
    _AA_CACHE[key] = img
    return img


def rounded_rect(canvas, x1, y1, x2, y2, r, fill="", outline="", width=1, tags=None, under=None, **_ignored):
    """
    Vẽ hình chữ nhật bo góc mịn (khử răng cưa). r = nửa chiều cao → viên thuốc tròn đều 2 đầu.
    :param under: màu NỀN ngay bên dưới hình (mặc định = nền canvas). Hình chồng lên hình khác
                  (vd: nút đang chọn nằm trong nhóm lựa chọn) phải truyền màu hình bên dưới.
    Trả id item (ảnh) trên canvas — dùng tags / tag_bind / tag_lower như item thường.
    """
    xi, yi = int(round(x1)), int(round(y1))
    w, h = int(round(x2)) - xi, int(round(y2)) - yi
    if w <= 0 or h <= 0:
        return None
    under = _resolve_color(canvas, under or canvas.cget("bg"))
    fill = _resolve_color(canvas, fill) if fill else under
    outline = _resolve_color(canvas, outline) if outline else fill
    ow = float(width) if outline != fill else 0.0
    r = max(0.0, min(float(r), w / 2.0, h / 2.0))
    img = _aa_image(canvas, w, h, r, fill, outline, ow, under)
    kw = {"tags": tags} if tags else {}
    return canvas.create_image(xi, yi, image=img, anchor="nw", **kw)


def aa_circle(canvas, cx, cy, radius, fill, under=None, tags=None):
    """Hình tròn mịn (núm công tắc, chấm trạng thái)."""
    return rounded_rect(canvas, cx - radius, cy - radius, cx + radius, cy + radius, radius,
                        fill=fill, tags=tags, under=under)


def _bg_of(parent):
    try:
        return parent.cget("bg")
    except Exception:
        return theme.palette()["surface"]


def _text_width(widget, font, text):
    return tkfont.Font(root=widget, font=font).measure(text)


def text_width(widget, font, text):
    """Bề ngang (px) của chữ với font cho trước — để tự vẽ chữ trên Canvas."""
    return _text_width(widget, font, text)


# =====================================================================
# Nút
# =====================================================================
class RoundedButton(tk.Canvas):
    """
    Nút bo góc tự vẽ.
    :param variant: "primary" (nền màu nhấn) | "secondary" (nền nhạt, có viền) | "ghost" (chỉ chữ) | "danger"
    :param bg: màu nền vùng chứa nút (để góc bo hòa vào nền) — mặc định lấy theo widget cha
    """

    def __init__(self, parent, text, command=None, variant="secondary", bg=None,
                 width=None, height=34, radius=theme.RADIUS_M, font_size=10, bold=None):
        self._bg = bg or _bg_of(parent)
        height = px(height)
        super().__init__(parent, height=height, bg=self._bg, highlightthickness=0, bd=0, cursor="hand2", takefocus=0)
        self.text = text
        self.command = command
        self.variant = variant
        self.radius = px(radius)
        self._height = height
        self._font_size = font_size
        self._bold = bold
        self._fixed_width = px(width)
        self._hover = False
        self._pressed = False
        self._enabled = True
        self._apply_font()

        self.bind("<Enter>", lambda e: self._set(hover=True))
        self.bind("<Leave>", lambda e: self._set(hover=False, pressed=False))
        self.bind("<ButtonPress-1>", lambda e: self._set(pressed=True))
        self.bind("<ButtonRelease-1>", self._on_release)
        self._draw()

    def _apply_font(self):
        bold = (self.variant in ("primary", "danger")) if self._bold is None else self._bold
        self._font = theme.font(self, self._font_size, "bold" if bold else "normal")
        self._width = self._fixed_width or (_text_width(self, self._font, self.text) + px(32))
        self.configure(width=self._width)

    # ---- trạng thái ----
    def _set(self, hover=None, pressed=None):
        if hover is not None:
            self._hover = hover
        if pressed is not None:
            self._pressed = pressed
        self._draw()

    def _on_release(self, event):
        was_pressed = self._pressed
        self._pressed = False
        self._draw()
        inside = 0 <= event.x <= self._width and 0 <= event.y <= self._height
        if was_pressed and inside and self._enabled and self.command:
            self.command()

    def set_enabled(self, enabled):
        self._enabled = bool(enabled)
        self.configure(cursor="hand2" if self._enabled else "arrow")
        self._draw()

    def set_text(self, text):
        self.text = text
        self._apply_font()
        self._draw()

    def set_variant(self, variant):
        self.variant = variant
        self._apply_font()
        self._draw()

    def restyle(self, bg=None):
        """Vẽ lại theo chế độ sáng / tối mới (bg: nền vùng chứa mới)."""
        if bg:
            self._bg = bg
        self.configure(bg=self._bg)
        self._apply_font()
        self._draw()

    def configure_button(self, text=None, variant=None):
        """Đổi chữ + kiểu một lần (vd: Bắt đầu → Tạm dừng)."""
        if text is not None:
            self.text = text
        if variant is not None:
            self.variant = variant
        self._apply_font()
        self._draw()

    # ---- vẽ ----
    def _colors(self):
        p = theme.palette()
        v = self.variant
        if not self._enabled:
            return p["surface2"], p["border"], p["text3"]
        if v == "primary":
            fill = p["accent_hover"] if (self._hover or self._pressed) else p["accent"]
            return fill, "", p["on_accent"]
        if v == "danger":
            base = p["danger"]
            fill = theme.blend(base, "#000000", 0.88) if (self._hover or self._pressed) else base
            return fill, "", "#FFFFFF"
        if v == "ghost":
            fill = theme.blend(p["accent"], self._bg, 0.10) if (self._hover or self._pressed) else self._bg
            return fill, "", p["accent"]
        # secondary
        if self._pressed:
            fill = p["border"]
        elif self._hover:
            fill = theme.blend(p["border"], p["surface2"], 0.55)
        else:
            fill = p["surface2"]
        return fill, p["border"], p["text"]

    def _draw(self):
        self.delete("all")
        fill, outline, fg = self._colors()
        w, h = self._width, self._height
        rounded_rect(self, 1, 1, w - 1, h - 1, self.radius, fill=fill, outline=outline or fill)
        self.create_text(w / 2, h / 2 - theme.text_dy(self, self._font), text=self.text, font=self._font, fill=fg)


# =====================================================================
# Công tắc bật / tắt
# =====================================================================
class ToggleSwitch(tk.Canvas):
    """Công tắc có chữ bên phải; bấm vào cả chữ cũng đổi. variable: tk.BooleanVar."""

    TRACK_W, TRACK_H = 40, 22

    def __init__(self, parent, text="", variable=None, command=None, bg=None, font_size=10, text_color="text"):
        self._bg = bg or _bg_of(parent)
        self._track_w, self._track_h = px(self.TRACK_W), px(self.TRACK_H)
        super().__init__(parent, height=px(28), bg=self._bg, highlightthickness=0, bd=0, cursor="hand2", takefocus=0)
        self.variable = variable if variable is not None else tk.BooleanVar(value=False)
        self.command = command
        self.text = text
        self._text_color = text_color
        self._font = theme.font(self, font_size)
        self._knob = 1.0 if self.variable.get() else 0.0
        self._anim = None
        self._hover = False
        tw = _text_width(self, self._font, text) if text else 0
        self.configure(width=self._track_w + (px(12) + tw if text else 0) + 2)
        self.bind("<Button-1>", self._on_click)
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self._trace = self.variable.trace_add("write", lambda *_: self._sync_from_var())
        self.bind("<Destroy>", self._on_destroy, add="+")
        self._draw()

    def _on_destroy(self, event):
        if event.widget is self:
            try:
                self.variable.trace_remove("write", self._trace)
            except Exception:
                pass

    def _set_hover(self, v):
        self._hover = v
        self._draw()

    def _on_click(self, _e=None):
        self.variable.set(not self.variable.get())
        if self.command:
            self.command()

    def _sync_from_var(self):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        self._animate(1.0 if self.variable.get() else 0.0)

    def _animate(self, target, steps=6):
        if self._anim:
            try:
                self.after_cancel(self._anim)
            except Exception:
                pass
        start = self._knob

        def step(i=1):
            t = i / steps
            t = 1 - (1 - t) ** 3  # ease-out
            self._knob = start + (target - start) * t
            self._draw()
            if i < steps:
                self._anim = self.after(16, lambda: step(i + 1))
            else:
                self._anim = None
        step()

    def _draw(self):
        p = theme.palette()
        self.delete("all")
        on = self.variable.get()
        h = int(self.cget("height"))
        track_w, track_h = self._track_w, self._track_h
        y1 = (h - track_h) / 2
        y2 = y1 + track_h
        track_on = p["accent_hover"] if self._hover else p["accent"]
        track_off = p["border_strong"] if self._hover else p["border"]
        fill = theme.blend(track_on, track_off, self._knob)
        rounded_rect(self, 1, y1, 1 + track_w, y2, track_h / 2, fill=fill, outline=fill)
        r = track_h / 2 - px(3)
        cx = 1 + track_h / 2 + (track_w - track_h) * self._knob
        cy = (y1 + y2) / 2
        knob = "#FFFFFF" if (on or not theme.is_dark()) else p["text2"]
        aa_circle(self, cx, cy, r, fill=knob, under=fill)
        if self.text:
            self.create_text(track_w + px(12) + 1, cy - theme.text_dy(self, self._font), text=self.text, anchor="w",
                             font=self._font, fill=p[self._text_color])


# =====================================================================
# Nhóm lựa chọn 1-trong-n (viên thuốc)
# =====================================================================
class Segmented(tk.Canvas):
    """options: list (value, label). variable: tk.StringVar. Chọn đoạn nào → đoạn đó nổi lên."""
    PAD = 4      # khe giữa viền ngoài và đoạn đang chọn

    def __init__(self, parent, options, variable, command=None, bg=None, font_size=10, height=34, min_seg=0):
        self._bg = bg or _bg_of(parent)
        height = px(height)
        self._pad = px(self.PAD)
        super().__init__(parent, height=height, bg=self._bg, highlightthickness=0, bd=0, takefocus=0)
        self.options = list(options)
        self.variable = variable
        self.command = command
        self._h = height
        self._font = theme.font(self, font_size)
        self._font_b = theme.font(self, font_size, "bold")
        self._widths = [max(px(min_seg), _text_width(self, self._font_b, lbl) + px(28)) for _, lbl in self.options]
        self.configure(width=sum(self._widths) + 2 * self._pad)
        self._hover = None
        self.bind("<Button-1>", self._on_click)
        self.bind("<Motion>", self._on_motion)
        self.bind("<Leave>", lambda e: self._set_hover(None))
        self._trace = self.variable.trace_add("write", lambda *_: self._safe_draw())
        self.bind("<Destroy>", self._on_destroy, add="+")
        self._draw()

    def _on_destroy(self, event):
        if event.widget is self:
            try:
                self.variable.trace_remove("write", self._trace)
            except Exception:
                pass

    def _safe_draw(self):
        try:
            if self.winfo_exists():
                self._draw()
        except Exception:
            pass

    def _index_at(self, x):
        cur = self._pad
        for i, w in enumerate(self._widths):
            if cur <= x < cur + w:
                return i
            cur += w
        return None

    def _on_motion(self, e):
        i = self._index_at(e.x)
        self.configure(cursor="hand2" if i is not None else "")
        self._set_hover(i)

    def _set_hover(self, i):
        if i != self._hover:
            self._hover = i
            self._draw()

    def _on_click(self, e):
        i = self._index_at(e.x)
        if i is None:
            return
        val = self.options[i][0]
        if self.variable.get() != val:
            self.variable.set(val)
            if self.command:
                self.command()

    def _draw(self):
        p = theme.palette()
        self.delete("all")
        pad = self._pad
        total = sum(self._widths) + 2 * pad
        rounded_rect(self, 0, 0, total, self._h, self._h / 2, fill=p["surface2"], outline=p["border"])
        cur = pad
        sel = self.variable.get()
        for i, ((val, lbl), w) in enumerate(zip(self.options, self._widths)):
            on = val == sel
            if on:
                rounded_rect(self, cur, pad, cur + w, self._h - pad, self._h / 2 - pad,
                             fill=p["surface"], outline=p["border_strong"], under=p["surface2"])
            elif self._hover == i:
                rounded_rect(self, cur, pad, cur + w, self._h - pad, self._h / 2 - pad,
                             fill=theme.blend(p["border"], p["surface2"], 0.5), under=p["surface2"])
            self.create_text(cur + w / 2, self._h / 2 - theme.text_dy(self, self._font), text=lbl, font=self._font_b if on else self._font,
                             fill=p["accent"] if on else p["text2"])
            cur += w


# =====================================================================
# Ô nhập & chữ
# =====================================================================
class RoundedField(tk.Canvas):
    """
    Ô nhập bo góc: khung tự vẽ trên Canvas, bên trong là tk.Entry không viền.
    - Viền đổi sang màu nhấn khi đang gõ, rê chuột thì viền đậm hơn.
    - spin=(from_, to, increment): thành ô số, có 2 mũi tên tự vẽ bên phải + phím ↑ ↓ để tăng giảm.
    Dùng như Entry: get / insert / delete / select_range / icursor / focus_set.
    Tự co giãn theo kích thước được cấp (pack fill / ipady đều được).
    """
    PAD_X = 12
    SPIN_W = 22

    def __init__(self, parent, width=20, size=10, justify="left", show=None, bg=None, height=36,
                 radius=theme.RADIUS_M, spin=None, textvariable=None):
        self._bg = bg or _bg_of(parent)
        p = theme.palette()
        self._font = theme.font(parent, size)
        self._spin = spin
        self._pad_x, self._spin_w = px(self.PAD_X), px(self.SPIN_W)
        height = px(height)
        char_w = tkfont.Font(root=parent, font=self._font).measure("0")
        req_w = int(width * char_w) + 2 * self._pad_x + (self._spin_w if spin else 0)
        super().__init__(parent, width=req_w, height=height, bg=self._bg, highlightthickness=0, bd=0, cursor="xterm")
        self._radius = px(radius)
        self._focus = False
        self._hover = False
        kw = {"textvariable": textvariable} if textvariable is not None else {}
        self.entry = tk.Entry(
            self, font=self._font, justify=justify, bd=0, relief="flat", highlightthickness=0,
            bg=p["surface2"], fg=p["text"], insertbackground=p["text"], disabledbackground=p["surface2"],
            disabledforeground=p["text3"], readonlybackground=p["surface2"],
            selectbackground=theme.tint("accent", 0.30, on="surface2"), selectforeground=p["text"], **kw,
        )
        if show:
            self.entry.configure(show=show)
        self._dy = theme.text_dy(self, self._font)
        self._win = self.create_window(self._pad_x, height / 2 - self._dy, window=self.entry, anchor="w")
        # _e=None: Tk đôi khi gọi lại lệnh đã gắn mà không kèm event (lúc bảng đang đóng) → không văng TypeError
        self.entry.bind("<FocusIn>", lambda _e=None: self._set(focus=True), add="+")
        self.entry.bind("<FocusOut>", lambda _e=None: self._set(focus=False), add="+")
        for w in (self, self.entry):
            w.bind("<Enter>", lambda _e=None: self._set(hover=True), add="+")
            w.bind("<Leave>", lambda _e=None: self._set(hover=False), add="+")
        self.bind("<Button-1>", self._on_click)
        self.bind("<Configure>", lambda _e=None: self._layout())
        if spin:
            self.entry.bind("<Up>", lambda e: (self._step(+1), "break")[1])
            self.entry.bind("<Down>", lambda e: (self._step(-1), "break")[1])
        self._layout()

    # ---- API giống Entry ----
    def get(self):
        return self.entry.get()

    def insert(self, index, text):
        self.entry.insert(index, text)

    def delete(self, first, last=None):  # noqa: D401 — xóa chữ trong ô (không phải xóa item Canvas)
        self.entry.delete(first, last)

    def select_range(self, start, end):
        self.entry.select_range(start, end)

    def icursor(self, index):
        self.entry.icursor(index)

    def focus_set(self):
        self.entry.focus_set()

    def set_value(self, text):
        self.entry.delete(0, "end")
        self.entry.insert(0, str(text))

    # ---- vẽ ----
    def _set(self, focus=None, hover=None):
        if focus is not None:
            self._focus = focus
        if hover is not None:
            self._hover = hover
        self._draw()

    def _layout(self):
        w = max(30, int(self.winfo_width() if self.winfo_ismapped() else self.cget("width")))
        h = max(24, int(self.winfo_height() if self.winfo_ismapped() else self.cget("height")))
        inner_w = w - 2 * self._pad_x - (self._spin_w if self._spin else 0)
        self.coords(self._win, self._pad_x, h / 2 - self._dy)
        self.itemconfigure(self._win, width=max(10, inner_w))
        self._draw(w, h)

    def _draw(self, w=None, h=None):
        p = theme.palette()
        w = w or max(30, int(self.winfo_width() if self.winfo_ismapped() else self.cget("width")))
        h = h or max(24, int(self.winfo_height() if self.winfo_ismapped() else self.cget("height")))
        tk.Canvas.delete(self, "frame")
        if self._focus:
            outline, width = p["accent"], px(2)
        elif self._hover:
            outline, width = p["border_strong"], 1
        else:
            outline, width = p["border"], 1
        item = rounded_rect(self, 1, 1, w - 1, h - 1, self._radius, fill=p["surface2"], outline=outline, width=width, tags=("frame",))
        self.tag_lower(item)
        if self._spin:
            # 2 mũi tên nhỏ tự vẽ (lên / xuống) ở mép phải
            cx, cy, s, gap = w - self._spin_w / 2 - px(4), h / 2, px(4), px(2)
            col = p["text2"]
            self.create_polygon(cx - s, cy - gap, cx + s, cy - gap, cx, cy - gap - s, fill=col, outline="", tags=("frame",))
            self.create_polygon(cx - s, cy + gap, cx + s, cy + gap, cx, cy + gap + s, fill=col, outline="", tags=("frame",))

    def _on_click(self, e):
        if self._spin:
            w = int(self.winfo_width())
            if e.x >= w - self._spin_w - px(6):
                self._step(+1 if e.y < int(self.winfo_height()) / 2 else -1)
                return
        self.entry.focus_set()
        self.entry.icursor("end")

    def _step(self, direction):
        lo, hi, inc = self._spin
        try:
            cur = float(self.entry.get().strip() or lo)
        except ValueError:
            cur = lo
        val = max(lo, min(hi, cur + direction * inc))
        # giữ kiểu hiển thị: số nguyên + giữ số 0 đứng đầu (vd "07") nếu đang có
        old = self.entry.get().strip()
        if float(inc).is_integer():
            txt = str(int(val))
            if old.startswith("0") and len(old) == 2:
                txt = txt.zfill(2)
        else:
            txt = f"{val:g}"
        self.set_value(txt)


def disable_ime(widget):
    """
    Tắt bộ gõ (IME — vd bàn phím Tiếng Việt Telex của Windows) cho 1 ô chỉ nhập số / giờ.
    Tk không vẽ được chữ đang gõ dở của IME ngay trong ô → bộ gõ hiện chữ lơ lửng trong khung riêng
    (gõ "720" thì "720" nổi ở góc cửa sổ, chưa vào ô). Ô số không cần dấu tiếng Việt nên tắt hẳn IME.
    Chỉ có tác dụng trên Windows; lỗi gì cũng bỏ qua (ô vẫn gõ được bình thường).
    """
    if sys.platform != "win32":
        return
    try:
        imm = ctypes.windll.imm32
        imm.ImmAssociateContext.argtypes = [wintypes.HWND, wintypes.HANDLE]
        imm.ImmAssociateContext.restype = wintypes.HANDLE
    except Exception:
        return

    def _apply(_e=None):
        try:
            imm.ImmAssociateContext(widget.winfo_id(), None)   # gỡ ngữ cảnh IME khỏi ô → gõ thẳng ký tự
        except Exception:
            pass

    _apply()
    # Tk có thể tạo lại cửa sổ con (đổi theme / map lại) → áp lại cho chắc
    widget.bind("<Map>", _apply, add="+")
    widget.bind("<FocusIn>", _apply, add="+")


def entry(parent, width=20, size=10, justify="left", show=None, bg=None, mono=False, height=None, numeric=False):
    """
    Ô nhập bo góc: nền nhạt, viền mảnh, viền chuyển màu nhấn khi đang gõ.
    numeric=True: ô chỉ nhập số / giờ → tắt bộ gõ tiếng Việt (xem disable_ime).
    """
    h = height or (34 + max(0, size - 10) * 2)
    f = RoundedField(parent, width=width, size=size, justify=justify, show=show, bg=bg, height=h)
    if numeric:
        disable_ime(f.entry)
    return f


def format_thousands(value):
    """Số nguyên → chuỗi có dấu chấm phần nghìn kiểu VN: 5740000 → "5.740.000"."""
    return f"{int(value):,}".replace(",", ".")


def parse_thousands(text):
    """Chuỗi tiền (có hoặc không dấu chấm / phẩy) → float. Ô trống → lỗi ValueError."""
    digits = "".join(ch for ch in str(text) if ch.isdigit())
    if not digits:
        raise ValueError("Chưa nhập số tiền")
    return float(digits)


def money_entry(parent, width=16, size=10, justify="left", bg=None, value=None):
    """
    Ô nhập số tiền: gõ tới đâu tự chèn dấu chấm phần nghìn tới đó (5740000 → 5.740.000).
    Chỉ nhận chữ số; con trỏ giữ đúng vị trí sau chữ số vừa gõ. Đọc giá trị bằng parse_thousands().
    """
    f = entry(parent, width=width, size=size, justify=justify, bg=bg, numeric=True)
    e = f.entry

    def reformat(_evt=None):
        text = e.get()
        cursor = e.index("insert")
        digits_before = sum(ch.isdigit() for ch in text[:cursor])
        raw = "".join(ch for ch in text if ch.isdigit())
        digits = raw.lstrip("0") or raw[:1]  # bỏ số 0 đứng đầu, nhưng "000" vẫn còn "0"
        new = format_thousands(digits) if digits else ""
        if new == text:
            return  # phím di chuyển / không đổi gì → để yên con trỏ
        # Bỏ số 0 đầu làm lệch đếm → kẹp lại cho an toàn
        digits_before = min(digits_before, len(digits))
        pos, seen = 0, 0
        while pos < len(new) and seen < digits_before:
            if new[pos].isdigit():
                seen += 1
            pos += 1
        e.delete(0, "end")
        e.insert(0, new)
        e.icursor(pos)

    e.bind("<KeyRelease>", reformat, add="+")
    e.bind("<<Paste>>", lambda _e: e.after_idle(reformat), add="+")
    e.bind("<FocusOut>", reformat, add="+")
    if value is not None:
        f.set_value(format_thousands(value))
    return f


def spinbox(parent, from_, to, width=5, size=10, value=None, increment=1, bg=None, justify="center", textvariable=None):
    """Ô số bo góc có mũi tên tăng giảm tự vẽ (phím ↑ ↓ cũng được)."""
    f = RoundedField(parent, width=width, size=size, justify=justify, bg=bg, height=34,
                     spin=(from_, to, increment), textvariable=textvariable)
    if value is not None:
        f.set_value(value)
    disable_ime(f.entry)  # ô số → tắt bộ gõ tiếng Việt
    return f


class Dropdown(tk.Canvas):
    """
    Ô chọn bo góc thay ttk.Combobox: bấm vào hiện danh sách (menu theo theme).
    API giống Combobox: get(), set(v), current(i), bind("<<ComboboxSelected>>", ...).
    """

    def __init__(self, parent, values, width=18, size=10, bg=None, height=34):
        self._bg = bg or _bg_of(parent)
        self._font = theme.font(parent, size)
        self.values = list(values)
        char_w = tkfont.Font(root=parent, font=self._font).measure("0")
        req_w = int(width * char_w) + px(48)
        super().__init__(parent, width=req_w, height=px(height), bg=self._bg, highlightthickness=0, bd=0, cursor="hand2")
        self._value = self.values[0] if self.values else ""
        self._hover = False
        self.bind("<Button-1>", self._open)
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def get(self):
        return self._value

    def set(self, value):
        self._value = str(value)
        self._draw()

    def current(self, index=None):
        if index is None:
            return self.values.index(self._value) if self._value in self.values else -1
        self.set(self.values[index])

    def _set_hover(self, v):
        self._hover = v
        self._draw()

    def _open(self, _e=None):
        p = theme.palette()
        menu = tk.Menu(self, tearoff=0, bg=p["surface"], fg=p["text"], activebackground=theme.tint("accent", 0.16),
                       activeforeground=p["text"], selectcolor=p["accent"], font=self._font, relief="flat", bd=0)
        var = tk.StringVar(value=self._value)
        menu._var = var
        for v in self.values:
            menu.add_radiobutton(label=v, variable=var, value=v, command=lambda val=v: self._choose(val))
        try:
            menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + int(self.winfo_height()) + 2)
        finally:
            menu.grab_release()

    def _choose(self, value):
        if value != self._value:
            self.set(value)
            self.event_generate("<<ComboboxSelected>>")

    def _draw(self):
        p = theme.palette()
        self.delete("all")
        w = max(40, int(self.winfo_width() if self.winfo_ismapped() else self.cget("width")))
        h = max(24, int(self.winfo_height() if self.winfo_ismapped() else self.cget("height")))
        rounded_rect(self, 1, 1, w - 1, h - 1, px(theme.RADIUS_M), fill=p["surface2"],
                     outline=p["border_strong"] if self._hover else p["border"])
        self.create_text(px(12), h / 2 - theme.text_dy(self, self._font), text=self._value, anchor="w", font=self._font, fill=p["text"])
        cx, cy, s = w - px(16), h / 2, px(4)  # mũi tên xuống
        self.create_polygon(cx - s, cy - px(2), cx + s, cy - px(2), cx, cy + px(3), fill=p["text2"], outline="")


class Tooltip:
    """
    Khung chú thích nổi khi rê chuột vào widget (hiện sau `delay` ms, ẩn khi rời chuột / widget bị hủy).
    rows: danh sách (chữ trái, chữ phải) — chữ phải canh lề phải, mờ hơn;
          hoặc một chuỗi → hiện thành đoạn văn, tự ngắt dòng theo `wrap` px.
    title: dòng in đậm phía trên.
    on_show(toplevel): gọi sau khi khung hiện (vd để tàng hình khi chia sẻ màn hình).
    """
    OFFSET = 14

    def __init__(self, widget, rows, title=None, delay=250, on_show=None, wrap=320):
        self.widget = widget
        self.rows = rows
        self.title = title
        self.delay = delay
        self.on_show = on_show
        self.wrap = wrap
        self.win = None
        self._job = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")
        widget.bind("<Destroy>", self.hide, add="+")

    @property
    def visible(self):
        return self.win is not None or self._job is not None

    def _schedule(self, _event=None):
        self._cancel()
        try:
            self._job = self.widget.after(self.delay, self.show)
        except tk.TclError:
            self._job = None

    def _cancel(self):
        if self._job is not None:
            try:
                self.widget.after_cancel(self._job)
            except tk.TclError:
                pass
            self._job = None

    def show(self):
        self._job = None
        if self.win is not None:
            return
        try:
            if not self.widget.winfo_exists():
                return
            p = theme.palette()
            win = tk.Toplevel(self.widget)
            win.withdraw()
            win.overrideredirect(True)
            win.attributes("-topmost", True)
            win.configure(bg=p["border"])
            box = tk.Frame(win, bg=p["surface"], padx=12, pady=9)
            box.pack(padx=1, pady=1)
            r0 = 0
            if self.title:
                label(box, self.title, size=9, weight="bold", color="accent", bg=p["surface"]).grid(
                    row=0, column=0, columnspan=2, sticky="w", pady=(0, 4))
                r0 = 1
            if isinstance(self.rows, str):
                label(box, self.rows, size=9, bg=p["surface"], wraplength=self.wrap, justify="left").grid(
                    row=r0, column=0, columnspan=2, sticky="w")
            else:
                for i, (left, right) in enumerate(self.rows):
                    label(box, left, size=9, bg=p["surface"]).grid(row=r0 + i, column=0, sticky="w", pady=1)
                    label(box, right, size=9, color="text2", bg=p["surface"]).grid(
                        row=r0 + i, column=1, sticky="e", padx=(16, 0), pady=1)
            win.update_idletasks()
            w, h = win.winfo_reqwidth(), win.winfo_reqheight()
            sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
            offset, margin = px(self.OFFSET), px(8)
            x = self.widget.winfo_pointerx() + offset
            y = self.widget.winfo_pointery() + offset
            if x + w > sw - margin:
                x = max(margin, sw - w - margin)
            if y + h > sh - margin:   # sát mép dưới → hiện phía trên con trỏ
                y = max(margin, self.widget.winfo_pointery() - h - offset)
            win.geometry(f"+{x}+{y}")
            win.deiconify()
            self.win = win
            if self.on_show is not None:
                self.on_show(win)
        except tk.TclError:
            self.win = None

    def hide(self, _event=None):
        self._cancel()
        if self.win is not None:
            try:
                self.win.destroy()
            except tk.TclError:
                pass
            self.win = None


class InfoIcon(tk.Canvas):
    """Biểu tượng (i) tròn nhỏ đặt cạnh ô cài đặt khó hiểu — rê chuột vào hiện đoạn giải thích."""
    SIZE = 16

    def __init__(self, parent, text, bg=None):
        self._bg = bg or _bg_of(parent)
        super().__init__(parent, width=px(self.SIZE), height=px(self.SIZE), bg=self._bg, highlightthickness=0, bd=0,
                         cursor="question_arrow")
        self._hover = False
        self._font = theme.font(parent, 8, "bold")
        self.tooltip = Tooltip(self, text, delay=120)
        self.bind("<Enter>", lambda e: self._set_hover(True), add="+")
        self.bind("<Leave>", lambda e: self._set_hover(False), add="+")
        self._draw()

    def _set_hover(self, hover):
        self._hover = hover
        self._draw()

    def _draw(self):
        p = theme.palette()
        self.delete("all")
        c = px(self.SIZE) // 2
        fill = theme.blend(p["accent"], self._bg, 0.30 if self._hover else 0.15)
        aa_circle(self, c, c, c - 1, fill=fill, under=self._bg)
        self.create_text(c, c, text="i", fill=p["accent"], font=self._font)


def label(parent, text="", size=10, weight="normal", color="text", kind="text", bg=None, **kw):
    """Chữ theo vai trò màu (text / text2 / text3 / accent / success / warn / danger ...)."""
    p = theme.palette()
    fg = p.get(color, color)
    return tk.Label(parent, text=text, font=theme.font(parent, size, weight, kind), bg=bg or _bg_of(parent), fg=fg, **kw)


def header(parent, title, subtitle=None, size=16, bg=None, wrap=400):
    """Khối tiêu đề hộp thoại / trang: tiêu đề lớn + mô tả (ngắt dòng theo `wrap` px)."""
    box = tk.Frame(parent, bg=bg or _bg_of(parent))
    label(box, title, size=size, weight="bold", kind="display").pack(anchor="w")
    if subtitle:
        label(box, subtitle, size=10, color="text2", justify="left", wraplength=wrap).pack(anchor="w", pady=(2, 0))
    return box


def section_title(parent, text, bg=None):
    return label(parent, text, size=11, weight="bold", bg=bg)


def card(parent, padx=20, pady=16, bg_role="surface"):
    """Thẻ nội dung: khối nền phẳng (không viền) nổi nhẹ trên nền trang."""
    return tk.Frame(parent, bg=theme.palette()[bg_role], padx=padx, pady=pady)


class FormGrid(tk.Frame):
    """
    Lưới 'nhãn — ô nhập' thẳng cột. row(label, widget, hint, info) — widget tạo sẵn với cha là self.
    info: đoạn giải thích → thêm biểu tượng (i) ngay sau nhãn, rê chuột vào để đọc.
    """

    def __init__(self, parent, label_width=200, bg=None):
        super().__init__(parent, bg=bg or _bg_of(parent))
        self._r = 0
        self.grid_columnconfigure(0, minsize=label_width)
        self.grid_columnconfigure(1, weight=1)

    def row(self, text, widget=None, hint=None, ipady=4, info=None):
        if info:
            cell = tk.Frame(self, bg=_bg_of(self))
            label(cell, text, size=10, color="text2").pack(side="left")
            InfoIcon(cell, info).pack(side="left", padx=(6, 0))
            cell.grid(row=self._r, column=0, sticky="w", pady=6)
        else:
            label(self, text, size=10, color="text2").grid(row=self._r, column=0, sticky="w", pady=6)
        if widget is not None:
            widget.grid(row=self._r, column=1, sticky="w", pady=6, ipady=ipady if isinstance(widget, (tk.Entry, tk.Spinbox)) else 0)
        if hint:
            label(self, hint, size=9, color="text3").grid(row=self._r, column=2, sticky="w", padx=(10, 0))
        self._r += 1
        return widget

    def full(self, widget, pady=6):
        widget.grid(row=self._r, column=0, columnspan=3, sticky="w", pady=pady)
        self._r += 1
        return widget


# =====================================================================
# Thanh trượt & mục điều hướng
# =====================================================================
class Slider(tk.Canvas):
    """Thanh trượt 0..100 tự vẽ (track mảnh + núm tròn). on_change(int) gọi khi kéo / bấm."""
    HEIGHT, MARGIN, TRACK_R, KNOB_R = 24, 8, 3, 9

    def __init__(self, parent, value=50, on_change=None, width=260, bg=None):
        self._bg = bg or _bg_of(parent)
        super().__init__(parent, width=px(width), height=px(self.HEIGHT), bg=self._bg, highlightthickness=0, bd=0, cursor="hand2")
        self.value = max(0, min(100, int(value)))
        self.on_change = on_change
        self.bind("<Button-1>", self._on_drag)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<Configure>", lambda e: self._draw())
        self._draw()

    def _on_drag(self, e):
        margin = px(self.MARGIN)
        w = max(1, int(self.winfo_width()) - 2 * margin)
        v = int(round(max(0, min(1, (e.x - margin) / w)) * 100))
        if v != self.value:
            self.value = v
            self._draw()
            if self.on_change:
                self.on_change(v)

    def set(self, v):
        self.value = max(0, min(100, int(v)))
        self._draw()

    def _draw(self):
        p = theme.palette()
        self.delete("all")
        w = max(20, int(self.winfo_width() or self.cget("width")))
        margin, track, knob = px(self.MARGIN), px(self.TRACK_R), px(self.KNOB_R)
        x0, x1, cy = margin, w - margin, px(self.HEIGHT) // 2
        xf = x0 + (x1 - x0) * self.value / 100
        rounded_rect(self, x0, cy - track, x1, cy + track, track, fill=p["border"])
        if xf > x0 + track:
            rounded_rect(self, x0, cy - track, xf, cy + track, track, fill=p["accent"], under=p["border"])
        rounded_rect(self, xf - knob, cy - knob, xf + knob, cy + knob, knob, fill=p["surface"], outline=p["accent"], width=px(2))


class NavItem(tk.Canvas):
    """Mục điều hướng thanh bên: nền bo góc khi chọn / rê chuột."""

    def __init__(self, parent, text, command, width=196, height=36, bg=None):
        self._bg = bg or _bg_of(parent)
        width, height = px(width), px(height)
        super().__init__(parent, width=width, height=height, bg=self._bg, highlightthickness=0, bd=0, cursor="hand2")
        self.text = text
        self.command = command
        self.selected = False
        self._hover = False
        self._wd, self._ht = width, height
        self.bind("<Enter>", lambda e: self._set_hover(True))
        self.bind("<Leave>", lambda e: self._set_hover(False))
        self.bind("<Button-1>", lambda e: self.command())
        # Thanh bên hẹp hơn dự kiến (vd hiện thêm thanh cuộn ở màn phóng to) → vẽ theo bề rộng thật, nền chọn không bị cắt
        self.bind("<Configure>", self._on_resize)
        self._draw()

    def _on_resize(self, event):
        if event.width > 1 and event.width != self._wd:
            self._wd = event.width
            self._draw()

    def _set_hover(self, v):
        self._hover = v
        self._draw()

    def set_selected(self, v):
        self.selected = bool(v)
        self._draw()

    def _draw(self):
        p = theme.palette()
        self.delete("all")
        if self.selected:
            sel_bg = theme.tint("accent", 0.14, on="bg")
            rounded_rect(self, 2, 2, self._wd - 2, self._ht - 2, px(theme.RADIUS_M), fill=sel_bg)
            rounded_rect(self, px(6), px(10), px(10), self._ht - px(10), px(2), fill=p["accent"], under=sel_bg)
        elif self._hover:
            rounded_rect(self, 2, 2, self._wd - 2, self._ht - 2, px(theme.RADIUS_M), fill=theme.blend(p["border"], p["bg"], 0.5), outline="")
        nav_font = theme.font(self, 10, "bold" if self.selected else "normal")
        self.create_text(px(18), self._ht / 2 - theme.text_dy(self, nav_font), text=self.text, anchor="w",
                         font=nav_font,
                         fill=p["accent"] if self.selected else p["text"])


# =====================================================================
# Chữ số rộng đều (đồng hồ không "rung" dù font chữ số không đều)
# =====================================================================
class TabularText(tk.Canvas):
    """
    Hiển thị chuỗi giờ: mỗi chữ số nằm trong 1 ô rộng bằng chữ số rộng nhất của font.
    Dùng như Label: configure(text=..., fg=..., font=...) và cget("text").
    """

    def __init__(self, parent, text="", font=None, fg="#000000", bg=None, padx=2):
        super().__init__(parent, bg=bg or _bg_of(parent), highlightthickness=0, bd=0)
        self._text = text
        self._fg = fg
        self._font_spec = font
        self._padx = padx
        self._make_font()
        self._draw()

    def _make_font(self):
        self._font = tkfont.Font(root=self, font=self._font_spec)
        self._digit_w = max(self._font.measure(d) for d in "0123456789")
        m = self._font.metrics()
        self._h = m["linespace"]
        self._char_w = {}

    def _cell_w(self, ch):
        if ch.isdigit():
            return self._digit_w
        if ch not in self._char_w:
            self._char_w[ch] = self._font.measure(ch)
        return self._char_w[ch]

    def _draw(self):
        self.delete("all")
        x = self._padx
        cells = []
        for ch in self._text:
            w = self._cell_w(ch)
            cells.append((ch, x, w))
            x += w
        # Chữ số không có phần đuôi dưới → bỏ bớt khoảng trống dưới chân & đẩy chữ lên cho cân giữa
        dy = theme.text_dy(self, self._font)
        tk.Canvas.configure(self, width=x + self._padx, height=self._h - dy)
        for ch, cx, w in cells:
            self.create_text(cx + w / 2, self._h / 2 - dy, text=ch, font=self._font, fill=self._fg)

    def configure(self, cnf=None, **kw):
        changed = False
        if "text" in kw:
            t = kw.pop("text")
            if t != self._text:
                self._text, changed = t, True
        if "fg" in kw:
            f = kw.pop("fg")
            if f != self._fg:
                self._fg, changed = f, True
        if "font" in kw:
            self._font_spec = kw.pop("font")
            self._make_font()
            changed = True
        if cnf or kw:
            tk.Canvas.configure(self, cnf, **kw)
        if changed:
            self._draw()

    config = configure

    def cget(self, key):
        if key == "text":
            return self._text
        if key == "fg":
            return self._fg
        if key == "font":
            return self._font_spec
        return tk.Canvas.cget(self, key)


# =====================================================================
# Vùng cuộn
# =====================================================================
class ScrollFrame(tk.Frame):
    """Vùng cuộn dọc. Đặt nội dung vào .inner; gọi bind_wheel() sau khi dựng xong nội dung."""

    def __init__(self, parent, bg=None):
        bg = bg or _bg_of(parent)
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self._on_scroll)
        self.vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))

    def _on_scroll(self, first, last):
        # Ẩn thanh cuộn khi nội dung vừa khung
        self.vsb.set(first, last)
        if float(first) <= 0.0 and float(last) >= 1.0:
            self.vsb.pack_forget()
        elif not self.vsb.winfo_ismapped():
            self.vsb.pack(side="right", fill="y", before=self.canvas)

    def bind_wheel(self):
        """Gắn lăn chuột cho mọi widget con CHƯA gắn (gọi lại nhiều lần không bị cuộn gấp đôi)."""
        if not hasattr(self, "_wheel_bound"):
            self._wheel_bound = set()

        def _on_wheel(event):
            if self.vsb.winfo_ismapped():
                self.canvas.yview_scroll(int(-event.delta / 120) or (-1 if event.delta > 0 else 1), "units")
            return "break"

        stack = [self.canvas, self.inner]
        while stack:
            w = stack.pop()
            key = str(w)
            if key not in self._wheel_bound:
                self._wheel_bound.add(key)
                w.bind("<MouseWheel>", _on_wheel, add="+")
            stack.extend(w.winfo_children())

    def scroll_top(self):
        self.canvas.yview_moveto(0)


class _TallBody(tk.Frame):
    """Khung cuộn cho hộp thoại cao hơn màn hình (vd màn hình 1080p để tỉ lệ 150%): không để mất hàng nút cuối."""

    def __init__(self, win, body):
        super().__init__(win, bg=body.cget("bg"))
        self.canvas = tk.Canvas(self, bg=body.cget("bg"), highlightthickness=0, bd=0, yscrollincrement=px(20))
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.vsb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        body.pack_forget()
        self.pack(fill="both", expand=True)
        self._item = self.canvas.create_window((0, 0), window=body, anchor="nw")
        body.lift()      # body tạo trước canvas nên đang nằm dưới
        self._body_bind = body.bind("<Configure>", self._on_body_resized, add="+")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._item, width=e.width))
        # Gắn vào cửa sổ: lăn chuột ở bất kỳ đâu trong hộp thoại cũng cuộn
        win.bind("<MouseWheel>", self._on_wheel)

    def _on_body_resized(self, _event):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_wheel(self, event):
        self.canvas.yview_scroll(-3 if event.delta > 0 else 3, "units")

    def release(self, body):
        """Trả `body` về nằm thẳng trong cửa sổ (nội dung đã ngắn lại, vừa màn hình)."""
        self.master.unbind("<MouseWheel>")
        body.unbind("<Configure>", self._body_bind)
        self.canvas.delete(self._item)
        self.destroy()
        body.pack(fill="both", expand=True)


TITLE_BAR_H = 40      # thanh tiêu đề + viền cửa sổ, theo màn hình 100%


def fit_window(win, body, min_width=0, center=False):
    """
    Co giãn cửa sổ theo nội dung `body`. Cao quá màn hình thì chỉ cao bằng màn hình và cho cuộn.
    center=False: giữ nguyên vị trí cửa sổ.
    """
    win.update_idletasks()
    w, h = max(body.winfo_reqwidth(), min_width), body.winfo_reqheight()
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    anchor = (sw // 2, sh // 2) if center else (win.winfo_x() + w // 2, win.winfo_y() + px(20))
    _left, top, _right, bottom = get_monitor_work_area(*anchor)
    max_h = bottom - top - px(TITLE_BAR_H)

    scroller = getattr(win, "tall_body", None)
    if scroller is not None and not scroller.winfo_exists():
        scroller = win.tall_body = None      # nội dung vừa được dựng lại từ đầu
    if h > max_h:
        if scroller is None:
            scroller = win.tall_body = _TallBody(win, body)
        w, h = w + scroller.vsb.winfo_reqwidth(), max_h
    elif scroller is not None:
        scroller.release(body)
        win.tall_body = None

    if center:
        win.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(top, (sh - h) // 2 - px(20))}")
    elif win.winfo_y() + h > bottom - px(TITLE_BAR_H) and win.winfo_viewable():
        # Vừa dài thêm mà tràn khỏi đáy màn hình → kéo lên cho đủ chỗ
        win.geometry(f"{w}x{h}+{win.winfo_x()}+{max(top, bottom - h - px(TITLE_BAR_H))}")
    else:
        win.geometry(f"{w}x{h}")


def drop_body(win, body):
    """Hủy nội dung cũ trước khi dựng lại (kèm khung cuộn nếu có)."""
    scroller = getattr(win, "tall_body", None)
    if scroller is not None:
        win.unbind("<MouseWheel>")
        scroller.destroy()
        win.tall_body = None
    if body is not None:
        body.destroy()


# =====================================================================
# Khuôn hộp thoại chung
# =====================================================================
class ThemedDialog(tk.Toplevel):
    """
    Hộp thoại theo theme: lớp con viết build(body) để dựng nội dung.
    - show(): dựng, căn giữa màn hình, thanh tiêu đề sáng/tối + bo góc, hiện mờ dần.
    - Đổi chế độ sáng/tối: tự dựng lại (get_state/set_state để giữ chữ đang nhập).
    """
    PAD_X, PAD_Y = 24, 20

    def __init__(self, master, title, width=None, topmost=True, resizable=False, close_on_escape=True):
        real = getattr(master, "root", master)
        super().__init__(real)
        self.withdraw()
        self.title(title)
        if topmost:
            self.attributes("-topmost", True)
        self.resizable(resizable, resizable)
        self._min_width = width
        self.body = None
        self._theme_token = theme.subscribe(self._on_theme_changed)
        self.bind("<Destroy>", self._on_destroy_evt, add="+")
        if close_on_escape:
            self.bind("<Escape>", lambda e: self.close())

    # ---- lớp con ghi đè ----
    def build(self, body):
        raise NotImplementedError

    def get_state(self):
        return None

    def set_state(self, state):
        pass

    def close(self):
        try:
            self.destroy()
        except Exception:
            pass

    # ---- tiện ích ----
    @property
    def p(self):
        return theme.palette()

    def font(self, size=10, weight="normal", kind="text"):
        return theme.font(self, size, weight, kind)

    def footer(self, parent=None, pady=(20, 0)):
        """Hàng nút dưới cùng (căn phải) — pack nút với side='right'."""
        f = tk.Frame(parent or self.body, bg=_bg_of(parent or self.body))
        f.pack(fill="x", side="bottom", pady=pady)
        return f

    # ---- dựng / hiện ----
    def _build_all(self):
        p = theme.palette()
        drop_body(self, self.body)
        self.configure(bg=p["surface"])
        self.body = tk.Frame(self, bg=p["surface"], padx=self.PAD_X, pady=self.PAD_Y)
        self.body.pack(fill="both", expand=True)
        self.build(self.body)

    def _fit(self, center=False):
        fit_window(self, self.body, px(self._min_width or 0), center)

    def refit(self):
        """Gọi khi nội dung đổi kích thước (thêm / bớt dòng) — giữ nguyên vị trí cửa sổ."""
        self._fit(center=False)

    def show(self, focus_widget=None, fade=True):
        self._build_all()
        self._fit(center=True)
        if fade:
            try:
                self.attributes("-alpha", 0.0)
            except Exception:
                fade = False
        self.deiconify()
        theme.apply_window_chrome(self)
        self.lift()
        try:
            self.focus_force()
            if focus_widget is not None:
                focus_widget.focus_set()
        except Exception:
            pass
        if fade:
            self._fade_in()

    def _fade_in(self, step=0, steps=7):
        try:
            if not self.winfo_exists():
                return
            a = (step + 1) / steps
            self.attributes("-alpha", 1 - (1 - a) ** 2)
            if step + 1 < steps:
                self.after(16, lambda: self._fade_in(step + 1, steps))
        except Exception:
            pass

    def _on_theme_changed(self):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        state = None
        try:
            state = self.get_state()
        except Exception:
            log_exception_throttled(source="DialogState")
        self._build_all()
        try:
            self.set_state(state)
        except Exception:
            log_exception_throttled(source="DialogState")
        self.refit()
        theme.apply_window_chrome(self)

    def _on_destroy_evt(self, event):
        if event.widget is self:
            theme.unsubscribe(self._theme_token)
