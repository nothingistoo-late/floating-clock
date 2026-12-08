"""
Pro Dialog — hộp thoại "Floating Clock Pro": giới thiệu tính năng Pro, cách mua, nhập / gỡ key bản quyền.

- Chưa có Pro: danh sách tính năng + thông tin chuyển khoản (lấy từ DONATE_INFO) + ô dán key.
- Đã có Pro: hiện tên người mua, ngày mua, nút gỡ key.
- reason: mở từ 1 tính năng đang khóa → hiện dòng nhắc "X là tính năng Pro".
"""
import tkinter as tk
import webbrowser
from tkinter import messagebox

from app.constants import DONATE_INFO, PRO_INFO
from app.core.license import LicenseError
from app.messages import PRO_TEXTS
from app.ui import theme
from app.ui.dialogs.donate_dialog import load_qr_image
from app.ui.widgets import RoundedButton, ThemedDialog, format_thousands, header, label

# Bố cục 2 cột (trái: tính năng — phải: mua / nhập key) cho hộp thoại thấp, vừa màn hình laptop
LEFT_W = 290
RIGHT_W = 330
GAP = 28
WRAP = LEFT_W + GAP + RIGHT_W
QR_SIZE = 160   # px — cạnh lớn nhất của mã QR chuyển khoản


def _price_text():
    return f"{format_thousands(PRO_INFO.get('price', 0))}đ"


