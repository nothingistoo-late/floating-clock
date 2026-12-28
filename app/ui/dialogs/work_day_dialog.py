"""
Dialog Chi tiết ngày (mở bằng chuột phải vào 1 ngày trong Lịch đi làm).

- Đổi Đi làm / Nghỉ cho ngày đó (ngày lễ thì không đổi được).
- Ngày đi làm theo lịch: nhập "Số giờ làm" nếu làm thiếu (về sớm, nghỉ nửa buổi...)
  → lương ngày đó = số giờ đã làm × đơn giá giờ, phần thiếu bị trừ.
- Nhập SỐ PHÚT tính tiền theo hệ số (hiện kèm quy đổi ra giờ, tiền tính theo phút):
    ngày đi làm theo lịch → phút tăng ca sau ca           × hệ số ngày thường
    ngày làm thêm (vd: CN) → số phút đi làm cả ngày       × hệ số ngày nghỉ
    ngày lễ               → số phút đi làm trong ngày lễ  × hệ số ngày lễ (vẫn hưởng nguyên lương lễ)
- Tiền thưởng (đánh dấu được "không tính thuế") / trừ tiền (bị phạt) cho ngày đó, kèm lý do
  → cộng / trừ vào lương ngày & cả kỳ.
- Xem trước tiền cả ngày ngay khi gõ.
"""
import tkinter as tk
from tkinter import messagebox

from app.core.logger import log_exception_throttled
from app.core.work_calendar import (
    STATUS_HOLIDAY,
    STATUS_OFF,
    STATUS_WORK,
    estimate_period_pay,
    get_day_bonus,
    get_day_penalty,
    get_day_status,
    get_ot_multiplier,
    get_salary_period,
    get_short_work_hours,
    fmt_minutes,
    get_stored_ot_minutes,
    get_work_minutes,
    get_work_hours,
    get_work_weekdays,
    ot_units,
    set_day_bonus,
    set_day_penalty,
    set_day_status,
    set_day_work_hours,
    set_ot_minutes,
)
from app.ui.widgets import (
    RoundedButton, Segmented, ThemedDialog, ToggleSwitch, entry, header, label, money_entry, parse_thousands, spinbox,
)

WEEKDAY_NAMES = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ Nhật"]


def _vnd(n):
    return f"{int(round(n)):,} đ".replace(",", ".")


def _parse_minutes(text):
    """
    Số phút tăng ca: '90' → 90; cũng nhận '1:30' / '1h30' (giờ:phút) → 90. Ô trống → 0.
    Sai định dạng / ngoài 0–1440 phút → ValueError.
    """
    raw = str(text or "").strip().lower().replace(" ", "").rstrip("p")
    if not raw:
        return 0
    try:
        for sep in (":", "h"):
            if sep in raw:
                h, _, m = raw.partition(sep)
                val = int(h or 0) * 60 + int(m or 0)
                break
        else:
            val = int(round(float(raw.replace(",", "."))))
    except ValueError:
        raise ValueError("nhập số phút, vd 90 hoặc 1:30") from None
    if not (0 <= val <= 24 * 60):
        raise ValueError("Số phút phải từ 0 đến 1440 (24 giờ)")
    return val


def _parse_hours(text):
    """'2', '2.5', '2,5' → float; ô trống → 0. Sai định dạng / ngoài 0–24 → ValueError."""
    raw = str(text or "").strip().replace(",", ".").rstrip("hH ").strip()
    if not raw:
        return 0.0
    val = float(raw)
    if not (0 <= val <= 24):
        raise ValueError("Số giờ phải từ 0 đến 24")
    return val


