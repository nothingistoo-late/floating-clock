"""
Dialog Lịch đi làm — tick sẵn các ngày đi làm theo lịch cố định, bấm vào ngày nào để đổi Đi làm ⇄ Nghỉ.

Lương ngày = Lương tháng ÷ số ngày đi làm cố định của kỳ → nghỉ ngày nào bị trừ đúng ngày đó,
làm thêm ngày nào (vd: thứ 7) được cộng thêm 1 ngày công.
"""
import calendar
import tkinter as tk
from datetime import date

from app.core.work_calendar import (
    STATUS_HOLIDAY,
    STATUS_WORK,
    WEEKDAY_LABELS,
    describe_weekdays,
    get_day_status,
    get_salary_period,
    get_work_weekdays,
    reset_month,
    set_work_weekdays,
    summarize_days,
    toggle_day,
)

BG = "#11141c"
PANEL = "#151a24"

# Màu từng loại ngày: (nền, chữ, ký hiệu dòng 2)
STYLE_WORK = ("#047857", "#FFFFFF", "✓")          # đi làm theo lịch
STYLE_EXTRA = ("#1D4ED8", "#FFFFFF", "+ làm")     # làm thêm ngoài lịch
STYLE_OFF = ("#991B1B", "#FFFFFF", "✗ nghỉ")      # nghỉ trong lịch đi làm (bị trừ lương)
STYLE_REST = ("#1e2430", "#64748B", "")           # ngày nghỉ theo lịch (cuối tuần)
STYLE_HOLIDAY = ("#92400E", "#FDE68A", "lễ")      # nghỉ lễ hưởng lương (không đổi được)


def _vnd(n):
    return f"{int(n):,} đ".replace(",", ".")