class ProDialog(ThemedDialog):
    def __init__(self, app, reason=None):
        super().__init__(app, PRO_TEXTS["title"], width=WRAP + 2 * ThemedDialog.PAD_X)
        self.app = app
        self.license = app.license
        self.reason = reason
        self._key_text = None
        self._error_label = None
        self._copy_buttons = []
        self._qr_image = None   # giữ tham chiếu PhotoImage, không thì Tk xóa ảnh
        self.show()

    # ---------------- Giữ chữ đang gõ khi đổi Sáng / Tối ----------------
    def get_state(self):
        if self._key_text is not None:
            try:
                return self._key_text.get("1.0", "end").strip()
            except tk.TclError:
                pass
        return None

    def set_state(self, state):
        if state and self._key_text is not None:
            self._key_text.insert("1.0", state)

    # ---------------- Dựng nội dung ----------------
    def build(self, body):
        header(body, PRO_TEXTS["header"], PRO_TEXTS["subtitle"], wrap=WRAP).pack(anchor="w", fill="x")
        if self.reason and not self.license.is_pro:
            box = tk.Frame(body, bg=theme.tint("warn", 0.16), padx=12, pady=8)
            box.pack(fill="x", pady=(12, 0))
            label(box, PRO_TEXTS["locked_reason"].format(feature=self.reason), size=10, weight="bold",
                  wraplength=WRAP - 24, justify="left").pack(anchor="w")

        cols = tk.Frame(body, bg=self.p["surface"])
        cols.pack(fill="x", pady=(14, 0))
        left = tk.Frame(cols, bg=self.p["surface"], width=LEFT_W)
        left.pack(side="left", anchor="n")
        right = tk.Frame(cols, bg=self.p["surface"], width=RIGHT_W)
        right.pack(side="left", anchor="n", padx=(GAP, 0))
        self._build_features(left)
        if self.license.is_pro:
            self._build_owner(right)
        else:
            self._build_qr(left)   # cột trái thấp hơn cột phải → đặt QR ở đây cho hộp thoại khỏi cao thêm
            self._build_purchase(right)
            self._build_key_entry(right)

        foot = self.footer()
        RoundedButton(foot, PRO_TEXTS["close"], command=self.close, variant="secondary", height=38).pack(side="right")

    def _build_owner(self, body):
        info = self.license.info
        box = tk.Frame(body, bg=self.p["surface2"], padx=14, pady=12)
        box.pack(fill="x")
        label(box, PRO_TEXTS["activated_title"], size=12, weight="bold", color="success").pack(anchor="w")
        grid = tk.Frame(box, bg=self.p["surface2"])
        grid.pack(anchor="w", pady=(8, 0))
        rows = [(PRO_TEXTS["owner"], info.name or "—"), ("Email", info.email or "—"), (PRO_TEXTS["issued"], info.issued or "—")]
        for r, (k, v) in enumerate(rows):
            label(grid, k, size=9, color="text3").grid(row=r, column=0, sticky="w", pady=2)
            label(grid, v, size=10, weight="bold").grid(row=r, column=1, sticky="w", padx=(12, 0), pady=2)
        label(box, PRO_TEXTS["thanks"], size=10, color="text2").pack(anchor="w", pady=(8, 0))
        RoundedButton(box, PRO_TEXTS["deactivate"], variant="ghost", height=30, font_size=9,
                      command=self._deactivate).pack(anchor="w", pady=(6, 0))

    def _build_features(self, body):
        wrap = tk.Frame(body, bg=self.p["surface"])
        wrap.pack(fill="x")
        for title, desc in PRO_TEXTS["features"]:
            row = tk.Frame(wrap, bg=self.p["surface"])
            row.pack(fill="x", pady=(0, 8))
            dot = tk.Canvas(row, width=10, height=10, bg=self.p["surface"], highlightthickness=0, bd=0)
            dot.create_oval(1, 1, 9, 9, fill=self.p["accent"], outline="")
            dot.pack(side="left", anchor="n", pady=(6, 0), padx=(0, 10))
            col = tk.Frame(row, bg=self.p["surface"])
            col.pack(side="left", fill="x", expand=True)
            label(col, title, size=11, weight="bold", wraplength=LEFT_W - 20, justify="left").pack(anchor="w")
            label(col, desc, size=9, color="text2", wraplength=LEFT_W - 20, justify="left").pack(anchor="w")

    def _build_qr(self, body):
        """Mã QR chuyển khoản (app/assets/donate/qr.png — dùng chung với hộp thoại Ủng hộ). Không có ảnh thì bỏ qua."""
        if self._qr_image is None:
            self._qr_image = load_qr_image(self, QR_SIZE)
        if self._qr_image is None:
            return
        # Luôn đặt QR trên khung trắng: máy quét cần viền sáng, giao diện tối cũng quét được
        frame = tk.Frame(body, bg="#FFFFFF", padx=8, pady=8)
        frame.pack(anchor="center", pady=(4, 4))
        tk.Label(frame, image=self._qr_image, bg="#FFFFFF", bd=0).pack()
        label(body, PRO_TEXTS["qr_caption"].format(price=_price_text()), size=9, color="text3",
              wraplength=LEFT_W, justify="center").pack(anchor="center")

    def _build_purchase(self, body):
        label(body, PRO_TEXTS["how_title"], size=11, weight="bold").pack(anchor="w")
        prefix = PRO_INFO.get("transfer_prefix", "FCPRO")
        label(body, PRO_TEXTS["how_steps"].format(price=_price_text(), prefix=prefix), size=9, color="text2",
              justify="left", wraplength=RIGHT_W).pack(anchor="w", pady=(4, 0))

        acc = (DONATE_INFO.get("account_number") or "").strip()
        if not acc:
            label(body, PRO_TEXTS["no_payment"], size=10, color="text2", wraplength=RIGHT_W,
                  justify="left").pack(anchor="w", pady=(8, 0))
        else:
            box = tk.Frame(body, bg=self.p["surface2"], padx=12, pady=8)
            box.pack(fill="x", pady=(8, 0))
            box.columnconfigure(1, weight=1)
            rows = [
                (PRO_TEXTS["bank_name"], (DONATE_INFO.get("bank_name") or "").strip(), False),
                (PRO_TEXTS["account_number"], acc, True),
                (PRO_TEXTS["account_name"], (DONATE_INFO.get("account_name") or "").strip(), False),
                (PRO_TEXTS["amount"], _price_text(), False),
            ]
            for r, (k, v, copyable) in enumerate(row for row in rows if row[1]):
                label(box, k, size=9, color="text3").grid(row=r, column=0, sticky="w", pady=2)
                label(box, v, size=10, weight="bold").grid(row=r, column=1, sticky="w", padx=(10, 6), pady=2)
                if copyable:
                    btn = RoundedButton(box, PRO_TEXTS["copy"], variant="ghost", height=26, font_size=9)
                    btn.command = lambda val=v, b=btn: self._copy(val, b)
                    btn.grid(row=r, column=2, sticky="e")

        links = [(lbl, url.strip()) for lbl, url in PRO_INFO.get("contact_links", []) if (url or "").strip()]
        if links:
            row = tk.Frame(body, bg=self.p["surface"])
            row.pack(anchor="w", pady=(10, 0))
            for i, (lbl, url) in enumerate(links):
                RoundedButton(row, lbl, variant="secondary", height=32,
                              command=lambda u=url: self._open(u)).pack(side="left", padx=(0 if i == 0 else 8, 0))

    def _build_key_entry(self, body):
        title = tk.Frame(body, bg=self.p["surface"])
        title.pack(fill="x", pady=(12, 0))
        label(title, PRO_TEXTS["key_label"], size=11, weight="bold").pack(side="left")
        label(title, PRO_TEXTS["key_hint"], size=9, color="text3").pack(side="left", padx=(8, 0))
        frame = tk.Frame(body, bg=self.p["border"], padx=1, pady=1)
        frame.pack(fill="x", pady=(6, 0))
        self._key_text = tk.Text(
            frame, width=10, height=3, wrap="char", bd=0, relief="flat", highlightthickness=0, padx=10, pady=8,
            font=("Consolas", 10),
            bg=self.p["surface2"], fg=self.p["text"], insertbackground=self.p["text"],
        )
        self._key_text.pack(fill="x")
        self._key_text.bind("<Return>", lambda e: (self._activate(), "break")[1])
        self._error_label = label(body, "", size=9, color="danger", wraplength=RIGHT_W, justify="left")
        self._error_label.pack(anchor="w", pady=(4, 0))
        RoundedButton(body, PRO_TEXTS["activate"], variant="primary", height=38, width=RIGHT_W,
                      command=self._activate).pack(anchor="w", pady=(4, 0))

    # ---------------- Hành động ----------------
    def _activate(self):
        text = self._key_text.get("1.0", "end") if self._key_text is not None else ""
        try:
            self.license.activate(text)
        except LicenseError as e:
            if self._error_label is not None:
                self._error_label.configure(text=str(e))
                self.refit()   # thông báo lỗi dài thêm 1-2 dòng → nới cửa sổ cho khỏi che nút
            return
        self._key_text = None
        self._build_all()
        self.refit()
        try:
            self.app.show_mascot_speech_bubble(PRO_TEXTS["activated_toast"])
        except Exception:
            pass

    def _deactivate(self):
        if not messagebox.askyesno(PRO_TEXTS["title"], PRO_TEXTS["deactivate_confirm"], parent=self):
            return
        self.license.deactivate()
        self._build_all()
        self.refit()

    def _copy(self, value, button):
        try:
            self.clipboard_clear()
            self.clipboard_append(value)
            button.set_text(PRO_TEXTS["copied"])
            self.after(1500, lambda: button.winfo_exists() and button.set_text(PRO_TEXTS["copy"]))
        except Exception:
            pass

    @staticmethod
    def _open(url):
        try:
            webbrowser.open(url)
        except Exception:
            pass