class WorkDayDialog(ThemedDialog):
    def __init__(self, master_app, day, on_save=None):
        super().__init__(master_app, "Chi tiết ngày", width=440)
        self.app = master_app
        self.day = day
        self.on_save = on_save

        cfg = self.app.config
        self.weekdays = get_work_weekdays(cfg)
        self.planned = day.weekday() in self.weekdays
        status = get_day_status(day, cfg, self.weekdays)
        self.is_holiday = status == STATUS_HOLIDAY
        self.work_hours = get_work_hours(cfg)
        self.mult, self.kind = get_ot_multiplier(day, cfg, self.weekdays)
        start, end, _ = get_salary_period(day, cfg)
        est = estimate_period_pay(start, end, cfg)
        self.hourly, self.daily = est["hourly_rate"], est["daily_rate"]

        self.work_minutes = get_work_minutes(cfg)
        self.minute_rate = self.hourly / 60.0
        stored = get_stored_ot_minutes(day, cfg)
        if stored is None and status == STATUS_WORK and not self.planned:
            stored = self.work_minutes  # ngày làm thêm chưa nhập → mặc định cả ngày
        short = get_short_work_hours(day, cfg)
        self.var_status = tk.StringVar(value=STATUS_OFF if status == STATUS_OFF else STATUS_WORK)
        self.var_hours = tk.StringVar(value=str(stored) if stored else "")   # số phút tăng ca
        self.var_work = tk.StringVar(value=f"{(short if short is not None else self.work_hours):g}")
        # Tiền thưởng / bị trừ: giữ dạng chữ để dựng lại khi đổi sáng / tối không mất số đang gõ
        bon_amount, bon_note, bon_tax_free = get_day_bonus(day, cfg)
        pen_amount, pen_note = get_day_penalty(day, cfg)
        fmt = lambda a: f"{int(a):,}".replace(",", ".") if a else ""
        self._money_init = {"bonus": (fmt(bon_amount), bon_note), "penalty": (fmt(pen_amount), pen_note)}
        self.var_bonus_tax_free = tk.BooleanVar(value=bon_tax_free)
        self.var_hours.trace_add("write", lambda *_: self._on_hours_typed(self.var_hours))
        self.var_work.trace_add("write", lambda *_: self._on_hours_typed(self.var_work))

        self.bind("<Return>", lambda e: self._save())
        self.show()
        try:
            first = self.ent_work if self._has_work_row() else self.ent_hours
            first.focus_set()
            first.select_range(0, "end")
        except Exception:
            pass

    # ================= Dựng giao diện =================
    def _has_work_row(self):
        """Ô "Số giờ làm" chỉ có ở ngày đi làm theo lịch (không phải lễ)."""
        return self.planned and not self.is_holiday

    def _hours_row(self, body, var, suffix):
        p = self.p
        row = tk.Frame(body, bg=p["surface"])
        row.pack(fill="x", pady=(12, 0))
        lbl = label(row, "", size=10, color="text2")
        lbl.pack(side="left")
        label(row, suffix, size=11 if suffix.startswith("×") else 10, weight="bold" if suffix.startswith("×") else "normal",
              color="warn" if suffix.startswith("×") else "text2").pack(side="right")
        ent = spinbox(row, 0, 24, width=5, increment=0.5, textvariable=var, bg=p["surface"])
        ent.pack(side="right", padx=(0, 10))
        return lbl, ent

    def build(self, body):
        p = self.p
        d = self.day
        if self.is_holiday:
            sub = f"{self.kind} — nghỉ vẫn hưởng nguyên lương; đi làm thì tính thêm ×{self.mult:g}"
        elif self.planned:
            sub = f"Ngày đi làm theo lịch ({self.work_hours:g} giờ). Làm thiếu thì sửa Số giờ làm, làm quá thì nhập Giờ tăng ca."
        else:
            sub = f"Ngày nghỉ hằng tuần — đi làm ngày này tính ×{self.mult:g}"
        header(body, f"{WEEKDAY_NAMES[d.weekday()]}, {d.strftime('%d/%m/%Y')}", sub, wrap=390).pack(fill="x")

        if not self.is_holiday:
            row = tk.Frame(body, bg=p["surface"])
            row.pack(fill="x", pady=(18, 0))
            label(row, "Hôm đó", size=10, color="text2").pack(side="left")
            Segmented(row, [(STATUS_WORK, "Đi làm"), (STATUS_OFF, "Nghỉ")], self.var_status,
                      command=self._refresh_mode, bg=p["surface"]).pack(side="right")

        if self._has_work_row():
            self.lbl_work, self.ent_work = self._hours_row(body, self.var_work, f"/ {self.work_hours:g} giờ")
            self.lbl_work.configure(text="Số giờ làm")
        # Hàng phút tăng ca: [nhãn] ........ [ô phút] phút (= 1h30)  ×1.5
        row = tk.Frame(body, bg=p["surface"])
        row.pack(fill="x", pady=(12, 0))
        self.lbl_hours = label(row, "", size=10, color="text2")
        self.lbl_hours.pack(side="left")
        label(row, f"×{self.mult:g}", size=11, weight="bold", color="warn").pack(side="right")
        self.lbl_conv = label(row, "", size=9, color="text3", width=8, anchor="w")
        self.lbl_conv.pack(side="right", padx=(4, 8))
        label(row, "phút", size=10, color="text2").pack(side="right")
        self.ent_hours = spinbox(row, 0, 24 * 60, width=5, increment=15, textvariable=self.var_hours, bg=p["surface"])
        self.ent_hours.pack(side="right", padx=(0, 6))

        self.lbl_hint = label(body, "", size=9, color="text3", justify="left", wraplength=390)
        self.lbl_hint.pack(anchor="w", pady=(8, 0))

        # --- Tiền thưởng / trừ tiền (phạt) ---
        tk.Frame(body, bg=p["border"], height=1).pack(fill="x", pady=(14, 0))
        grid = tk.Frame(body, bg=p["surface"])
        grid.pack(fill="x", pady=(10, 0))
        grid.grid_columnconfigure(3, weight=1)
        label(grid, "Số tiền", size=9, color="text3").grid(row=0, column=1, sticky="w", padx=(12, 0))
        label(grid, "Lý do", size=9, color="text3").grid(row=0, column=3, sticky="w", padx=(10, 0))
        self.money_ent, self.money_note = {}, {}
        rows = (("bonus", "Thưởng", "success", 1), ("penalty", "Trừ tiền", "danger", 3))
        for key, name, color, r in rows:
            label(grid, name, size=10, color=color).grid(row=r, column=0, sticky="w", pady=(6, 0))
            ent = money_entry(grid, width=10, justify="right", bg=p["surface"])
            ent.grid(row=r, column=1, sticky="w", padx=(12, 0), pady=(6, 0))
            label(grid, "đ", size=10, color="text2").grid(row=r, column=2, sticky="w", padx=(4, 0), pady=(6, 0))
            note = entry(grid, width=16, bg=p["surface"])
            note.grid(row=r, column=3, sticky="ew", padx=(10, 0), pady=(6, 0))
            text, note_txt = self._money_init[key]
            if text:
                ent.set_value(text)
            if note_txt:
                note.insert(0, note_txt)
            ent.entry.bind("<KeyRelease>", lambda e: self._update_preview(), add="+")
            note.entry.bind("<KeyRelease>", lambda e: self._update_preview(), add="+")
            self.money_ent[key], self.money_note[key] = ent, note
        # Thưởng không tính thuế (vd: thưởng lễ tết bằng hiện vật, khoản công ty đã chịu thuế...)
        ToggleSwitch(grid, "Thưởng này không tính thuế TNCN", self.var_bonus_tax_free, command=self._update_preview,
                     font_size=9, text_color="text2").grid(row=2, column=1, columnspan=3, sticky="w", padx=(12, 0), pady=(4, 0))

        label(body, "Tiền ngày này", size=9, color="text2").pack(anchor="w", pady=(12, 0))
        self.lbl_preview = label(body, "", size=15, weight="bold", kind="display", color="text")
        self.lbl_preview.pack(anchor="w")
        self.lbl_formula = label(body, "", size=9, color="text3", justify="left")
        self.lbl_formula.pack(anchor="w")

        foot = self.footer()
        RoundedButton(foot, "Lưu", command=self._save, variant="primary", width=96, height=38).pack(side="right")
        RoundedButton(foot, "Huỷ", command=self.close, variant="secondary", height=38).pack(side="right", padx=(0, 8))

        self._refresh_mode()

    # ---- giữ số đang gõ khi đổi sáng / tối (ThemedDialog dựng lại giao diện) ----
    def get_state(self):
        try:
            return {k: (self.money_ent[k].get(), self.money_note[k].get()) for k in self.money_ent}
        except Exception:
            return None

    def set_state(self, state):
        if state:
            for k, (text, note) in state.items():
                self.money_ent[k].set_value(text)
                self.money_note[k].delete(0, "end")
                self.money_note[k].insert(0, note)
            self._update_preview()

    def _money_value(self, key):
        """Số tiền thưởng / bị trừ đang nhập (ô trống = 0)."""
        ent = getattr(self, "money_ent", {}).get(key)
        raw = ent.get().strip() if ent is not None else ""
        return parse_thousands(raw) if any(ch.isdigit() for ch in raw) else 0.0

    def _money_note(self, key):
        note = getattr(self, "money_note", {}).get(key)
        return note.get().strip() if note is not None else ""

    def _working(self):
        return self.is_holiday or self.var_status.get() == STATUS_WORK

    def _is_extra(self):
        return not self.is_holiday and not self.planned and self.var_status.get() == STATUS_WORK

    def _on_hours_typed(self, var):
        """
        Gõ số giờ / phút vào ngày đang "Nghỉ" → tự chuyển sang "Đi làm".
        (Không khóa ô nhập khi Nghỉ: ô bị khóa mà vẫn focus thì bộ gõ tiếng Việt hiện chữ lơ lửng ở góc cửa sổ.)
        """
        if not self.is_holiday and self.var_status.get() == STATUS_OFF:
            raw = var.get().strip()
            try:
                typed = float(raw.replace(",", ".").rstrip("hHp").replace(":", ".") or 0) > 0
            except ValueError:
                typed = bool(raw)
            if typed:
                self.var_status.set(STATUS_WORK)
                self._refresh_mode()
                return
        self._update_preview()

    def _refresh_mode(self, *_):
        working = self._working()
        if not working:
            self.lbl_hours.configure(text="Phút tăng ca sau ca" if self.planned else "Số phút đi làm")
            self.lbl_hint.configure(text="Ngày nghỉ không tính lương. Gõ số phút vào ô là tự chuyển sang Đi làm.")
        elif self.is_holiday:
            self.lbl_hours.configure(text="Phút đi làm ngày lễ")
            self.lbl_hint.configure(text="Để trống nếu nghỉ lễ. Đi làm bao nhiêu phút thì cộng thêm phút × hệ số lễ.")
        elif self.planned:
            self.lbl_hours.configure(text="Phút tăng ca sau ca")
            self.lbl_hint.configure(text="Về sớm / nghỉ nửa buổi: giảm Số giờ làm → chỉ trả đúng số giờ đã làm. "
                                         "Tăng ca: nhập số phút (vd 90 = 1 giờ 30), tiền tính theo phút × hệ số ngày thường.")
        else:
            self.lbl_hours.configure(text="Số phút đi làm")
            self.lbl_hint.configure(text=f"Làm ngày nghỉ: cả ngày tính như tăng ca ×{self.mult:g} "
                                         f"(mặc định {self.work_minutes} phút = {fmt_minutes(self.work_minutes, long=True)}).")
            if not self.var_hours.get().strip():
                self.var_hours.set(str(self.work_minutes))
        self._update_preview()

    def _work_hours_value(self):
        """Số giờ làm của ngày đi làm theo lịch: ô trống = đủ giờ. Quá số giờ làm mỗi ngày → ValueError."""
        if not self._has_work_row():
            return self.work_hours
        raw = self.var_work.get().strip()
        if not raw:
            return self.work_hours
        val = _parse_hours(raw)
        if val > self.work_hours + 1e-9:
            raise ValueError(f"Số giờ làm tối đa {self.work_hours:g} giờ — làm quá thì nhập phần dư vào ô phút tăng ca")
        return val

    def _update_preview(self):
        if not hasattr(self, "lbl_preview"):
            return
        p = self.p
        try:
            work_h = self._work_hours_value()
            ot_m = _parse_minutes(self.var_hours.get())
        except ValueError as e:
            self.lbl_conv.configure(text="")
            self.lbl_preview.configure(text="—", fg=p["text3"])
            self.lbl_formula.configure(text=f"Chưa hợp lệ: {e}")
            return
        self.lbl_conv.configure(text=f"= {fmt_minutes(ot_m)}" if ot_m else "")
        penalty = self._money_value("penalty")
        bonus = self._money_value("bonus")
        if self.hourly <= 0 and self._working():
            self.lbl_preview.configure(text="—", fg=p["text3"])
            self.lbl_formula.configure(text="Nhập lương tháng ở tab Tiền Lương để xem số tiền")
            return

        lines, total = [], 0.0
        if not self._working():
            lines.append("Nghỉ — không tính lương ngày này")
        elif self.is_holiday:
            total += self.daily
            lines.append(f"Lương ngày lễ {_vnd(self.daily)}")
        elif self.planned:
            base = work_h * self.hourly
            total += base
            if work_h < self.work_hours - 1e-9:
                lines.append(f"Làm {work_h:g}/{self.work_hours:g} giờ = {_vnd(base)}  (trừ {_vnd(self.daily - base)})")
            else:
                lines.append(f"Lương ngày {_vnd(base)}")
        if ot_m > 0 and self._working():
            units = ot_units(ot_m, self.mult, self.app.config)   # phút quy đổi (có thể đã làm tròn xuống)
            ot = units * self.minute_rate
            total += ot
            what = "Làm" if self._is_extra() else "Tăng ca"
            rate_txt = f"{self.minute_rate:,.0f}".replace(",", ".")
            lines.append(f"{what} {ot_m} phút ({fmt_minutes(ot_m, long=True)}) × {self.mult:g} = {units:g} phút quy đổi"
                         f" × {rate_txt} đ/phút = {_vnd(ot)}")
        if bonus > 0:
            total += bonus
            note = self._money_note("bonus")
            tag = ", không tính thuế" if self.var_bonus_tax_free.get() else ""
            lines.append(f"Thưởng +{_vnd(bonus)}" + (f"  ({note}{tag})" if note else (f"  ({tag[2:]})" if tag else "")))
        if penalty > 0:
            total -= penalty
            note = self._money_note("penalty")
            lines.append(f"Bị trừ −{_vnd(penalty)}" + (f"  ({note})" if note else ""))
        if total < 0 or penalty > bonus:
            color = p["danger"]
        elif bonus > 0:
            color = p["success"]
        elif not self._working():
            color = p["text3"]
        else:
            color = p["warn"] if ot_m > 0 else p["text"]
        sign = "−" if total < 0 else ""
        self.lbl_preview.configure(text=f"{sign}{_vnd(abs(total))}", fg=color)
        self.lbl_formula.configure(text="\n".join(lines))
        if hasattr(self, "refit"):
            self.refit()

    # ================= Lưu =================
    def _save(self):
        try:
            work_h = self._work_hours_value()
            minutes = _parse_minutes(self.var_hours.get())
            penalty = self._money_value("penalty")
            bonus = self._money_value("bonus")
        except ValueError as e:
            messagebox.showerror("Chưa lưu được", f"Số giờ / phút chưa hợp lệ: {e}", parent=self)
            return
        cfg = self.app.config
        status = self.var_status.get()
        if self._is_extra() and minutes <= 0:
            status = STATUS_OFF  # làm thêm 0 giờ = không đi làm
        if self._has_work_row() and status == STATUS_WORK and work_h <= 0:
            if minutes > 0:
                messagebox.showerror("Chưa lưu được", "Số giờ làm phải lớn hơn 0. Nghỉ cả ngày thì chọn \"Nghỉ\".", parent=self)
                return
            status = STATUS_OFF  # làm 0 giờ, không tăng ca = nghỉ
        if not self.is_holiday:
            set_day_status(cfg, self.day, status)
        working = self.is_holiday or status == STATUS_WORK
        if not working:
            set_ot_minutes(cfg, self.day, None)
            set_day_work_hours(cfg, self.day, None)
        else:
            if self._is_extra() and minutes == self.work_minutes:
                # Đúng bằng giờ làm mặc định → không lưu, đổi "số giờ làm mỗi ngày" sau này vẫn ăn theo
                set_ot_minutes(cfg, self.day, None)
            else:
                set_ot_minutes(cfg, self.day, minutes)
            set_day_work_hours(cfg, self.day, work_h if self._has_work_row() else None)
        # Thưởng / bị trừ lưu riêng — ngày nghỉ cũng có thể có (vd: nghỉ không phép bị trừ)
        set_day_penalty(cfg, self.day, penalty, self._money_note("penalty"))
        set_day_bonus(cfg, self.day, bonus, self._money_note("bonus"), self.var_bonus_tax_free.get())
        if self.on_save:
            try:
                self.on_save()
            except Exception:
                log_exception_throttled(source="WorkDaySaved")
        self.destroy()
