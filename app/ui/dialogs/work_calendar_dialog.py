"""
Dialog Lịch đi làm — tick sẵn các ngày đi làm theo lịch cố định, bấm vào ngày nào để đổi Đi làm ⇄ Nghỉ.

- Xem theo KỲ LƯƠNG: tháng dương (1 → cuối tháng) hoặc chu kỳ ngày lương (vd: 10/11 → 09/12),
  kỳ trải qua 2 tháng vẫn nằm gọn trong 1 lưới; ngày ngoài kỳ được làm mờ.
- Lương ngày = Lương tháng ÷ số ngày đi làm cố định của kỳ → nghỉ ngày nào bị trừ đúng ngày đó,
  làm thêm ngày nào (vd: thứ 7) được cộng thêm 1 ngày công.
- Giao diện theo bộ quy chuẩn app/ui/theme.py (Sáng mềm / Than chì), đổi sáng tối là vẽ lại ngay.
"""
import tkinter as tk
from datetime import date, timedelta

from app.core.work_calendar import (
    STATUS_HOLIDAY,
    STATUS_WORK,
    WEEKDAY_LABELS,
    adjacent_period,
    get_day_status,
    get_salary_period,
    get_work_weekdays,
    reset_range,
    set_work_weekdays,
    summarize_days,
    toggle_day,
)
from app.ui import theme
from app.ui.widgets import RoundedButton, aa_circle, rounded_rect

CONTENT_W = 560      # bề rộng vùng nội dung (px)
PAD_X, PAD_Y = 24, 20
CELL_H, CELL_GAP = 46, 6
HEADER_H = 24


def _vnd(n):
    return f"{int(round(n)):,} đ".replace(",", ".")