class WorkCalendarDialog(tk.Toplevel):
    def __init__(self, master_app, on_change=None):
        super().__init__(master_app.root)
        self.withdraw()
        self.app = master_app
        self.on_change = on_change
        self.title("📆 Lịch đi làm")
        self.attributes("-topmost", True)
        self.configure(bg=BG)
        self.resizable(False, False)

        w, h = 470, 545
        sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
        self.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

        today = date.today()
        self.view_year, self.view_month = today.year, today.month

        f = tk.Frame(self, bg=BG, padx=14, pady=10)
        f.pack(fill="both", expand=True)

        tk.Label(f, text="📆 LỊCH ĐI LÀM", font=("Segoe UI", 11, "bold"), bg=BG, fg="#10B981").pack(anchor="w")
        tk.Label(
            f, text="Ngày đi làm được tick sẵn theo lịch cố định. Bấm vào ngày để đổi Đi làm ⇄ Nghỉ.",
            font=("Segoe UI", 8), bg=BG, fg="#94A3B8",
        ).pack(anchor="w", pady=(0, 6))

        # --- Lịch cố định hằng tuần ---
        wk = tk.LabelFrame(f, text="🗓 Đi làm cố định hằng tuần", font=("Segoe UI", 9, "bold"), bg=BG, fg="#38BDF8", padx=6, pady=4)
        wk.pack(fill="x", pady=(0, 6))
        cur_wd = get_work_weekdays(self.app.config)
        self.weekday_vars = []
        for i, lbl in enumerate(WEEKDAY_LABELS):
            var = tk.BooleanVar(value=i in cur_wd)
            self.weekday_vars.append(var)
            tk.Checkbutton(
                wk, text=lbl, variable=var, command=self._on_weekdays_changed,
                font=("Segoe UI", 9), bg=BG, fg="#F8FAFC", selectcolor="#1e2430",
                activebackground=BG, activeforeground="#F8FAFC",
            ).pack(side="left", padx=(0, 4))

        # --- Điều hướng tháng ---
        nav = tk.Frame(f, bg=BG)
        nav.pack(fill="x", pady=(2, 4))
        nav_kw = {"font": ("Segoe UI", 9, "bold"), "bg": "#1e2430", "fg": "#F8FAFC", "relief": "flat", "cursor": "hand2", "padx": 8}
        tk.Button(nav, text="◀", command=lambda: self._shift_month(-1), **nav_kw).pack(side="left")
        self.lbl_month = tk.Label(nav, text="", font=("Segoe UI", 11, "bold"), bg=BG, fg="#F8FAFC", width=16)
        self.lbl_month.pack(side="left", padx=6)
        tk.Button(nav, text="▶", command=lambda: self._shift_month(1), **nav_kw).pack(side="left")
        tk.Button(nav, text="Hôm nay", command=self._go_today, **nav_kw).pack(side="right")

        # --- Lưới ngày ---
        grid = tk.Frame(f, bg=PANEL, padx=4, pady=4)
        grid.pack()
        for c, lbl in enumerate(WEEKDAY_LABELS):
            tk.Label(grid, text=lbl, font=("Segoe UI", 8, "bold"), bg=PANEL, fg="#94A3B8").grid(row=0, column=c, pady=(0, 2))
        self.day_buttons = []
        for r in range(6):
            row = []
            for c in range(7):
                btn = tk.Button(grid, width=6, height=2, font=("Segoe UI", 8), relief="flat", bd=0, cursor="hand2")
                btn.grid(row=r + 1, column=c, padx=1, pady=1)
                row.append(btn)
            self.day_buttons.append(row)

        # --- Chú thích ---
        legend = tk.Frame(f, bg=BG)
        legend.pack(fill="x", pady=(6, 2))
        for (bg, fg, _), txt in ((STYLE_WORK, "Đi làm"), (STYLE_OFF, "Nghỉ (trừ lương)"), (STYLE_EXTRA, "Làm thêm"), (STYLE_HOLIDAY, "Lễ (có lương)")):
            tk.Label(legend, text="  ", bg=bg).pack(side="left")
            tk.Label(legend, text=txt, font=("Segoe UI", 8), bg=BG, fg="#CBD5E1").pack(side="left", padx=(3, 10))

        # --- Tổng kết kỳ lương ---
        self.lbl_summary = tk.Label(f, text="", font=("Consolas", 9), bg=BG, fg="#E2E8F0", justify="left", anchor="w")
        self.lbl_summary.pack(fill="x", pady=(4, 4))

        btns = tk.Frame(f, bg=BG)
        btns.pack(fill="x", pady=(2, 0))
        tk.Button(
            btns, text="↺ Đặt lại tháng này theo lịch cố định", font=("Segoe UI", 8), bg="#334155", fg="#CBD5E1",
            relief="flat", padx=10, pady=4, cursor="hand2", command=self._reset_month,
        ).pack(side="left")
        tk.Button(
            btns, text="Đóng", font=("Segoe UI", 8, "bold"), bg="#1e2430", fg="#F8FAFC",
            relief="flat", padx=14, pady=4, cursor="hand2", command=self.destroy,
        ).pack(side="right")

        self._render()
        self.deiconify()
        self.lift()
        self.focus_force()

    # ---------------- Điều hướng ----------------
    def _shift_month(self, delta):
        idx = self.view_year * 12 + (self.view_month - 1) + delta
        self.view_year, self.view_month = idx // 12, idx % 12 + 1
        self._render()

    def _go_today(self):
        today = date.today()
        self.view_year, self.view_month = today.year, today.month
        self._render()

    # ---------------- Thay đổi ----------------
    def _changed(self):
        """Lưu ngay & báo cho đồng hồ / tab Tiền Lương cập nhật lại."""
        self.app.save_config()
        self._render()
        if self.on_change:
            try:
                self.on_change()
            except Exception:
                pass

    def _on_weekdays_changed(self):
        set_work_weekdays(self.app.config, [i for i, v in enumerate(self.weekday_vars) if v.get()])
        self._changed()

    def _on_day_click(self, day):
        if get_day_status(day, self.app.config) == STATUS_HOLIDAY:
            return
        toggle_day(self.app.config, day)
        self._changed()

    def _reset_month(self):
        reset_month(self.app.config, self.view_year, self.view_month)
        self._changed()

    # ---------------- Vẽ ----------------
    def _render(self):
        cfg = self.app.config
        weekdays = get_work_weekdays(cfg)
        today = date.today()
        self.lbl_month.configure(text=f"Tháng {self.view_month:02d}/{self.view_year}")

        weeks = calendar.Calendar(firstweekday=0).monthdatescalendar(self.view_year, self.view_month)
        for r in range(6):
            for c in range(7):
                btn = self.day_buttons[r][c]
                if r >= len(weeks) or weeks[r][c].month != self.view_month:
                    btn.configure(text="", bg=PANEL, activebackground=PANEL, state="disabled", cursor="arrow", command=lambda: None)
                    continue
                day = weeks[r][c]
                status = get_day_status(day, cfg, weekdays)
                planned = day.weekday() in weekdays
                if status == STATUS_HOLIDAY:
                    style = STYLE_HOLIDAY
                elif status == STATUS_WORK:
                    style = STYLE_WORK if planned else STYLE_EXTRA
                else:
                    style = STYLE_OFF if planned else STYLE_REST
                bg, fg, mark = style
                if day == today:
                    fg = "#FDE047"  # hôm nay: chữ vàng
                    mark = f"• {mark}" if mark else "• hôm nay"
                btn.configure(
                    text=f"{day.day}\n{mark}", bg=bg, fg=fg, activebackground=bg, activeforeground=fg,
                    disabledforeground=fg, state="normal",
                    cursor="arrow" if status == STATUS_HOLIDAY else "hand2",
                    command=lambda d=day: self._on_day_click(d),
                )

        self._render_summary()

    def _render_summary(self):
        cfg = self.app.config
        # Kỳ lương chứa giữa tháng đang xem (tháng dương → chính tháng đó; chu kỳ ngày lương → kỳ bắt đầu trong tháng)
        start, end, label = get_salary_period(date(self.view_year, self.view_month, 15), cfg)
        s = summarize_days(start, end, cfg)
        monthly = float(cfg.get("salary", {}).get("monthly", 0) or 0)
        standard = max(1, s["standard"])
        estimate = monthly * s["paid"] / standard

        lines = [
            f"{label} ({start.strftime('%d/%m')} – {end.strftime('%d/%m/%Y')})  •  Lịch: {self._weekday_text()}",
            f"Ngày công chuẩn: {s['standard']}  •  Được tính lương: {s['paid']}",
            f"  Đi làm {s['worked']} (làm thêm {s['extra']})  •  Lễ {s['holiday']}  •  Nghỉ {s['off']}",
        ]
        if monthly > 0 and s["standard"] > 0:
            lines.append(f"Lương ngày: {_vnd(monthly / standard)}  •  Ước tính kỳ: {_vnd(estimate)}")
        elif s["standard"] == 0:
            lines.append("⚠️ Chưa chọn ngày đi làm cố định nào trong tuần")
        self.lbl_summary.configure(text="\n".join(lines))

    def _weekday_text(self):
        return describe_weekdays(get_work_weekdays(self.app.config))
