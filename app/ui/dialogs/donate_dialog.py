"""
Donate Dialog — hộp thoại "Ủng hộ tác giả".

- Mã QR: đọc app/assets/donate/qr.png (nếu có), tự thu nhỏ cho vừa khung.
- Thông tin chuyển khoản & các liên kết (Momo, Ko-fi...) lấy từ DONATE_INFO trong app/constants.py;
  dòng nào để trống thì ẩn. Nút "Tặng sao trên GitHub" luôn hiện.
"""
import math
import os
import tkinter as tk
import webbrowser

from app.config import BUNDLE_DIR
from app.constants import DONATE_INFO, GITHUB_REPO_URL
from app.messages import DONATE_TEXTS
from app.ui.dpi import px
from app.ui.widgets import RoundedButton, ThemedDialog, header, label

QR_PATH = os.path.join(BUNDLE_DIR, "app", "assets", "donate", "qr.png")
QR_MAX_SIZE = 220   # px — cạnh lớn nhất của ảnh QR sau khi thu nhỏ
CONTENT_WIDTH = 352  # px — bề ngang vùng nội dung (cửa sổ 400 − lề 2 × 24), các nút dàn đều theo đây

# (khóa trong DONATE_INFO, có nút Sao chép không)
_BANK_ROWS = [
    ("bank_name", False),
    ("account_number", True),
    ("account_name", False),
    ("transfer_note", True),
]


def _scale_ratio(size, max_size, max_zoom=5):
    """Tỉ lệ thu nhỏ dạng (zoom, subsample) số nguyên sao cho size * zoom / subsample ≤ max_size, gần nhất."""
    if size <= max_size:
        return 1, 1
    best = (1, math.ceil(size / max_size))
    for zoom in range(1, max_zoom + 1):
        if size * zoom > 2000:   # ảnh gốc to thì đừng phóng tạm lên quá lớn (tốn RAM) — subsample thẳng là đủ
            break
        sub = math.ceil(size * zoom / max_size)
        if zoom / sub > best[0] / best[1]:
            best = (zoom, sub)
    return best


def load_qr_image(master, max_size=QR_MAX_SIZE):
    """Đọc qr.png, thu nhỏ cho cạnh lớn nhất ≤ max_size (Tk chỉ có zoom / subsample số nguyên
    nên ghép 2 phép cho tỉ lệ lẻ, vd 4/5). Không có file / lỗi → None.

    Dùng chung cho hộp thoại Ủng hộ và hộp thoại Pro. Người gọi phải giữ tham chiếu ảnh trả về,
    không thì Tk xóa ảnh.
    """
    if not os.path.isfile(QR_PATH):
        return None
    try:
        img = tk.PhotoImage(master=master, file=QR_PATH)
        zoom, sub = _scale_ratio(max(img.width(), img.height()), px(max_size))
        if zoom > 1:
            img = img.zoom(zoom, zoom)
        return img.subsample(sub, sub) if sub > 1 else img
    except Exception:
        return None


def has_payment_info(info=None):
    """Có ít nhất 1 cách chuyển tiền (QR / số tài khoản / liên kết) đã được điền."""
    info = info or DONATE_INFO
    return (
        os.path.isfile(QR_PATH)
        or bool((info.get("account_number") or "").strip())
        or any((url or "").strip() for _lbl, url in info.get("links", []))
    )


