"""
Dialog thống kê chi tiết tiền lương (gross / OT / BHXH / thuế TNCN / net) — tự cập nhật mỗi giây.
"""
import tkinter as tk
from datetime import datetime
from tkinter import messagebox

from app.core.logger import log_exception_throttled
from app.core.salary_calculator import calculate_salary_info, clear_ot_session, set_ot_start
from app.core.work_calendar import fmt_minutes
from app.ui.widgets import RoundedButton, Segmented, ThemedDialog, ToggleSwitch, entry, label


def _vnd(n):
    return f"{int(round(n)):,} đ".replace(",", ".")


DETAIL_ROWS = [
    ("rate", "Đơn giá"),
    ("hours", "Giờ làm hôm nay"),
    ("shift", "Lương ca hôm nay"),
    ("ot", "Tăng ca"),
    ("bhxh_day", "Trừ BHXH hôm nay"),
    ("bhxh_period", "Trừ BHXH cả kỳ"),
    ("tax_day", "Trừ thuế TNCN hôm nay"),
    ("tax_period", "Thuế TNCN cả kỳ"),
    ("bonus", "Tiền thưởng"),
    ("penalty", "Bị trừ tiền (phạt)"),
    ("days", "Ngày công"),
]


class SalaryStatsDialog(ThemedDialog):
    def __init__(self, master_app):
        super().__init__(master_app, "Thống kê tiền lương", width=540)
        self.app = master_app
        sal = self.app.config.get("salary", {})
        self.var_deduct_bhxh = tk.BooleanVar(value=sal.get("deduct_bhxh", True))
        self.var_deduct_tax = tk.BooleanVar(value=bool((sal.get("tax") or {}).get("enabled", False)))
        self.var_clock_disp = tk.StringVar(value=sal.get("clock_display", "gross"))
        self._poll_id = None
        self._ot_text = ""
        self.protocol("WM_DELETE_WINDOW", self._on_close)
        self.show()
        self.refresh()
        self._schedule_poll()

    # ================= Dựng =================
    def build(self, body):
        p = self.p
        self.lbl_title = label(body, "Thống kê tiền lương", size=16, weight="bold", kind="display")
        self.lbl_title.pack(anchor="w")
        self.lbl_sub = label(body, "", size=10, color="text2")
        self.lbl_sub.pack(anchor="w", pady=(2, 0))

        # Nội dung chính và màn "chưa bật lương" thay nhau hiện trong cùng 1 khung (giữ đúng thứ tự với footer)
        stack = tk.Frame(body, bg=p["surface"])
        stack.pack(fill="x")
        main = tk.Frame(stack, bg=p["surface"])
        self._main = main
        self._empty = tk.Frame(stack, bg=p["surface"])
        label(self._empty, "Chưa có số liệu vì đang tắt đếm lương. Nhập mức lương và bật đếm lương là thấy ngay nha.",
              size=10, color="text2", wraplength=460, justify="left").pack(anchor="w", pady=(16, 0))
        RoundedButton(self._empty, "Mở cài đặt lương", command=self._open_salary_settings, variant="primary",
                      height=36).pack(anchor="w", pady=(12, 0))

        # --- 2 ô số tiền lớn ---
        tiles = tk.Frame(main, bg=p["surface"])
        tiles.pack(fill="x", pady=(16, 0))
        tiles.grid_columnconfigure(0, weight=1, uniform="t")
        tiles.grid_columnconfigure(1, weight=1, uniform="t")
        self.tile = {}
        for col, key in enumerate(("day", "period")):
            box = tk.Frame(tiles, bg=p["surface2"], padx=16, pady=14)
            box.grid(row=0, column=col, sticky="nsew", padx=(0, 6) if col == 0 else (6, 0))
            cap = label(box, "", size=10, color="text2", bg=p["surface2"])
            cap.pack(anchor="w")
            big = label(box, "", size=20, weight="bold", kind="display", bg=p["surface2"])
            big.pack(anchor="w", pady=(2, 0))
            small = label(box, "", size=9, color="text3", bg=p["surface2"])
            small.pack(anchor="w")
            self.tile[key] = (cap, big, small)

        # --- Chi tiết ---
        det = tk.Frame(main, bg=p["surface"])
        det.pack(fill="x", pady=(14, 0))
        det.grid_columnconfigure(1, weight=1)
        self.detail = {}
        for r, (key, name) in enumerate(DETAIL_ROWS):
            label(det, name, size=10, color="text2").grid(row=r, column=0, sticky="w", pady=4)
            v = label(det, "", size=10, weight="bold", anchor="e", justify="right")
            v.grid(row=r, column=1, sticky="e", pady=4)
            self.detail[key] = v
            if r < len(DETAIL_ROWS) - 1:
                tk.Frame(det, bg=p["border"], height=1).grid(row=r, column=0, columnspan=2, sticky="sew")

        # --- Thiết lập hiển thị ---
        opts = tk.Frame(main, bg=p["surface"])
        opts.pack(fill="x", pady=(16, 0))
        rate = float(self.app.config.get("salary", {}).get("bhxh_rate_pct", 10.5))
        toggles = tk.Frame(opts, bg=p["surface"])
        toggles.pack(side="left")
        ToggleSwitch(toggles, f"Trừ BHXH ({rate:g}%) khi tính Net", variable=self.var_deduct_bhxh,
                     command=self._on_toggle_bhxh).pack(anchor="w")
        ToggleSwitch(toggles, "Trừ thuế TNCN khi tính Net", variable=self.var_deduct_tax,
                     command=self._on_toggle_tax).pack(anchor="w", pady=(4, 0))
        Segmented(opts, [("gross", "Gross"), ("net", "Net")], self.var_clock_disp,
                  command=self._on_change_clock_disp, height=32).pack(side="right")
        label(opts, "Đồng hồ hiện", size=10, color="text2").pack(side="right", padx=(0, 8))

        # --- Tăng ca ---
        ot = tk.Frame(main, bg=p["surface"])
        ot.pack(fill="x", pady=(14, 0))
        label(ot, "Tăng ca hôm nay từ", size=10, color="text2").pack(side="left")
        self.ent_ot = entry(ot, width=7, size=11, justify="center", numeric=True)
        self.ent_ot.pack(side="left", padx=(10, 8))
        if self._ot_text:
            self.ent_ot.insert(0, self._ot_text)
        RoundedButton(ot, "Áp dụng", command=self._apply_ot, variant="secondary", height=34).pack(side="left")
        RoundedButton(ot, "Dừng tăng ca", command=self._stop_ot, variant="ghost", height=34).pack(side="left", padx=(4, 0))

        foot = self.footer()
        RoundedButton(foot, "Đóng", command=self._on_close, variant="secondary", height=36).pack(side="right")
        RoundedButton(foot, "Lịch đi làm / ngày nghỉ", command=self.app.open_work_calendar_dialog,
                      variant="ghost", height=36).pack(side="left")

    def get_state(self):
        return self.ent_ot.get()

    def set_state(self, state):
        if state:
            self.ent_ot.delete(0, "end")
            self.ent_ot.insert(0, state)
        self.refresh()

    # ================= Cập nhật số liệu =================
    def _schedule_poll(self):
        try:
            if self.winfo_exists():
                self.refresh()
                self._poll_id = self.after(1000, self._schedule_poll)
        except Exception:
            log_exception_throttled(source="SalaryStatsPoll")

    def _on_close(self):
        if self._poll_id:
            try:
                self.after_cancel(self._poll_id)
            except Exception:
                pass
        self.destroy()

    def close(self):
        self._on_close()

    def _notify_app(self):
        self.app.save_config()
        self.refresh()
        self.app.refresh_view()

    def _on_toggle_bhxh(self):
        self.app.config.setdefault("salary", {})["deduct_bhxh"] = self.var_deduct_bhxh.get()
        self._notify_app()

    def _on_toggle_tax(self):
        self.app.config.setdefault("salary", {}).setdefault("tax", {})["enabled"] = self.var_deduct_tax.get()
        self._notify_app()

    def _on_change_clock_disp(self):
        self.app.config.setdefault("salary", {})["clock_display"] = self.var_clock_disp.get()
        self._notify_app()

    def refresh(self):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        now = datetime.now()
        info = calculate_salary_info(now, self.app.config, self.app.get_today_departure_info)
        if not info:
            self.lbl_sub.configure(text="Bật đếm lương trong Bảng điều khiển để xem thống kê (´・ω・`)")
            self._show_content(self._empty)
            return
        self._show_content(self._main)
        p = self.p
        sal = self.app.config.get("salary", {})
        if self.var_deduct_bhxh.get() != bool(sal.get("deduct_bhxh", True)):
            self.var_deduct_bhxh.set(bool(sal.get("deduct_bhxh", True)))
        tax_on = bool((sal.get("tax") or {}).get("enabled", False))
        if self.var_deduct_tax.get() != tax_on:
            self.var_deduct_tax.set(tax_on)
        if self.var_clock_disp.get() != sal.get("clock_display", "gross"):
            self.var_clock_disp.set(sal.get("clock_display", "gross"))

        self.lbl_sub.configure(
            text=f"{info.get('cycle_label', '')}  ·  lương tháng {_vnd(info.get('monthly', 0))}"
        )
        net = info.get("deduct_bhxh") or info.get("tax_enabled")
        cap, big, small = self.tile["day"]
        cap.configure(text="Hôm nay")
        big.configure(text=_vnd(info.get("daily_gross", 0) - info.get("penalty_today", 0)))
        small.configure(text=f"Net {_vnd(info.get('daily_net', 0))}" if net else "Chưa trừ BHXH, thuế")
        cap, big, small = self.tile["period"]
        cap.configure(text=info.get("cycle_label", "Kỳ này"))
        big.configure(text=_vnd(info.get("month_gross", 0) - info.get("penalty_month", 0)))
        small.configure(text=f"Net {_vnd(info.get('month_net', 0))}" if net else "Chưa trừ BHXH, thuế")

        d = self.detail
        d["rate"].configure(text=f"{_vnd(info.get('daily_rate', 0))} / ngày  ·  {_vnd(info.get('hourly_rate', 0))} / giờ")
        d["hours"].configure(text=f"{info.get('worked_hours', 0):.2f} / {info.get('today_scheduled_hours', 0):g} giờ")
        d["shift"].configure(text=_vnd(info.get("daily_earned", 0)))
        if info.get("ot_active"):
            d["ot"].configure(
                text=f"từ {info.get('ot_start_display', '?')}  ·  {fmt_minutes(info.get('ot_minutes', 0))} ×{info.get('ot_multiplier_used', 1):g}"
                     f"  =  {_vnd(info.get('ot_earned', 0))}",
                fg=p["warn"])
        elif info.get("today_logged_ot_minutes"):
            d["ot"].configure(
                text=f"đã ghi {fmt_minutes(info.get('today_logged_ot_minutes'))} ×{info.get('ot_multiplier_used', 1):g}"
                     f"  =  {_vnd(info.get('today_logged_ot_pay', 0))}",
                fg=p["warn"])
        elif info.get("is_extra_day"):
            d["ot"].configure(text=f"làm thêm cả ngày {fmt_minutes(info.get('extra_day_minutes', 0))} ×{info.get('ot_multiplier_used', 1):g}",
                              fg=p["extra"])
        else:
            d["ot"].configure(text="chưa bắt đầu", fg=p["text3"])
        if info.get("deduct_bhxh"):
            d["bhxh_day"].configure(text=f"−{_vnd(info.get('bhxh_daily', 0))}", fg=p["text"])
            d["bhxh_period"].configure(text=f"−{_vnd(info.get('bhxh_month', 0))}  (cả tháng ~{_vnd(info.get('bhxh_month_full', 0))})", fg=p["text"])
        else:
            d["bhxh_day"].configure(text="tắt", fg=p["text3"])
            d["bhxh_period"].configure(text="tắt", fg=p["text3"])
        if info.get("tax_enabled"):
            d["tax_day"].configure(text=f"−{_vnd(info.get('tax_daily', 0))}", fg=p["text"])
            full = info.get("tax_period_full", 0)
            if full > 0:
                dep = info.get("tax_dependents", 0)
                d["tax_period"].configure(
                    text=f"−{_vnd(info.get('tax_month', 0))}  (cả kỳ ~{_vnd(full)}"
                         f"{f', {dep} người phụ thuộc' if dep else ''})", fg=p["text"])
            else:
                d["tax_period"].configure(
                    text=f"0 đ  (chưa vượt mức giảm trừ {_vnd(info.get('tax_deduction', 0))})", fg=p["text3"])
        else:
            d["tax_day"].configure(text="tắt", fg=p["text3"])
            d["tax_period"].configure(text="tắt", fg=p["text3"])
        bon_today, bon_month = info.get("bonus_today", 0), info.get("bonus_month", 0)
        if bon_month > 0:
            txt = f"+{_vnd(bon_month)} cả kỳ"
            if bon_today > 0:
                note = info.get("bonus_today_note", "")
                txt = f"hôm nay +{_vnd(bon_today)}{f' ({note})' if note else ''}  ·  " + txt
            d["bonus"].configure(text=txt, fg=p["success"])
        else:
            d["bonus"].configure(text="không có", fg=p["text3"])
        pen_today, pen_month = info.get("penalty_today", 0), info.get("penalty_month", 0)
        if pen_month > 0:
            txt = f"−{_vnd(pen_month)} cả kỳ"
            if pen_today > 0:
                note = info.get("penalty_today_note", "")
                txt = f"hôm nay −{_vnd(pen_today)}{f' ({note})' if note else ''}  ·  " + txt
            d["penalty"].configure(text=txt, fg=p["danger"])
        else:
            d["penalty"].configure(text="không có", fg=p["text3"])
        days_txt = f"{info.get('past_work_days', 0)} đã qua / chuẩn {info.get('standard_days', 0)}"
        if info.get("period_off_days"):
            days_txt += f"  ·  nghỉ {info.get('period_off_days')}"
        if info.get("period_extra_days"):
            days_txt += f"  ·  làm thêm {info.get('period_extra_days')}"
        if info.get("period_short_hours"):
            days_txt += f"  ·  làm thiếu {info.get('period_short_hours'):g}h"
        if info.get("period_ot_minutes"):
            days_txt += f"  ·  tăng ca {fmt_minutes(info.get('period_ot_minutes'))}"
        d["days"].configure(text=days_txt)

        # Gợi ý giờ tăng ca khi ô đang trống
        if not self.ent_ot.get().strip():
            if info.get("ot_active"):
                suggest = info.get("ot_start_display", "")
            elif info.get("is_weekend") or info.get("is_holiday"):
                suggest = now.strftime("%H:%M")
            else:
                suggest = info.get("dt_end_display", "")
            if suggest:
                self.ent_ot.insert(0, suggest)

    def _show_content(self, frame):
        """Hiện nội dung chính hoặc màn trống (chỉ đổi khi khác, vì refresh chạy mỗi giây)."""
        if frame.winfo_manager():
            return
        other = self._empty if frame is self._main else self._main
        other.pack_forget()
        frame.pack(fill="x")
        self.refit()

    def _open_salary_settings(self):
        self._on_close()
        self.app.open_control_center("salary")

    def _apply_ot(self):
        raw = self.ent_ot.get().strip()
        try:
            set_ot_start(self.app.config, raw, datetime.now())
            self._notify_app()
        except Exception as e:
            messagebox.showerror("Lỗi", str(e), parent=self)

    def _stop_ot(self):
        # Lưu số phút của phiên vào Lịch đi làm trước khi dừng → không mất tiền tăng ca khi qua ngày
        try:
            info = calculate_salary_info(datetime.now(), self.app.config, self.app.get_today_departure_info)
            minutes = info.get("ot_minutes", 0)
        except Exception:
            log_exception_throttled(source="OvertimeStop")
            minutes = 0
        clear_ot_session(self.app.config, minutes)
        self.ent_ot.delete(0, "end")
        self._notify_app()