class WorkCalendarDialog(tk.Toplevel):
    def __init__(self, master_app, on_change=None):
        super().__init__(master_app.root)
        self.withdraw()
        self.app = master_app
        self.on_change = on_change
        self.title("Lịch đi làm")
        self.attributes("-topmost", True)
        self.resizable(False, False)

        self.period = get_salary_period(date.today(), self.app.config)
        self.body = None
        self._theme_token = theme.subscribe(self._on_theme_changed)
        self.bind("<Destroy>", self._on_destroy, add="+")

        self._build()
        self._place_center()
        self.deiconify()
        theme.apply_window_chrome(self)
        self.lift()
        self.focus_force()

    # ================= Dựng giao diện =================
    def _build(self):
        p = theme.palette()
        if self.body is not None:
            self.body.destroy()
        self.configure(bg=p["surface"])
        self.body = body = tk.Frame(self, bg=p["surface"], padx=PAD_X, pady=PAD_Y)
        body.pack(fill="both", expand=True)
        f = lambda size, weight="normal", kind="text": theme.font(self, size, weight, kind)

        # --- Đầu: tiêu đề + nút sáng / tối ---
        head = tk.Frame(body, bg=p["surface"])
        head.pack(fill="x")
        titles = tk.Frame(head, bg=p["surface"])
        titles.pack(side="left", fill="x", expand=True)
        tk.Label(titles, text="Lịch đi làm", font=f(16, "bold", "display"), bg=p["surface"], fg=p["text"]).pack(anchor="w")
        tk.Label(titles, text="Bấm vào một ngày để đổi Đi làm / Nghỉ", font=f(10), bg=p["surface"], fg=p["text2"]).pack(anchor="w")
        RoundedButton(
            head, "Chế độ sáng" if theme.is_dark() else "Chế độ tối", command=theme.toggle,
            variant="secondary", bg=p["surface"], height=32, font_size=9,
        ).pack(side="right", anchor="n")

        # --- Lịch cố định hằng tuần ---
        tk.Label(body, text="Đi làm cố định hằng tuần", font=f(9, "bold"), bg=p["surface"], fg=p["text3"]).pack(anchor="w", pady=(16, 6))
        self.chips = tk.Canvas(body, width=CONTENT_W, height=32, bg=p["surface"], highlightthickness=0, bd=0)
        self.chips.pack(anchor="w")

        # --- Điều hướng kỳ ---
        nav = tk.Frame(body, bg=p["surface"])
        nav.pack(fill="x", pady=(16, 8))
        RoundedButton(nav, "‹", command=lambda: self._shift(-1), variant="ghost", bg=p["surface"], width=36, height=32, font_size=14).pack(side="left")
        self.lbl_period = tk.Label(nav, text="", font=f(12, "bold"), bg=p["surface"], fg=p["text"])
        self.lbl_period.pack(side="left", expand=True)
        self.btn_current = RoundedButton(nav, "Kỳ hiện tại", command=self._go_current, variant="secondary", bg=p["surface"], height=32, font_size=9)
        self.btn_current.pack(side="right", padx=(8, 0))
        RoundedButton(nav, "›", command=lambda: self._shift(1), variant="ghost", bg=p["surface"], width=36, height=32, font_size=14).pack(side="right")

        # --- Lưới ngày ---
        self.grid = tk.Canvas(body, width=CONTENT_W, height=200, bg=p["surface"], highlightthickness=0, bd=0)
        self.grid.pack(anchor="w")

        # --- Ô thống kê ---
        self.tiles = tk.Canvas(body, width=CONTENT_W, height=64, bg=p["surface"], highlightthickness=0, bd=0)
        self.tiles.pack(anchor="w", pady=(14, 0))

        # --- Ước tính + nút ---
        foot = tk.Frame(body, bg=p["surface"])
        foot.pack(fill="x", pady=(18, 0))
        est = tk.Frame(foot, bg=p["surface"])
        est.pack(side="left")
        tk.Label(est, text="Ước tính kỳ này", font=f(10), bg=p["surface"], fg=p["text2"]).pack(anchor="w")
        self.lbl_estimate = tk.Label(est, text="", font=f(22, "bold", "display"), bg=p["surface"], fg=p["text"])
        self.lbl_estimate.pack(anchor="w")
        self.lbl_daily = tk.Label(est, text="", font=f(9), bg=p["surface"], fg=p["text3"])
        self.lbl_daily.pack(anchor="w")
        RoundedButton(foot, "Xong", command=self.destroy, variant="primary", bg=p["surface"], width=96, height=36).pack(side="right", anchor="s")
        RoundedButton(foot, "Đặt lại kỳ", command=self._reset_period, variant="ghost", bg=p["surface"], height=36).pack(side="right", anchor="s", padx=(0, 6))

        self._render()

    def _place_center(self):
        self.update_idletasks()
        w, h = self.winfo_reqwidth(), self.winfo_reqheight()
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{w}x{h}+{(sw - w) // 2}+{max(0, (sh - h) // 2)}")

    # ================= Vẽ phần động =================
    def _render(self):
        cfg = self.app.config
        start, end, _label = self.period
        if cfg.get("salary", {}).get("calc_cycle", "calendar_month") == "payday_cycle":
            period_txt = f"Kỳ lương {start.strftime('%d/%m')} – {end.strftime('%d/%m/%Y')}"
        else:
            period_txt = f"Tháng {start.month:02d}/{start.year}"
        self.lbl_period.configure(text=period_txt)
        is_current = start <= date.today() <= end
        self.btn_current.set_enabled(not is_current)

        self._draw_chips()
        self._draw_grid()
        self._draw_summary()

    def _draw_chips(self):
        p = theme.palette()
        c = self.chips
        c.delete("all")
        weekdays = get_work_weekdays(self.app.config)
        for i, lbl in enumerate(WEEKDAY_LABELS):
            x = i * 48
            on = i in weekdays
            tag = f"chip{i}"
            rounded_rect(c, x + 1, 1, x + 41, 31, 15,
                         fill=theme.tint("accent", 0.14) if on else p["surface2"],
                         outline=p["accent"] if on else p["border"], tags=(tag,))
            chip_font = theme.font(self, 9, "bold" if on else "normal")
            c.create_text(x + 21, 16 - theme.text_dy(self, chip_font), text=lbl, font=chip_font,
                          fill=p["accent"] if on else p["text3"], tags=(tag,))
            c.tag_bind(tag, "<Button-1>", lambda e, d=i: self._toggle_weekday(d))
            c.tag_bind(tag, "<Enter>", lambda e: c.configure(cursor="hand2"))
            c.tag_bind(tag, "<Leave>", lambda e: c.configure(cursor=""))

    def _draw_grid(self):
        p = theme.palette()
        cfg = self.app.config
        c = self.grid
        c.delete("all")
        start, end, _ = self.period
        weekdays = get_work_weekdays(cfg)
        today = date.today()

        first = start - timedelta(days=start.weekday())
        last = end + timedelta(days=6 - end.weekday())
        rows = ((last - first).days + 1) // 7
        cw = (CONTENT_W - 6 * CELL_GAP) / 7
        c.configure(height=HEADER_H + rows * (CELL_H + CELL_GAP) - CELL_GAP)

        for i, lbl in enumerate(WEEKDAY_LABELS):
            c.create_text(i * (cw + CELL_GAP) + cw / 2, HEADER_H / 2 - 2, text=lbl,
                          font=theme.font(self, 9, "bold"), fill=p["text3"])

        f_num = theme.font(self, 10)
        f_num_b = theme.font(self, 10, "bold")
        f_tag = theme.font(self, 9)
        d = first
        while d <= last:
            col = d.weekday()
            row = (d - first).days // 7
            x = col * (cw + CELL_GAP)
            y = HEADER_H + row * (CELL_H + CELL_GAP)
            in_period = start <= d <= end
            planned = col in weekdays
            status = get_day_status(d, cfg, weekdays) if in_period else None
            tag_txt, dot = "", False

            if not in_period:
                fill, fg = p["surface2"], theme.blend(p["text3"], p["surface2"], 0.55)
            elif status == STATUS_HOLIDAY:
                fill, fg, tag_txt = theme.tint("warn", 0.18), p["warn"], "lễ"
            elif status == STATUS_WORK and planned:
                fill, fg, dot = theme.tint("success", 0.12), p["text"], True
            elif status == STATUS_WORK:
                fill, fg, tag_txt = theme.tint("extra", 0.16), p["extra"], "làm thêm"
            elif planned:
                fill, fg, tag_txt = theme.tint("danger", 0.14), p["danger"], "nghỉ"
            else:
                fill, fg = p["surface2"], p["text3"]

            is_today = d == today
            clickable = in_period and status != STATUS_HOLIDAY
            tag = f"d{d.isoformat()}"
            rounded_rect(c, x, y, x + cw, y + CELL_H, theme.RADIUS_M, fill=fill,
                         outline=p["accent"] if is_today else fill, width=2 if is_today else 1, tags=(tag,))
            c.create_text(x + 10, y + 14, text=str(d.day), anchor="w",
                          font=f_num_b if is_today else f_num, fill=fg, tags=(tag,))
            if is_today and not tag_txt:
                # Ô hẹp: "hôm nay" nằm góc dưới trái, không đè lên số ngày; ngày có nhãn (nghỉ...) chỉ cần viền
                c.create_text(x + 10, y + CELL_H - 12, text="hôm nay", anchor="w", font=theme.font(self, 9, "bold"),
                              fill=p["accent"], tags=(tag,))
            if tag_txt:
                c.create_text(x + cw - 8, y + CELL_H - 12, text=tag_txt, anchor="e", font=f_tag, fill=fg, tags=(tag,))
            elif dot:
                aa_circle(c, x + cw - 12, y + CELL_H - 12, 3.5, fill=p["success"], under=fill, tags=(tag,))

            if clickable:
                c.tag_bind(tag, "<Button-1>", lambda e, day=d: self._on_day_click(day))
                c.tag_bind(tag, "<Enter>", lambda e: c.configure(cursor="hand2"))
                c.tag_bind(tag, "<Leave>", lambda e: c.configure(cursor=""))
            d += timedelta(days=1)

    def _draw_summary(self):
        p = theme.palette()
        cfg = self.app.config
        start, end, _ = self.period
        s = summarize_days(start, end, cfg)
        monthly = float(cfg.get("salary", {}).get("monthly", 0) or 0)

        c = self.tiles
        c.delete("all")
        tiles = [
            ("Ngày công", f"{s['paid']}/{s['standard']}", p["text"]),
            ("Nghỉ", str(s["off"]), p["danger"] if s["off"] else p["text3"]),
            ("Làm thêm", str(s["extra"]), p["extra"] if s["extra"] else p["text3"]),
            ("Lễ", str(s["holiday"]), p["warn"] if s["holiday"] else p["text3"]),
        ]
        gap = 10
        tw = (CONTENT_W - 3 * gap) / 4
        for i, (k, v, col) in enumerate(tiles):
            x = i * (tw + gap)
            rounded_rect(c, x + 1, 1, x + tw - 1, 63, theme.RADIUS_L - 4, fill=p["surface2"], outline=p["border"])
            c.create_text(x + 14, 19, text=k, anchor="w", font=theme.font(self, 9), fill=p["text2"])
            c.create_text(x + 14, 42, text=v, anchor="w", font=theme.font(self, 15, "bold", "display"), fill=col)

        if s["standard"] <= 0:
            self.lbl_estimate.configure(text="—")
            self.lbl_daily.configure(text="Chưa chọn ngày đi làm cố định nào trong tuần")
        elif monthly <= 0:
            self.lbl_estimate.configure(text="—")
            self.lbl_daily.configure(text="Nhập lương tháng ở tab Tiền Lương để xem ước tính")
        else:
            self.lbl_estimate.configure(text=_vnd(monthly * s["paid"] / s["standard"]))
            self.lbl_daily.configure(text=f"Lương ngày {_vnd(monthly / s['standard'])}")

    # ================= Thao tác =================
    def _changed(self):
        """Lưu ngay & báo cho đồng hồ / tab Tiền Lương cập nhật lại."""
        self.app.save_config()
        self._render()
        if self.on_change:
            try:
                self.on_change()
            except Exception:
                pass

    def _toggle_weekday(self, wd):
        days = set(get_work_weekdays(self.app.config))
        days.symmetric_difference_update({wd})
        set_work_weekdays(self.app.config, days)
        self._changed()

    def _on_day_click(self, day):
        if get_day_status(day, self.app.config) == STATUS_HOLIDAY:
            return
        toggle_day(self.app.config, day)
        self._changed()

    def _reset_period(self):
        start, end, _ = self.period
        reset_range(self.app.config, start, end)
        self._changed()

    def _shift(self, step):
        start, end, _ = self.period
        self.period = adjacent_period(start, end, self.app.config, step)
        self._render()
        self._place_keep_position()

    def _go_current(self):
        self.period = get_salary_period(date.today(), self.app.config)
        self._render()
        self._place_keep_position()

    def _place_keep_position(self):
        """Số hàng lưới đổi theo kỳ (5 hoặc 6) → co giãn chiều cao, giữ nguyên vị trí cửa sổ."""
        self.update_idletasks()
        self.geometry(f"{self.winfo_reqwidth()}x{self.winfo_reqheight()}")

    # ================= Sáng / tối =================
    def _on_theme_changed(self):
        if not self.winfo_exists():
            return
        self._build()
        self._place_keep_position()
        theme.apply_window_chrome(self)

    def _on_destroy(self, event):
        if event.widget is self:
            theme.unsubscribe(self._theme_token)