class DonateDialog(ThemedDialog):
    def __init__(self, master):
        super().__init__(master, DONATE_TEXTS["title"], width=400)
        self._qr_image = None   # giữ tham chiếu PhotoImage, không thì Tk xóa ảnh
        self._copy_buttons = []
        self.show()

    # ---------------- Dựng nội dung ----------------
    def build(self, body):
        header(body, DONATE_TEXTS["header"], DONATE_TEXTS["subtitle"], wrap=350).pack(anchor="w", fill="x")

        if not has_payment_info():
            label(body, DONATE_TEXTS["no_payment"], size=10, color="text2",
                  wraplength=350, justify="left").pack(anchor="w", pady=(14, 0))
        else:
            self._build_qr(body)
            self._build_bank_rows(body)
            self._build_links(body)

        RoundedButton(body, DONATE_TEXTS["github_star"], variant="secondary", height=36, width=CONTENT_WIDTH,
                      command=lambda: self._open(GITHUB_REPO_URL)).pack(anchor="w", pady=(12, 0))
        label(body, DONATE_TEXTS["thanks"], size=10, color="text3").pack(anchor="center", pady=(12, 0))

        foot = self.footer()
        RoundedButton(foot, DONATE_TEXTS["close"], command=self.close, variant="primary", height=38).pack(side="right")

    def _build_qr(self, body):
        img = self._load_qr()
        if img is None:
            return
        # Luôn đặt QR trên khung trắng: máy quét cần viền sáng, giao diện tối cũng quét được
        frame = tk.Frame(body, bg="#FFFFFF", padx=10, pady=10)
        frame.pack(anchor="center", pady=(16, 6))
        tk.Label(frame, image=img, bg="#FFFFFF", bd=0).pack()
        label(body, DONATE_TEXTS["qr_caption"], size=9, color="text3").pack(anchor="center")

    def _build_bank_rows(self, body):
        rows = [(key, copyable, (DONATE_INFO.get(key) or "").strip()) for key, copyable in _BANK_ROWS]
        # Chỉ có nội dung chuyển khoản mà không có số tài khoản thì không cần hiện
        if not any(value for key, _c, value in rows if key != "transfer_note"):
            return
        box = tk.Frame(body, bg=self.p["surface2"], padx=14, pady=10)
        box.pack(fill="x", pady=(14, 0))
        box.columnconfigure(1, weight=1)
        for r, (key, copyable, value) in enumerate(row for row in rows if row[2]):
            label(box, DONATE_TEXTS[key], size=9, color="text3").grid(row=r, column=0, sticky="w", pady=3)
            label(box, value, size=10, weight="bold").grid(row=r, column=1, sticky="w", padx=(12, 8), pady=3)
            if copyable:
                btn = RoundedButton(box, DONATE_TEXTS["copy"], variant="ghost", height=26, font_size=9)
                btn.command = lambda v=value, b=btn: self._copy(v, b)
                btn.grid(row=r, column=2, sticky="e")
                self._copy_buttons.append(btn)

    def _build_links(self, body):
        links = [(lbl, url.strip()) for lbl, url in DONATE_INFO.get("links", []) if (url or "").strip()]
        if not links:
            return
        row = tk.Frame(body, bg=self.p["surface"])
        row.pack(anchor="w", pady=(12, 0))
        gap = 8
        btn_w = (CONTENT_WIDTH - gap * (len(links) - 1)) // len(links)   # chia đều bề ngang
        for i, (lbl, url) in enumerate(links):
            RoundedButton(row, lbl, variant="primary", height=36, width=btn_w,
                          command=lambda u=url: self._open(u)).pack(side="left", padx=(0 if i == 0 else gap, 0))

    # ---------------- Tiện ích ----------------
    def _load_qr(self):
        """Ảnh QR (đọc 1 lần rồi giữ lại cho các lần dựng lại giao diện)."""
        if self._qr_image is None:
            self._qr_image = load_qr_image(self)
        return self._qr_image

    def _copy(self, value, button):
        try:
            self.clipboard_clear()
            self.clipboard_append(value)
            button.set_text(DONATE_TEXTS["copied"])
            self.after(1500, lambda: self._reset_copy_text(button))
        except Exception:
            pass

    @staticmethod
    def _reset_copy_text(button):
        try:
            if button.winfo_exists():
                button.set_text(DONATE_TEXTS["copy"])
        except Exception:
            pass

    @staticmethod
    def _open(url):
        try:
            webbrowser.open(url)
        except Exception:
            pass
