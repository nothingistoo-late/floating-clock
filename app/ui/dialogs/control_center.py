"""
Control Center — Bảng điều khiển & thiết lập.

Bố cục: thanh điều hướng bên trái (nhóm Công việc / Hẹn giờ / Tiện ích / Giao diện) + trang nội dung
dạng thẻ, tự cuộn khi dài. Mỗi trang dựng 1 lần rồi giữ lại (chuyển trang không mất chữ đang nhập).
Đổi giao diện Sáng / Tối: dựng lại toàn bộ, giữ nguyên trang đang xem.
"""
import copy
import time
import tkinter as tk
from datetime import datetime
from tkinter import colorchooser, messagebox, ttk  # noqa: F401 (colorchooser giữ tương thích import cũ)

from app.constants import APP_VERSION, CITY_COORDINATES, POMO_DURATION_LIMITS
from app.core.autostart import is_start_with_windows, set_start_with_windows
from app.core.packaging import is_msix_packaged
from app.core.holidays import next_occurrence
from app.core.salary_calculator import calculate_salary_info, get_payday_countdown_info
from app.core.tax_calculator import (
    DEFAULT_DEPENDENT_DEDUCTION,
    DEFAULT_PERSONAL_DEDUCTION,
    DEFAULT_TAX_BRACKETS,
    brackets_to_config,
    describe_brackets,
    get_tax_settings,
    parse_brackets,
)
from app.core.text_utils import parse_number, strip_emoji
from app.core.work_calendar import describe_weekdays, fmt_minutes, get_salary_period, get_work_weekdays, summarize_days
from app.messages import HELP_TEXTS, HOLIDAYS_DATA, STORE_TEXTS
from app.services.sound_service import sound_mgr
from app.ui import theme
from app.ui.widgets import (
    Dropdown, FormGrid, InfoIcon, NavItem, RoundedButton, ScrollFrame, Segmented, Slider, ThemedDialog, ToggleSwitch,
    entry, format_thousands, label, money_entry, parse_thousands, spinbox,
)

INFO = HELP_TEXTS["info"]

# Thứ tự trang cũ (tab index) — giữ để open_control_center(initial_tab=1) vẫn mở đúng trang Tiền lương
OLD_TAB_KEYS = ["target", "salary", "weather", "sound", "holidays", "timer", "alarm", "stopwatch", "pomodoro", "display"]

NAV = [
    ("Công việc", [("target", "Giờ làm & tan làm"), ("salary", "Tiền lương"), ("holidays", "Ngày lễ & ngày lương")]),
    ("Hẹn giờ", [("timer", "Đếm ngược"), ("alarm", "Báo thức"), ("stopwatch", "Bấm giờ"), ("pomodoro", "Pomodoro")]),
    ("Tiện ích", [("weather", "Thời tiết"), ("sound", "Âm thanh tập trung")]),
    ("Giao diện", [("display", "Giao diện & AI")]),
    ("Trợ giúp", [("help", HELP_TEXTS["page_title"])]),
]

PAGE_INFO = {
    "target": ("Giờ làm & tan làm", "Đồng hồ tự nhận diện thứ trong tuần và đếm ngược tới giờ tan làm."),
    "salary": ("Tiền lương", "Đếm tiền lương theo từng giây trong giờ làm, kèm tăng ca và BHXH."),
    "holidays": ("Ngày lễ & ngày lương", "Đếm ngược ngày nhận lương và các dịp lễ, hỗ trợ lễ Âm lịch."),
    "timer": ("Đếm ngược", "Hẹn giờ nhanh hoặc tự nhập số phút."),
    "alarm": ("Báo thức", "Báo thức lặp lại hằng ngày, có báo lại 5 phút."),
    "stopwatch": ("Bấm giờ", "Đo thời gian chính xác tới 1/100 giây, ghi vòng."),
    "pomodoro": ("Pomodoro", "Tập trung 25 phút, nghỉ ngắn 5 phút; sau mỗi 4 phiên nghỉ dài 15 phút."),
    "weather": ("Thời tiết", "Nhiệt độ và tình trạng thời tiết thời gian thực từ Open-Meteo."),
    "sound": ("Âm thanh tập trung", "Âm thanh tự nhiên phát lặp nhẹ nhàng giúp tập trung khi làm việc."),
    "display": ("Giao diện & AI", "Chế độ sáng tối, các thành phần trên đồng hồ và câu động viên bằng AI."),
    "help": (HELP_TEXTS["page_title"], HELP_TEXTS["page_sub"]),
}

WIN_W, WIN_H = 900, 720

# Giới hạn ô nhập lương: chặn số vô lý (gõ nhầm cả trăm chữ số → float vô cực, làm hỏng mọi phép tính)
MAX_MONEY = 1_000_000_000_000      # 1.000 tỷ đ
MAX_OT_MULTIPLIER = 10


class ControlCenterDialog(ThemedDialog):
    PAD_X, PAD_Y = 0, 0

    def __init__(self, master_app, initial_tab=0):
        super().__init__(master_app, "Bảng điều khiển", width=WIN_W, resizable=True)
        self.app = master_app
        self.minsize(760, 520)
        self.current_page = self._resolve_page(initial_tab)
        self.pages = {}
        self.nav_items = {}
        self.show()
        self.after(2000, self._salary_preview_loop)

    # ================= Khung chung =================
    @staticmethod
    def _resolve_page(key):
        if isinstance(key, int):
            return OLD_TAB_KEYS[key] if 0 <= key < len(OLD_TAB_KEYS) else "target"
        return key if key in PAGE_INFO else "target"

    def _fit(self, center=False):
        if center:
            sw, sh = self.winfo_screenwidth(), self.winfo_screenheight()
            h = min(WIN_H, sh - 80)
            self.geometry(f"{WIN_W}x{h}+{(sw - WIN_W) // 2}+{max(0, (sh - h) // 2 - 20)}")

    def get_state(self):
        return self.current_page

    def set_state(self, state):
        if state:
            self.select_page(state)

    def build(self, body):
        p = self.p
        self.pages = {}
        self.nav_items = {}
        body.configure(bg=p["bg"])

        # --- Thanh điều hướng (tự cuộn khi màn hình thấp không đủ chỗ cho mọi mục) ---
        side_box = tk.Frame(body, bg=p["bg"], width=224)
        side_box.pack(side="left", fill="y")
        side_box.pack_propagate(False)
        nav_scroll = ScrollFrame(side_box, bg=p["bg"])
        nav_scroll.pack(fill="both", expand=True)
        side = nav_scroll.inner
        side.configure(padx=12, pady=12)  # Frame chỉ nhận 1 số cho pady
        label(side, "Floating Clock", size=14, weight="bold", kind="display", bg=p["bg"]).pack(anchor="w", padx=8)
        label(side, f"Phiên bản {APP_VERSION}", size=9, color="text3", bg=p["bg"]).pack(anchor="w", padx=8, pady=(0, 10))
        for group, items in NAV:
            label(side, group.upper(), size=9, weight="bold", color="text3", bg=p["bg"]).pack(anchor="w", padx=8, pady=(12, 4))
            for key, name in items:
                item = NavItem(side, name, command=lambda k=key: self.select_page(k), bg=p["bg"])
                item.pack(anchor="w", pady=1)
                self.nav_items[key] = item
        nav_scroll.bind_wheel()

        tk.Frame(body, bg=p["border"], width=1).pack(side="left", fill="y")

        # --- Vùng nội dung ---
        self.scroll = ScrollFrame(body, bg=p["bg"])
        self.scroll.pack(side="left", fill="both", expand=True)
        self.select_page(self.current_page or "target")

    def select_page(self, key):
        key = self._resolve_page(key)
        self.current_page = key
        for k, item in self.nav_items.items():
            item.set_selected(k == key)
        for k, frame in self.pages.items():
            if k != key:
                frame.pack_forget()
        if key not in self.pages:
            frame = tk.Frame(self.scroll.inner, bg=self.p["bg"], padx=28, pady=22)
            title, sub = PAGE_INFO[key]
            label(frame, title, size=20, weight="bold", kind="display", bg=self.p["bg"]).pack(anchor="w")
            label(frame, sub, size=10, color="text2", bg=self.p["bg"], wraplength=600, justify="left").pack(anchor="w", pady=(2, 16))
            getattr(self, f"_page_{key}")(frame)
            self.pages[key] = frame
            self.scroll.bind_wheel()
        self.pages[key].pack(fill="both", expand=True)
        self.scroll.scroll_top()
        if key == "salary":
            self._refresh_salary_preview()

    # ---- thẻ & tiện ích ----
    def _card(self, parent, title=None, hint=None):
        p = self.p
        outer = tk.Frame(parent, bg=p["surface"], padx=20, pady=16)
        outer.pack(fill="x", pady=(0, 12))
        if title:
            label(outer, title, size=12, weight="bold", bg=p["surface"]).pack(anchor="w")
        if hint:
            label(outer, hint, size=9, color="text3", bg=p["surface"], wraplength=560, justify="left").pack(anchor="w", pady=(2, 0))
        body = tk.Frame(outer, bg=p["surface"])
        body.pack(fill="x", pady=(10, 0) if (title or hint) else 0)
        return body

    def _row(self, parent, pady=(10, 0)):
        r = tk.Frame(parent, bg=self.p["surface"])
        r.pack(fill="x", pady=pady)
        return r

    def _btn(self, parent, text, command, variant="secondary", **kw):
        return RoundedButton(parent, text, command=command, variant=variant, bg=self.p["surface"], height=kw.pop("height", 36), **kw)

    def _info(self, parent, key):
        """Biểu tượng (i) giải thích (chữ ở HELP_TEXTS["info"][key]) — người gọi tự pack / grid."""
        return InfoIcon(parent, INFO[key], bg=self.p["surface"])

    def _toggle_grid(self, parent, toggles):
        """
        Lưới 2 cột công tắc. toggles: (chữ, giá trị, hàm xử lý, khóa giải thích hoặc None).
        Biến của mỗi công tắc lưu ở self._toggle_vars[tên hàm xử lý].
        """
        grid = tk.Frame(parent, bg=self.p["surface"])
        grid.pack(fill="x")
        for i, (text, val, cmd, info) in enumerate(toggles):
            var = tk.BooleanVar(value=val)
            self._toggle_vars[cmd.__name__] = var
            cell = tk.Frame(grid, bg=self.p["surface"])
            cell.grid(row=i // 2, column=i % 2, sticky="w", padx=(0, 28), pady=4)
            ToggleSwitch(cell, text, var, command=cmd).pack(side="left")
            if info:
                self._info(cell, info).pack(side="left", padx=(6, 0))
        return grid

    @staticmethod
    def _int(value, default=0):
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return default

    # =====================================================================
    # Giờ làm & tan làm
    # =====================================================================
    def _page_target(self, page):
        work_cfg = self.app.config.get("work_departure", {})
        c = self._card(page, "Lịch giờ làm", "Nhập theo dạng giờ:phút, ví dụ 08:30.")
        form = FormGrid(c)
        self.ent_start_time = form.row("Bắt đầu làm", entry(form, width=8, justify="center", numeric=True))
        self.ent_mon_fri = form.row("Tan làm thứ 2 – thứ 6", entry(form, width=8, justify="center", numeric=True))
        self.ent_sat = form.row("Tan làm thứ 7", entry(form, width=8, justify="center", numeric=True))
        self.ent_lunch_start = form.row("Nghỉ trưa từ", entry(form, width=8, justify="center", numeric=True))
        self.ent_lunch_end = form.row("Nghỉ trưa đến", entry(form, width=8, justify="center", numeric=True))
        for ent, key, default in ((self.ent_start_time, "start_time", "08:30"), (self.ent_mon_fri, "mon_fri_time", "17:45"),
                                  (self.ent_sat, "sat_time", "16:00"), (self.ent_lunch_start, "lunch_start", "12:00"),
                                  (self.ent_lunch_end, "lunch_end", "13:15")):
            ent.insert(0, work_cfg.get(key, default))
        form.pack(fill="x")
        self._btn(self._row(c, (14, 0)), "Lưu giờ làm", self._save_work_schedule, "primary").pack(side="left")

        c = self._card(page, "Đếm ngược tan làm hôm nay")
        row = self._row(c, 0)
        self.lbl_today_dep = label(row, "", size=11, bg=self.p["surface"])
        self.lbl_today_dep.pack(side="left")
        self._btn(row, "Bắt đầu đếm ngược", self._start_today_departure, "primary").pack(side="right")
        self._refresh_today_dep_label()

        c = self._card(page, "Đếm tới một mốc giờ tuỳ ý")
        row = self._row(c, 0)
        # Nút pack TRƯỚC để luôn giữ đủ chỗ; ô Nhãn pack SAU CÙNG nên thiếu chỗ thì nó tự co lại
        self._btn(row, "Bắt đầu đếm", self._apply_custom_target).pack(side="right", padx=(12, 0))
        label(row, "Giờ", color="text2", bg=self.p["surface"]).pack(side="left")
        self.spin_tgt_h = spinbox(row, 0, 23, width=4, value="17")
        self.spin_tgt_h.pack(side="left", padx=(8, 14))
        label(row, "Phút", color="text2", bg=self.p["surface"]).pack(side="left")
        self.spin_tgt_m = spinbox(row, 0, 59, width=4, value="45")
        self.spin_tgt_m.pack(side="left", padx=(8, 14))
        label(row, "Nhãn", color="text2", bg=self.p["surface"]).pack(side="left")
        self.ent_tgt_label = entry(row, width=14)
        self.ent_tgt_label.insert(0, "Tan làm")
        self.ent_tgt_label.pack(side="left", padx=(8, 0), fill="x", expand=True)

    def _refresh_today_dep_label(self):
        today_dep, today_tag = self.app.get_today_departure_info(datetime.now())
        self.lbl_today_dep.configure(text=f"{today_tag}: tan làm lúc {today_dep[:5]}")

    def _save_work_schedule(self):
        try:
            vals = {
                "start_time": (self.ent_start_time.get().strip(), "Bắt đầu làm"),
                "mon_fri_time": (self.ent_mon_fri.get().strip(), "Tan làm thứ 2 – thứ 6"),
                "sat_time": (self.ent_sat.get().strip(), "Tan làm thứ 7"),
                "lunch_start": (self.ent_lunch_start.get().strip(), "Nghỉ trưa từ"),
                "lunch_end": (self.ent_lunch_end.get().strip(), "Nghỉ trưa đến"),
            }
            for val, name in vals.values():
                parts = val.split(":")
                if len(parts) != 2 or not (0 <= int(parts[0]) <= 23 and 0 <= int(parts[1]) <= 59):
                    raise ValueError(f"Giờ \"{name}\" chưa đúng dạng giờ:phút (vd 08:30)")
            wd = self.app.config.setdefault("work_departure", {})
            for key, (val, _name) in vals.items():
                wd[key] = val
            self.app.save_config()
            self._refresh_today_dep_label()
            messagebox.showinfo("Đã lưu", "Đã lưu giờ làm và giờ nghỉ trưa.", parent=self)
        except Exception as e:
            messagebox.showerror("Chưa lưu được", str(e), parent=self)

    def _start_today_departure(self):
        today_dep, today_tag = self.app.get_today_departure_info(datetime.now())
        self.app.config["target_time_str"] = today_dep
        self.app.config["target_time_label"] = f"Tan làm ({today_tag})"
        self.app.config["target_time_active"] = True
        self.app.config["target_time_is_work"] = True
        self.app.switch_mode("target_time")
        self.app.save_config()

    def _apply_custom_target(self):
        try:
            h, m = int(self.spin_tgt_h.get()), int(self.spin_tgt_m.get())
            if not (0 <= h <= 23 and 0 <= m <= 59):
                raise ValueError()
            self.app.config["target_time_str"] = f"{h:02d}:{m:02d}:00"
            self.app.config["target_time_label"] = self.ent_tgt_label.get().strip() or "Mục tiêu"
            self.app.config["target_time_active"] = True
            self.app.config["target_time_is_work"] = False
            self.app.switch_mode("target_time")
            self.app.save_config()
        except Exception:
            messagebox.showerror("Chưa đúng", "Giờ hoặc phút không hợp lệ.", parent=self)

    # =====================================================================
    # Tiền lương
    # =====================================================================
    def _page_salary(self, page):
        sal = self.app.config.get("salary", {})
        self.var_sal_enabled = tk.BooleanVar(value=sal.get("enabled", False))
        self.var_sal_show_daily = tk.BooleanVar(value=sal.get("show_daily", True))
        self.var_sal_show_monthly = tk.BooleanVar(value=sal.get("show_monthly", True))
        self.var_sal_hidden = tk.BooleanVar(value=sal.get("hidden", False))
        self.var_sal_cycle = tk.StringVar(value=sal.get("calc_cycle", "calendar_month"))
        self.var_deduct_bhxh = tk.BooleanVar(value=sal.get("deduct_bhxh", False))
        self.var_clock_display = tk.StringVar(value=sal.get("clock_display", "gross"))

        c = self._card(page, "Bộ đếm lương")
        ToggleSwitch(c, "Hiện tiền lương trên đồng hồ", self.var_sal_enabled).pack(anchor="w")
        row = self._row(c, (6, 0))
        ToggleSwitch(row, "Lương hôm nay", self.var_sal_show_daily).pack(side="left", padx=(0, 20))
        ToggleSwitch(row, "Lương cả tháng / kỳ", self.var_sal_show_monthly).pack(side="left", padx=(0, 20))
        ToggleSwitch(row, "Che số tiền", self.var_sal_hidden).pack(side="left")
        self._info(row, "salary_hidden").pack(side="left", padx=(6, 0))

        c = self._card(page, "Lương & kỳ tính")
        form = FormGrid(c)
        self.ent_salary_monthly = form.row("Lương tháng (VNĐ)", money_entry(form, width=16, size=11, value=sal.get("monthly", 15000000)))
        cal = tk.Frame(form, bg=self.p["surface"])
        self.lbl_work_calendar = label(cal, "", bg=self.p["surface"])
        self.lbl_work_calendar.pack(side="left")
        self._btn(cal, "Lịch & ngày nghỉ...", lambda: self.app.open_work_calendar_dialog(on_change=self._on_work_calendar_changed),
                  height=32, font_size=9).pack(side="left", padx=(12, 0))
        form.row("Lịch đi làm", cal)
        self.ent_sal_hours = form.row("Số giờ làm mỗi ngày", entry(form, width=6, justify="center", numeric=True),
                                      info=INFO["salary_hours"])
        self.ent_sal_hours.insert(0, str(sal.get("work_hours", 8.0)))
        form.row("Kỳ tính lương", Segmented(form, [("calendar_month", "Tháng dương"), ("payday_cycle", "Theo kỳ nhận lương")],
                                                  self.var_sal_cycle, bg=self.p["surface"]), info=INFO["salary_cycle"])
        self.spin_sal_payday = form.row("Ngày nhận lương", spinbox(form, 1, 31, width=4, value=self.app.config.get("payday_day", 5)))
        form.pack(fill="x")
        label(c, "Giờ nghỉ trưa chỉnh ở trang Giờ làm & tan làm.", size=9, color="text3", bg=self.p["surface"]).pack(anchor="w", pady=(6, 0))
        self._refresh_work_calendar_label()

        c = self._card(page, "Hệ số tăng ca",
                       "Tiền tăng ca = giờ × đơn giá giờ × hệ số. Đếm trực tiếp: sau tan làm bấm \"Bắt đầu tăng ca\" trên đồng hồ. "
                       "Ghi bù / làm thêm ngày nghỉ: chuột phải vào ngày đó trong Lịch đi làm.")
        row = self._row(c, 0)
        self.ent_ot_wd = self._ot_field(row, "Ngày thường", sal.get("ot_multiplier_weekday", 1.5))
        self.ent_ot_sun = self._ot_field(row, "Ngày nghỉ / CN", sal.get("ot_multiplier_sunday", 2.0))
        self.ent_ot_hol = self._ot_field(row, "Ngày lễ", sal.get("ot_multiplier_holiday", 3.0))
        self.var_ot_round = tk.BooleanVar(value=bool(sal.get("ot_round_down_minutes", True)))
        ToggleSwitch(c, "Làm tròn xuống phút quy đổi mỗi ngày (vd 75 phút × 1.5 = 112,5 → 112 phút)",
                     self.var_ot_round).pack(anchor="w", pady=(10, 0))
        label(c, "Bật nếu bảng lương công ty tính phút quy đổi là số nguyên (máy chấm công thường làm vậy).",
              size=9, color="text3", bg=self.p["surface"]).pack(anchor="w", pady=(2, 0))

        c = self._card(page, "Bảo hiểm xã hội (ước lượng)")
        ToggleSwitch(c, "Trừ BHXH người lao động khi tính lương Net", self.var_deduct_bhxh).pack(anchor="w")
        form = FormGrid(c)
        base = float(sal.get("bhxh_base") or 0) or float(sal.get("monthly", 15000000))
        self.ent_bhxh_base = form.row("Mức lương đóng BHXH", money_entry(form, width=16, value=base), info=INFO["bhxh_base"])
        self.ent_bhxh_rate = form.row("Tỷ lệ người lao động đóng (%)", entry(form, width=6, justify="center", numeric=True),
                                      info=INFO["bhxh_rate"])
        self.ent_bhxh_rate.insert(0, str(sal.get("bhxh_rate_pct", 10.5)))
        self.var_bhxh_round = tk.BooleanVar(value=bool(sal.get("bhxh_round_thousand", True)))
        form.full(ToggleSwitch(form, "Làm tròn tiền đóng tới nghìn (vd 602.700 → 603.000)", self.var_bhxh_round))
        form.pack(fill="x", pady=(6, 0))

        # --- Thuế TNCN ---
        tax = get_tax_settings(self.app.config)
        self.var_deduct_tax = tk.BooleanVar(value=tax["enabled"])
        c = self._card(page, "Thuế thu nhập cá nhân (ước lượng)",
                       "Thu nhập tính thuế = lương + tăng ca − phần tăng ca được miễn thuế − BHXH − giảm trừ gia cảnh, "
                       "rồi áp biểu thuế lũy tiến. Số mặc định theo quy định từ năm 2026 — luật đổi thì sửa lại ở đây.")
        ToggleSwitch(c, "Trừ thuế TNCN khi tính lương Net", self.var_deduct_tax).pack(anchor="w")
        form = FormGrid(c)
        self.spin_tax_dep = form.row("Số người phụ thuộc", spinbox(form, 0, 20, width=4, value=tax["dependents"]),
                                     info=INFO["tax_dependents"])
        self.ent_tax_personal = form.row("Giảm trừ bản thân / tháng", money_entry(form, width=16, value=tax["personal_deduction"]))
        self.ent_tax_dependent = form.row("Giảm trừ mỗi người phụ thuộc", money_entry(form, width=16, value=tax["dependent_deduction"]))
        limits, rates = describe_brackets(tax["brackets"])
        self.ent_tax_limits = form.row("Mốc các bậc (triệu đồng)", entry(form, width=22, numeric=True), hint="vd: 10, 30, 60, 100")
        self.ent_tax_limits.insert(0, limits)
        self.ent_tax_rates = form.row("Thuế suất từng bậc (%)", entry(form, width=22, numeric=True), hint="nhiều hơn số mốc 1 bậc")
        self.ent_tax_rates.insert(0, rates)
        form.pack(fill="x", pady=(6, 0))
        self._btn(c, "Về mặc định 2026", self._reset_tax_fields, height=32, font_size=9).pack(anchor="w", pady=(6, 0))

        c = self._card(page, "Hiển thị")
        form = FormGrid(c)
        form.row("Đồng hồ hiện", Segmented(form, [("gross", "Gross"), ("net", "Net (trừ BHXH & thuế)")],
                                           self.var_clock_display, bg=self.p["surface"]), info=INFO["clock_display"])
        form.pack(fill="x")

        c = self._card(page, "Xem trước")
        self.lbl_sal_preview = label(c, "", color="text2", bg=self.p["surface"], justify="left", anchor="w")
        self.lbl_sal_preview.pack(fill="x")

        RoundedButton(page, "Lưu thiết lập lương", command=self._save_salary_settings, variant="primary",
                      bg=self.p["bg"], height=40).pack(anchor="w", pady=(4, 0))
        page.after(200, self._refresh_salary_preview)

    def _reset_tax_fields(self):
        """Đưa giảm trừ gia cảnh & biểu thuế về mặc định 2026 (chưa lưu — bấm Lưu thiết lập lương)."""
        self.ent_tax_personal.set_value(format_thousands(DEFAULT_PERSONAL_DEDUCTION))
        self.ent_tax_dependent.set_value(format_thousands(DEFAULT_DEPENDENT_DEDUCTION))
        limits, rates = describe_brackets(DEFAULT_TAX_BRACKETS)
        self.ent_tax_limits.set_value(limits)
        self.ent_tax_rates.set_value(rates)

    def _ot_field(self, row, name, value):
        box = tk.Frame(row, bg=self.p["surface"])
        box.pack(side="left", padx=(0, 22))
        label(box, name, size=9, color="text2", bg=self.p["surface"]).pack(anchor="w")
        e = entry(box, width=6, justify="center", numeric=True)
        e.insert(0, str(value))
        e.pack(anchor="w", pady=(4, 0))
        return e

    def _refresh_work_calendar_label(self):
        try:
            cfg = self.app.config
            start, end, lbl = get_salary_period(datetime.now(), cfg)
            s = summarize_days(start, end, cfg)
            txt = f"{describe_weekdays(get_work_weekdays(cfg))}  ·  {lbl}: {s['standard']} ngày công"
            if s["off"]:
                txt += f", nghỉ {s['off']}"
            if s["extra"]:
                txt += f", làm thêm {s['extra']}"
            if s["short_hours"]:
                txt += f", làm thiếu {s['short_hours']:g}h"
            if s["ot_minutes"]:
                txt += f", tăng ca {fmt_minutes(s['ot_minutes'])}"
            self.lbl_work_calendar.configure(text=txt)
        except Exception:
            pass

    def _on_work_calendar_changed(self):
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        if "salary" in self.pages:
            self._refresh_work_calendar_label()
            self._refresh_salary_preview()

    def _salary_preview_loop(self):
        try:
            if not self.winfo_exists():
                return
            if self.current_page == "salary":
                self._refresh_salary_preview()
            self.after(2000, self._salary_preview_loop)
        except Exception:
            pass

    def _refresh_salary_preview(self):
        if "salary" not in self.pages and not hasattr(self, "lbl_sal_preview"):
            return
        try:
            info = calculate_salary_info(datetime.now(), self.app.config, self.app.get_today_departure_info)
            if not info:
                self.lbl_sal_preview.configure(text="Bật \"Hiện tiền lương trên đồng hồ\" rồi bấm Lưu để xem trước.")
                return

            def v(n):
                return f"{int(n):,} đ".replace(",", ".")

            # Font chữ tỉ lệ → không căn cột bằng dấu cách, viết thành câu liền
            lines = [
                f"Hôm nay: {v(info.get('daily_gross', 0))} gross  ·  {v(info.get('daily_net', 0))} net",
                f"{info.get('cycle_label', 'Tháng')}: {v(info.get('month_gross', 0))} gross  ·  {v(info.get('month_net', 0))} net",
            ]
            if info.get("ot_active"):
                lines.append(f"Tăng ca: {fmt_minutes(info.get('ot_minutes', 0), long=True)} ×{info.get('ot_multiplier_used', 1):g} = {v(info.get('ot_earned', 0))}")
            if info.get("deduct_bhxh"):
                lines.append(f"BHXH cả kỳ: {v(info.get('bhxh_month', 0))}  (mức đóng {v(info.get('bhxh_base', 0))} × {info.get('bhxh_rate_pct', 10.5):g}%)")
            if info.get("bonus_month", 0) > 0:
                lines.append(f"Tiền thưởng tới hôm nay: +{v(info.get('bonus_month', 0))}")
            if info.get("penalty_month", 0) > 0:
                lines.append(f"Bị trừ tiền (phạt) tới hôm nay: −{v(info.get('penalty_month', 0))}")
            if info.get("tax_enabled"):
                if info.get("tax_period_full", 0) > 0:
                    lines.append(f"Thuế TNCN cả kỳ (dự kiến): {v(info.get('tax_period_full', 0))}  ·  "
                                 f"thu nhập tính thuế {v(info.get('tax_taxable', 0))}")
                else:
                    lines.append(f"Thuế TNCN: 0 đ — thu nhập sau BHXH chưa vượt mức giảm trừ {v(info.get('tax_deduction', 0))}")
            self.lbl_sal_preview.configure(text="\n".join(lines))
        except Exception as e:
            try:
                self.lbl_sal_preview.configure(text=f"Chưa xem trước được: {e}")
            except Exception:
                pass

    def _save_salary_settings(self):
        try:
            mon = parse_thousands(self.ent_salary_monthly.get())
            if mon > MAX_MONEY:
                raise ValueError("Lương tháng quá lớn")
            hrs = parse_number(self.ent_sal_hours.get(), "Số giờ làm mỗi ngày", 0, 24)
            p_val = int(self.spin_sal_payday.get().strip())
            if not (1 <= p_val <= 31):
                raise ValueError("Ngày nhận lương phải từ 1 đến 31")
            ot_wd = parse_number(self.ent_ot_wd.get(), "Hệ số tăng ca ngày thường", 0, MAX_OT_MULTIPLIER)
            ot_sun = parse_number(self.ent_ot_sun.get(), "Hệ số tăng ca ngày nghỉ", 0, MAX_OT_MULTIPLIER)
            ot_hol = parse_number(self.ent_ot_hol.get(), "Hệ số tăng ca ngày lễ", 0, MAX_OT_MULTIPLIER)
            bhxh_base = parse_thousands(self.ent_bhxh_base.get())
            bhxh_rate = parse_number(self.ent_bhxh_rate.get(), "Tỷ lệ BHXH (%)", 0, 100, allow_low=True)
            tax_dep = int(self.spin_tax_dep.get().strip() or 0)
            if not (0 <= tax_dep <= 20):
                raise ValueError("Số người phụ thuộc phải từ 0 đến 20")
            tax_personal = parse_thousands(self.ent_tax_personal.get())
            tax_dependent = parse_thousands(self.ent_tax_dependent.get())
            if max(bhxh_base, tax_personal, tax_dependent) > MAX_MONEY:
                raise ValueError("Số tiền nhập quá lớn")
            tax_brackets = parse_brackets(self.ent_tax_limits.get(), self.ent_tax_rates.get())

            self.app.config["payday_day"] = p_val
            sal = self.app.config.setdefault("salary", {})
            sal.update({
                "monthly": mon, "work_hours": hrs, "calc_cycle": self.var_sal_cycle.get(),
                "enabled": self.var_sal_enabled.get(), "show_daily": self.var_sal_show_daily.get(),
                "show_monthly": self.var_sal_show_monthly.get(), "hidden": self.var_sal_hidden.get(),
                "ot_multiplier_weekday": ot_wd, "ot_multiplier_sunday": ot_sun, "ot_multiplier_holiday": ot_hol,
                "ot_round_down_minutes": self.var_ot_round.get(),
                "deduct_bhxh": self.var_deduct_bhxh.get(), "bhxh_base": bhxh_base, "bhxh_rate_pct": bhxh_rate,
                "bhxh_round_thousand": self.var_bhxh_round.get(),
                "clock_display": self.var_clock_display.get(),
                "tax": {
                    "enabled": self.var_deduct_tax.get(), "dependents": tax_dep,
                    "personal_deduction": tax_personal, "dependent_deduction": tax_dependent,
                    "brackets": brackets_to_config(tax_brackets),
                },
            })
            self.app.save_config()
            self.app.update_extra_info_visibility()
            self._refresh_salary_preview()
            self._refresh_work_calendar_label()
            messagebox.showinfo("Đã lưu", "Đã lưu thiết lập tiền lương.", parent=self)
        except Exception as e:
            messagebox.showerror("Chưa lưu được", f"Thông số chưa hợp lệ: {e}", parent=self)

    # =====================================================================
    # Ngày lễ & ngày lương
    # =====================================================================
    def _page_holidays(self, page):
        p = self.p
        c = self._card(page, "Sắp tới", "Bấm chọn một dịp lễ để sửa ở thẻ bên dưới.")
        self.tree_milestones = ttk.Treeview(c, columns=("name", "days", "date"), show="headings", height=8)
        self.tree_milestones.heading("name", text="Dịp lễ / cột mốc", anchor="w")
        self.tree_milestones.heading("days", text="Còn lại")
        self.tree_milestones.heading("date", text="Ngày diễn ra")
        self.tree_milestones.column("name", width=250, anchor="w")
        self.tree_milestones.column("days", width=110, anchor="center")
        self.tree_milestones.column("date", width=170, anchor="center")
        self.tree_milestones.pack(fill="x")
        self.tree_milestones.bind("<<TreeviewSelect>>", self._on_holiday_selected)
        self._editing_holiday_idx = None
        row = self._row(c, (12, 0))
        self._btn(row, "Xoá dịp lễ đã chọn", self._delete_selected_holiday, "ghost").pack(side="left")
        self._btn(row, "Khôi phục danh sách mặc định", self._reset_default_holidays, "ghost").pack(side="left", padx=(6, 0))

        self.hol_card_title = tk.StringVar(value="Thêm dịp lễ mới")
        outer = tk.Frame(page, bg=p["surface"], padx=20, pady=16)
        outer.pack(fill="x", pady=(0, 12))
        tk.Label(outer, textvariable=self.hol_card_title, font=theme.font(self, 12, "bold"), bg=p["surface"], fg=p["text"]).pack(anchor="w")
        form = FormGrid(outer)
        form.pack(fill="x", pady=(10, 0))

        self.var_hol_day = tk.StringVar(value="1")
        self.var_hol_month = tk.StringVar(value="1")
        self.var_hol_before = tk.StringVar(value="0")
        self.var_hol_days = tk.StringVar(value="1")
        self.var_hol_lunar = tk.BooleanVar(value=False)
        self.var_hol_day_off = tk.BooleanVar(value=True)

        self.ent_new_holiday_name = form.row("Tên dịp lễ", entry(form, width=30))
        when = tk.Frame(form, bg=p["surface"])
        label(when, "Ngày", color="text2", bg=p["surface"]).pack(side="left")
        spinbox(when, 1, 31, width=4, textvariable=self.var_hol_day).pack(side="left", padx=(8, 14))
        label(when, "Tháng", color="text2", bg=p["surface"]).pack(side="left")
        spinbox(when, 1, 12, width=4, textvariable=self.var_hol_month).pack(side="left", padx=(8, 14))
        ToggleSwitch(when, "Âm lịch", self.var_hol_lunar).pack(side="left")
        self._info(when, "holiday_lunar").pack(side="left", padx=(6, 0))
        form.row("Ngày mốc", when)
        span = tk.Frame(form, bg=p["surface"])
        label(span, "Nghỉ trước mốc", color="text2", bg=p["surface"]).pack(side="left")
        spinbox(span, 0, 10, width=4, textvariable=self.var_hol_before).pack(side="left", padx=(8, 4))
        label(span, "ngày   ·   tổng", color="text2", bg=p["surface"]).pack(side="left", padx=(0, 8))
        spinbox(span, 1, 15, width=4, textvariable=self.var_hol_days).pack(side="left", padx=(0, 4))
        label(span, "ngày nghỉ", color="text2", bg=p["surface"]).pack(side="left")
        form.row("Kỳ nghỉ", span, info=INFO["holiday_span"])
        form.row("", ToggleSwitch(form, "Nghỉ hưởng lương (bỏ chọn nếu chỉ muốn đếm ngược)", self.var_hol_day_off))
        self.lbl_hol_preview = label(form, "", size=9, color="text3", bg=p["surface"], justify="left", anchor="w")
        form.row("", self.lbl_hol_preview)

        row = self._row(outer, (12, 0))
        self._btn(row, "Thêm mới", self._add_custom_holiday, "primary").pack(side="left")
        self.btn_hol_save = self._btn(row, "Lưu thay đổi", self._save_edited_holiday)
        self.btn_hol_save.pack(side="left", padx=(8, 0))
        self.btn_hol_save.set_enabled(False)
        self._btn(row, "Bỏ chọn", self._clear_holiday_form, "ghost").pack(side="left", padx=(4, 0))

        for var in (self.var_hol_day, self.var_hol_month, self.var_hol_before, self.var_hol_days, self.var_hol_lunar, self.var_hol_day_off):
            var.trace_add("write", lambda *_: self._update_holiday_preview())
        self._update_holiday_preview()
        self._populate_milestones_list()

    def _spin_style(self):
        p = self.p
        return dict(width=4, font=theme.font(self, 10), justify="center", bg=p["surface2"], fg=p["text"],
                    insertbackground=p["text"], buttonbackground=p["surface2"], relief="flat", bd=0,
                    highlightthickness=1, highlightbackground=p["border"], highlightcolor=p["accent"])

    def _populate_milestones_list(self):
        tree = self.tree_milestones
        for item in tree.get_children():
            tree.delete(item)
        now = datetime.now()
        today = now.date()
        p_days, p_date = get_payday_countdown_info(now, self.app.config.get("payday_day", 5))
        if p_date:
            tree.insert("", "end", values=("Ngày nhận lương", "Hôm nay" if p_days == 0 else f"{p_days} ngày", p_date))

        events = []
        for idx, h in enumerate(self.app.config.get("holidays", HOLIDAYS_DATA)):
            try:
                span = next_occurrence(h, today)
                if span:
                    events.append((h, span, idx))
            except Exception:
                pass
        for h, (anchor, start, end), idx in sorted(events, key=lambda x: x[1][1]):
            name = strip_emoji(h.get("name", "Dịp lễ")) or "Dịp lễ"
            if start <= today <= end:
                days_txt = "Đang nghỉ" if h.get("day_off", True) else "Hôm nay"
            else:
                days_txt = f"{max(0, (anchor - today).days)} ngày"
            date_txt = start.strftime("%d/%m/%Y") if start == end else f"{start.strftime('%d/%m')} – {end.strftime('%d/%m/%Y')}"
            tree.insert("", "end", values=(name, days_txt, date_txt), tags=(str(idx),))

    # ---- form thêm / sửa lễ (logic giữ nguyên bản trước) ----
    def _read_holiday_form(self, base=None, show_errors=True):
        def _fail(msg):
            if show_errors:
                messagebox.showerror("Chưa đúng", msg, parent=self)
            return None

        name = self.ent_new_holiday_name.get().strip()
        if show_errors and not name:
            return _fail("Vui lòng nhập tên dịp lễ.")
        is_lunar = bool(self.var_hol_lunar.get())
        try:
            d = int(self.var_hol_day.get().strip())
            m = int(self.var_hol_month.get().strip())
            before = int(self.var_hol_before.get().strip())
            n_days = int(self.var_hol_days.get().strip())
        except (ValueError, tk.TclError):
            return _fail("Ngày, tháng và số ngày nghỉ phải là số.")
        if not (1 <= m <= 12):
            return _fail("Tháng chỉ từ 1 đến 12.")
        if not (0 <= before <= 10):
            return _fail("Số ngày nghỉ trước mốc chỉ từ 0 đến 10.")
        if not (1 <= n_days <= 15):
            return _fail("Tổng số ngày nghỉ chỉ từ 1 đến 15.")
        if is_lunar:
            if not (1 <= d <= 30):
                return _fail("Ngày Âm lịch chỉ từ 1 đến 30.")
        else:
            try:
                datetime(2024, m, d)  # 2024 là năm nhuận → cho phép 29/2
            except ValueError:
                return _fail(f"Ngày {d:02d}/{m:02d} không tồn tại.")

        result = dict(base or {})
        result.update({"name": name, "month": m, "day": d})
        for key, value, default in (("lunar", is_lunar, False), ("offset", -before, 0),
                                    ("days", n_days, 1), ("day_off", bool(self.var_hol_day_off.get()), True)):
            if value != default:
                result[key] = value
            else:
                result.pop(key, None)
        return result

    def _update_holiday_preview(self):
        if not hasattr(self, "lbl_hol_preview"):
            return
        h = self._read_holiday_form(show_errors=False)
        if h is None:
            self.lbl_hol_preview.configure(text="Ngày / tháng chưa hợp lệ", fg=self.p["warn"])
            return
        span = next_occurrence(h, datetime.now().date())
        if not span:
            self.lbl_hol_preview.configure(text="Không tính được ngày diễn ra", fg=self.p["warn"])
            return
        anchor, start, end = span
        txt = f"Lần tới: {start.strftime('%d/%m/%Y')}" if start == end else \
            f"Lần tới: nghỉ {start.strftime('%d/%m')} – {end.strftime('%d/%m/%Y')} ({(end - start).days + 1} ngày)"
        if h.get("lunar"):
            txt += f"  ·  mốc {h['day']:02d}/{h['month']:02d} Âm lịch là {anchor.strftime('%d/%m/%Y')}"
        if not h.get("day_off", True):
            txt += "  ·  chỉ đếm ngược, không tính nghỉ"
        self.lbl_hol_preview.configure(text=txt, fg=self.p["text3"])

    def _fill_holiday_form(self, h):
        self.ent_new_holiday_name.delete(0, "end")
        self.ent_new_holiday_name.insert(0, strip_emoji(h.get("name", "")))
        self.var_hol_day.set(str(h.get("day", 1)))
        self.var_hol_month.set(str(h.get("month", 1)))
        offset = self._int(h.get("offset", 0), 0)
        self.var_hol_before.set(str(max(0, -offset)))
        self.var_hol_days.set(str(h.get("days", 1) or 1))
        self.var_hol_lunar.set(bool(h.get("lunar", False)))
        self.var_hol_day_off.set(bool(h.get("day_off", True)))

    def _clear_holiday_form(self):
        self._editing_holiday_idx = None
        self._fill_holiday_form({})
        self.btn_hol_save.set_enabled(False)
        self.hol_card_title.set("Thêm dịp lễ mới")
        sel = self.tree_milestones.selection()
        if sel:
            self.tree_milestones.selection_remove(*sel)

    def _selected_holiday_idx(self):
        selected = self.tree_milestones.selection()
        if not selected:
            return None
        tags = self.tree_milestones.item(selected[0], "tags")
        try:
            return int(tags[0])
        except (IndexError, TypeError, ValueError):
            return None

    def _on_holiday_selected(self, event=None):
        idx = self._selected_holiday_idx()
        holidays = self.app.config.get("holidays", [])
        if idx is None or not (0 <= idx < len(holidays)):
            return
        self._editing_holiday_idx = idx
        self._fill_holiday_form(holidays[idx])
        self.btn_hol_save.set_enabled(True)
        self.hol_card_title.set(f"Đang sửa: {strip_emoji(holidays[idx].get('name', ''))}")

    def _add_custom_holiday(self):
        h = self._read_holiday_form()
        if h is None:
            return
        holidays = list(self.app.config.get("holidays", HOLIDAYS_DATA))
        holidays.append(h)
        self.app.config["holidays"] = holidays
        self.app.save_config()
        self._populate_milestones_list()
        self._clear_holiday_form()

    def _save_edited_holiday(self):
        idx = self._editing_holiday_idx
        holidays = list(self.app.config.get("holidays", HOLIDAYS_DATA))
        if idx is None or not (0 <= idx < len(holidays)):
            return
        h = self._read_holiday_form(base=holidays[idx])
        if h is None:
            return
        holidays[idx] = h  # thay bằng dict mới, không sửa trực tiếp (tránh đụng HOLIDAYS_DATA gốc)
        self.app.config["holidays"] = holidays
        self.app.save_config()
        self._populate_milestones_list()
        self._clear_holiday_form()

    def _delete_selected_holiday(self):
        if not self.tree_milestones.selection():
            messagebox.showinfo("Chưa chọn", "Bấm chọn một dịp lễ trong bảng trước đã.", parent=self)
            return
        idx = self._selected_holiday_idx()
        holidays = list(self.app.config.get("holidays", HOLIDAYS_DATA))
        if idx is None or not (0 <= idx < len(holidays)):
            messagebox.showinfo("Ngày nhận lương", "Ngày nhận lương chỉnh ở trang Tiền lương.", parent=self)
            return
        name = strip_emoji(holidays[idx].get("name", "Dịp lễ"))
        if not messagebox.askyesno("Xoá dịp lễ", f"Xoá \"{name}\"?", parent=self):
            return
        del holidays[idx]  # xoá đúng 1 dòng theo vị trí (trùng tên không bị xoá oan)
        self.app.config["holidays"] = holidays
        self.app.save_config()
        self._populate_milestones_list()
        self._clear_holiday_form()

    def _reset_default_holidays(self):
        if not messagebox.askyesno("Khôi phục", "Khôi phục danh sách các dịp lễ mặc định của Việt Nam?", parent=self):
            return
        self.app.config["holidays"] = copy.deepcopy(HOLIDAYS_DATA)
        self.app.save_config()
        self._populate_milestones_list()
        self._clear_holiday_form()

    # =====================================================================
    # Đếm ngược
    # =====================================================================
    def _page_timer(self, page):
        c = self._card(page, "Hẹn nhanh")
        grid = tk.Frame(c, bg=self.p["surface"])
        grid.pack(fill="x")
        presets = [("1 phút", 60), ("3 phút", 180), ("5 phút", 300), ("10 phút", 600),
                   ("15 phút", 900), ("25 phút", 1500), ("30 phút", 1800), ("1 giờ", 3600)]
        for i, (name, sec) in enumerate(presets):
            RoundedButton(grid, name, command=lambda s=sec: self._set_timer_preset(s), variant="secondary",
                          bg=self.p["surface"], width=120, height=36).grid(row=i // 4, column=i % 4, padx=(0, 8), pady=4, sticky="w")

        c = self._card(page, "Tự nhập")
        row = self._row(c, 0)
        label(row, "Phút", color="text2", bg=self.p["surface"]).pack(side="left")
        self.spin_tm_m = spinbox(row, 0, 300, width=5, value="5")
        self.spin_tm_m.pack(side="left", padx=(8, 14))
        label(row, "Giây", color="text2", bg=self.p["surface"]).pack(side="left")
        self.spin_tm_s = spinbox(row, 0, 59, width=4, value="0")
        self.spin_tm_s.pack(side="left", padx=(8, 14))
        self._btn(row, "Áp dụng", self._apply_custom_timer).pack(side="left")

        c = self._card(page, "Điều khiển")
        row = self._row(c, 0)
        self.btn_timer_toggle = self._btn(row, "Bắt đầu", self._toggle_timer, "primary", width=130)
        self.btn_timer_toggle.pack(side="left")
        self._btn(row, "Đặt lại", self._reset_timer).pack(side="left", padx=(8, 0))
        self._update_timer_button_state()

    def _set_timer_preset(self, sec):
        self.app.set_timer_seconds(sec)
        if self.app.config.get("mode") != "timer":
            self.app.switch_mode("timer")
        self._update_timer_button_state()

    def _apply_custom_timer(self):
        try:
            total = int(self.spin_tm_m.get()) * 60 + int(self.spin_tm_s.get())
            if total <= 0:
                raise ValueError()
            self._set_timer_preset(total)
        except Exception:
            messagebox.showerror("Chưa đúng", "Thời gian không hợp lệ.", parent=self)

    def _toggle_timer(self):
        if self.app.config.get("mode") != "timer":
            self.app.switch_mode("timer")
        if self.app.timer_state == "running":
            self.app.pause_timer()
        else:
            self.app.start_timer()
        self._update_timer_button_state()

    def _reset_timer(self):
        self.app.reset_timer()
        self._update_timer_button_state()

    def _update_timer_button_state(self):
        if self.app.timer_state == "running":
            self.btn_timer_toggle.configure_button(text="Tạm dừng", variant="secondary")
        else:
            self.btn_timer_toggle.configure_button(text="Bắt đầu", variant="primary")

    # =====================================================================
    # Báo thức
    # =====================================================================
    def _page_alarm(self, page):
        c = self._card(page, "Thêm báo thức")
        row = self._row(c, 0)
        label(row, "Giờ", color="text2", bg=self.p["surface"]).pack(side="left")
        self.spin_alm_h = spinbox(row, 0, 23, width=4, value="07")
        self.spin_alm_h.pack(side="left", padx=(8, 14))
        label(row, "Phút", color="text2", bg=self.p["surface"]).pack(side="left")
        self.spin_alm_m = spinbox(row, 0, 59, width=4, value="00")
        self.spin_alm_m.pack(side="left", padx=(8, 14))
        self.ent_alm_lbl = entry(row, width=22)
        self.ent_alm_lbl.insert(0, "Báo thức mới")
        self.ent_alm_lbl.pack(side="left")
        self._btn(row, "Thêm", self._add_alarm, "primary").pack(side="right")

        self.alarm_items_frame = self._card(page, "Danh sách")
        self._render_alarm_list()

    def _render_alarm_list(self):
        p = self.p
        for w in self.alarm_items_frame.winfo_children():
            w.destroy()
        alarms = self.app.config.get("alarms", [])
        if not alarms:
            label(self.alarm_items_frame, "Chưa có báo thức nào. Chọn giờ, phút ở thẻ phía trên rồi bấm Thêm.",
                  color="text3", bg=p["surface"]).pack(anchor="w", pady=6)
            return
        for idx, alm in enumerate(alarms):
            if idx:
                tk.Frame(self.alarm_items_frame, bg=p["border"], height=1).pack(fill="x")
            row = tk.Frame(self.alarm_items_frame, bg=p["surface"])
            row.pack(fill="x", pady=8)
            is_on = alm.get("enabled", False)
            var = tk.BooleanVar(value=is_on)
            ToggleSwitch(row, "", var, command=lambda a=idx: self._toggle_alarm_state(a), bg=p["surface"]).pack(side="left")
            label(row, alm.get("time", "00:00"), size=16, weight="bold", kind="display",
                  color="text" if is_on else "text3", bg=p["surface"]).pack(side="left", padx=(12, 14))
            label(row, strip_emoji(alm.get("label", "Báo thức")), color="text2" if is_on else "text3", bg=p["surface"]).pack(side="left")
            RoundedButton(row, "Xoá", command=lambda a=idx: self._delete_alarm(a), variant="ghost",
                          bg=p["surface"], height=30, font_size=9).pack(side="right")
        self.scroll.bind_wheel()

    def _add_alarm(self):
        try:
            h, m = int(self.spin_alm_h.get()), int(self.spin_alm_m.get())
            if not (0 <= h <= 23 and 0 <= m <= 59):
                raise ValueError()
            self.app.config.setdefault("alarms", []).append({
                "id": int(time.time() * 1000),
                "time": f"{h:02d}:{m:02d}",
                "label": self.ent_alm_lbl.get().strip() or "Báo thức",
                "enabled": True,
                "repeat": True,
            })
            self.app.save_config()
            self._render_alarm_list()
        except Exception:
            messagebox.showerror("Chưa đúng", "Giờ hoặc phút không hợp lệ.", parent=self)

    def _toggle_alarm_state(self, idx):
        alarms = self.app.config.get("alarms", [])
        if 0 <= idx < len(alarms):
            alarms[idx]["enabled"] = not alarms[idx].get("enabled", False)
            self.app.save_config()
            self.after(180, self._render_alarm_list)  # đợi công tắc trượt xong rồi vẽ lại

    def _delete_alarm(self, idx):
        alarms = self.app.config.get("alarms", [])
        if 0 <= idx < len(alarms):
            alarms.pop(idx)
            self.app.save_config()
            self._render_alarm_list()

    # =====================================================================
    # Bấm giờ
    # =====================================================================
    def _page_stopwatch(self, page):
        c = self._card(page, "Điều khiển")
        row = self._row(c, 0)
        self.btn_sw_toggle = self._btn(row, "Bắt đầu", self._toggle_stopwatch, "primary", width=130)
        self.btn_sw_toggle.pack(side="left")
        self._btn(row, "Ghi vòng", self._sw_lap).pack(side="left", padx=(8, 0))
        self._btn(row, "Đặt lại", self._sw_reset, "ghost").pack(side="left", padx=(4, 0))

        c = self._card(page, "Các vòng")
        p = self.p
        self.sw_lap_text = tk.Text(c, height=10, bg=p["surface2"], fg=p["text"], font=theme.font(self, 10),
                                   relief="flat", bd=0, padx=12, pady=10, highlightthickness=0)
        self.sw_lap_text.pack(fill="x")
        self._render_sw_laps()
        self._update_sw_button_state()

    def _toggle_stopwatch(self):
        if self.app.config.get("mode") != "stopwatch":
            self.app.switch_mode("stopwatch")
        if self.app.stopwatch_running:
            self.app.pause_stopwatch()
        else:
            self.app.start_stopwatch()
        self._update_sw_button_state()

    def _sw_lap(self):
        self.app.lap_stopwatch()
        self._render_sw_laps()

    def _sw_reset(self):
        self.app.reset_stopwatch()
        self._render_sw_laps()
        self._update_sw_button_state()

    def _render_sw_laps(self):
        t = self.sw_lap_text
        t.configure(state="normal")
        t.delete("1.0", "end")
        laps = self.app.stopwatch_laps
        if not laps:
            t.insert("end", "Chưa có vòng nào. Bấm \"Ghi vòng\" trong lúc bấm giờ để lưu mốc.")
        else:
            for n in range(len(laps), 0, -1):
                lap = laps[n - 1]
                t.insert("end", f"Vòng {n:02d}      {lap['lap_str']}      tổng {lap['total_str']}\n")
        t.configure(state="disabled")

    def _update_sw_button_state(self):
        if self.app.stopwatch_running:
            self.btn_sw_toggle.configure_button(text="Tạm dừng", variant="secondary")
        else:
            self.btn_sw_toggle.configure_button(text="Bắt đầu", variant="primary")

    # =====================================================================
    # Pomodoro
    # =====================================================================
    def _page_pomodoro(self, page):
        c = self._card(page, "Thời lượng (phút)")
        form = FormGrid(c)
        self.pomo_spins = {}
        for stage, title in (("work", "Tập trung"), ("break", "Nghỉ ngắn"), ("long_break", "Nghỉ dài")):
            max_min = POMO_DURATION_LIMITS[stage][2]
            value = self.app.pomo_stage_seconds(stage) // 60
            self.pomo_spins[stage] = form.row(title, spinbox(form, 1, max_min, width=5, value=value))
        form.pack(fill="x")
        row = self._row(c, (14, 0))
        self._btn(row, "Bắt đầu phiên mới", self._start_pomodoro, "primary").pack(side="left")
        self._btn(row, "Chỉ lưu", lambda: self._apply_pomodoro_settings(notify=True)).pack(side="left", padx=(8, 0))

    def _apply_pomodoro_settings(self, notify=False):
        try:
            # Ô số chỉ giới hạn khi bấm mũi tên — gõ tay 0 / số âm / 999 thì kẹp lại (0 phút = hết phiên ngay lập tức)
            minutes = {}
            for stage, spin in self.pomo_spins.items():
                key, _default, max_min = POMO_DURATION_LIMITS[stage]
                minutes[key] = max(1, min(max_min, int(spin.get().strip())))
                spin.set_value(minutes[key])
            old_stage_sec = self.app.pomo_stage_seconds()
            self.app.config.update(minutes)
            self.app.apply_pomodoro_durations(old_stage_sec)
            self.app.save_config()
            if notify:
                messagebox.showinfo("Đã lưu", "Đã lưu thời lượng Pomodoro.", parent=self)
            return True
        except Exception:
            messagebox.showerror("Chưa đúng", "Số phút không hợp lệ.", parent=self)
            return False

    def _start_pomodoro(self):
        if self._apply_pomodoro_settings():
            self.app.switch_mode("pomodoro")
            self.app.start_pomodoro_work()

    # =====================================================================
    # Thời tiết
    # =====================================================================
    def _page_weather(self, page):
        w_cfg = self.app.config.get("weather", {})
        self.var_weather_enabled = tk.BooleanVar(value=w_cfg.get("enabled", True))
        c = self._card(page)
        ToggleSwitch(c, "Hiện thời tiết trên đồng hồ", self.var_weather_enabled).pack(anchor="w")
        form = FormGrid(c)
        cities = list(CITY_COORDINATES.keys())
        self.cmb_weather_city = Dropdown(form, cities, width=20)
        curr = w_cfg.get("city_name", "Hà Nội")
        self.cmb_weather_city.current(cities.index(curr) if curr in cities else 0)
        form.row("Tỉnh / thành phố", self.cmb_weather_city)
        self.spin_weather_interval = form.row("Tự làm mới sau (phút)", spinbox(form, 5, 120, width=5, value=w_cfg.get("auto_refresh_min", 30)))
        form.pack(fill="x", pady=(8, 0))
        self._btn(self._row(c, (14, 0)), "Lưu & cập nhật ngay", self._save_weather_settings, "primary").pack(side="left")

    def _save_weather_settings(self):
        sel_city = self.cmb_weather_city.get()
        w = self.app.config.setdefault("weather", {})
        w["city_name"] = sel_city
        w["auto_refresh_min"] = self._int(self.spin_weather_interval.get(), 30)
        w["enabled"] = self.var_weather_enabled.get()
        if sel_city in CITY_COORDINATES:
            w["lat"], w["lon"] = CITY_COORDINATES[sel_city]
        self.app.save_config()
        self.app.weather_mgr.fetch_weather(callback=lambda txt, d: self.app.update_extra_info_visibility(),
                                           dispatcher=lambda fn: self.app.root.after(0, fn))
        messagebox.showinfo("Đã lưu", "Đã lưu cài đặt thời tiết.", parent=self)

    # =====================================================================
    # Âm thanh tập trung
    # =====================================================================
    def _page_sound(self, page):
        snd_cfg = self.app.config.get("focus_sound", {})
        self.var_sound_type = tk.StringVar(value=snd_cfg.get("sound_type", "rain"))
        c = self._card(page, "Loại âm thanh")
        grid = tk.Frame(c, bg=self.p["surface"])
        grid.pack(fill="x")
        self.sound_buttons = {}
        for i, (key, data) in enumerate(self.app.focus_sound_mgr.SOUND_TYPES.items()):
            b = RoundedButton(grid, data["name"], command=lambda k=key: self._pick_sound(k), variant="secondary",
                              bg=self.p["surface"], width=160, height=40)
            b.grid(row=i // 3, column=i % 3, padx=(0, 8), pady=4, sticky="w")
            self.sound_buttons[key] = b
        self._sync_sound_buttons()

        c = self._card(page, "Âm lượng")
        row = self._row(c, 0)
        curr_vol = int(snd_cfg.get("volume", 50))
        self.lbl_vol_val = label(row, f"{curr_vol}%", size=11, weight="bold", bg=self.p["surface"], width=5, anchor="e")
        self.lbl_vol_val.pack(side="right")
        Slider(row, value=curr_vol, on_change=self._on_volume, width=420, bg=self.p["surface"]).pack(side="left", fill="x", expand=True)

        c = self._card(page)
        row = self._row(c, 0)
        self.lbl_sound_status = label(row, "", color="text2", bg=self.p["surface"])
        self.lbl_sound_status.pack(side="left")
        self.btn_toggle_play_sound = self._btn(row, "Bật âm thanh", self._toggle_focus_sound_play, "primary", width=140)
        self.btn_toggle_play_sound.pack(side="right")
        self._set_sound_status(self.app.focus_sound_mgr.is_playing, self.app.focus_sound_mgr.status_message)

    def _sync_sound_buttons(self):
        for key, b in self.sound_buttons.items():
            b.set_variant("primary" if key == self.var_sound_type.get() else "secondary")

    def _pick_sound(self, key):
        self.var_sound_type.set(key)
        self._sync_sound_buttons()
        self.app.config.setdefault("focus_sound", {})["sound_type"] = key
        self.app.save_config()
        if self.app.focus_sound_mgr.is_playing:
            self._start_playing_sound()

    def _on_volume(self, v):
        self.lbl_vol_val.configure(text=f"{v}%")
        self.app.focus_sound_mgr.set_volume(v)
        self.app.config.setdefault("focus_sound", {})["volume"] = v
        self.app.save_config()

    def _set_sound_status(self, playing, msg, error=False):
        p = self.p
        if error:
            self.lbl_sound_status.configure(text=f"Không phát được: {msg}", fg=p["danger"])
        elif playing:
            self.lbl_sound_status.configure(text=f"Đang phát  ·  {msg}" if msg else "Đang phát", fg=p["success"])
        else:
            self.lbl_sound_status.configure(text="Đang tắt", fg=p["text3"])
        self.btn_toggle_play_sound.configure_button(text="Dừng phát" if playing else "Bật âm thanh",
                                                    variant="secondary" if playing else "primary")

    def _start_playing_sound(self):
        self.lbl_sound_status.configure(text="Đang khởi tạo âm thanh...", fg=self.p["text2"])

        def _on_status(success, msg):
            def _ui():
                try:
                    if self.winfo_exists():
                        self._set_sound_status(bool(success), msg, error=not success)
                except Exception:
                    pass
                self.app.update_extra_info_visibility()
            self.after(0, _ui)

        self.app.focus_sound_mgr.play(self.var_sound_type.get(), callback=_on_status)

    def _toggle_focus_sound_play(self):
        if self.app.focus_sound_mgr.is_playing:
            self.app.focus_sound_mgr.stop()
            self._set_sound_status(False, "")
            self.app.update_extra_info_visibility()
        else:
            self._start_playing_sound()

    # =====================================================================
    # Giao diện & AI
    # =====================================================================
    def _page_display(self, page):
        cfg = self.app.config
        self.var_theme = tk.StringVar(value=theme.mode())
        c = self._card(page, "Giao diện")
        row = self._row(c, 0)
        label(row, "Chế độ màu", color="text2", bg=self.p["surface"]).pack(side="left")
        Segmented(row, [(theme.LIGHT, "Sáng"), (theme.DARK, "Tối")], self.var_theme,
                  command=lambda: self.after(10, lambda: theme.set_mode(self.var_theme.get())),
                  bg=self.p["surface"]).pack(side="left", padx=(16, 0))

        c = self._card(page, "Trên đồng hồ")
        toggles = [
            ("Thu nhỏ (chỉ hiện giờ)", cfg.get("mini_mode", False), self._toggle_mini_mode_setting, "mini_mode"),
            ("Màu số giờ theo giờ tan làm", cfg.get("dynamic_time_color", True), self._toggle_dynamic_color_setting,
             "dynamic_color"),
            ("Tự làm mờ khi rời chuột", cfg.get("auto_hide", False), self._toggle_autohide_setting, "auto_hide"),
            ("Câu động viên", cfg.get("show_quote", True), self._toggle_quote_setting, None),
            ("Phần trăm ngày làm", cfg.get("show_progress", True), self._toggle_progress_setting, None),
            ("CPU & RAM", cfg.get("show_sys_monitor", False), self._toggle_sys_monitor_setting, None),
            ("Mèo Pixel", cfg.get("show_mascot", True), self._toggle_mascot_cat_setting, None),
            ("Mở bảng mới thì ẩn đồng hồ / bảng cũ", cfg.get("hide_clock_with_dialogs", True),
             self._toggle_hide_with_dialogs_setting, "hide_with_dialogs"),
        ]
        self._toggle_vars = {}
        self._toggle_grid(c, toggles)

        c = self._card(page, "Nhắc nhở & hệ thống")
        store_build = is_msix_packaged()
        sys_toggles = [
            ("Nhắc uống nước mỗi 45 phút", cfg.get("water_reminder", {}).get("enabled", True), self._toggle_water_setting, None),
            ("Âm thanh chuông báo", cfg.get("sound_enabled", True), self._toggle_sound_setting, None),
        ]
        if not store_build:
            # Bản Microsoft Store: khởi động cùng Windows bật trong Cài đặt Windows, cập nhật do Store lo
            sys_toggles += [
                ("Khởi động cùng Windows", is_start_with_windows(), self._toggle_autostart_setting, None),
                ("Tự kiểm tra bản mới khi mở app", cfg.get("check_updates_on_startup", True),
                 self._toggle_check_update_setting, None),
            ]
        self._toggle_grid(c, sys_toggles)
        row = self._row(c, (12, 0))
        if store_build:
            label(row, f"Phiên bản {APP_VERSION}  ·  {STORE_TEXTS['update_note']}", color="text3",
                  bg=self.p["surface"]).pack(side="left")
            self._btn(row, STORE_TEXTS["autostart_menu"], self.app.open_startup_settings).pack(side="right")
        else:
            label(row, f"Phiên bản {APP_VERSION}", color="text3", bg=self.p["surface"]).pack(side="left")
            self._btn(row, "Kiểm tra bản mới", lambda: self.app.check_for_updates(interactive=True)).pack(side="right")

        task = cfg.get("focus_task", {})
        c = self._card(page, "Việc quan trọng hôm nay", "Giữ đúng 1 mục tiêu hiển thị cạnh đồng hồ để không bị xao nhãng.")
        self.var_task_enabled = tk.BooleanVar(value=task.get("enabled", False))
        self.ent_focus_task = entry(c, width=50)
        self.ent_focus_task.insert(0, strip_emoji(task.get("text", "")))
        self.ent_focus_task.pack(fill="x")
        row = self._row(c, (10, 0))
        ToggleSwitch(row, "Hiện trên đồng hồ", self.var_task_enabled).pack(side="left")
        self._btn(row, "Lưu", self._save_focus_task, "primary", width=90).pack(side="right")

        ai = cfg.get("ai_quotes", {})
        c = self._card(page, "Câu động viên bằng AI", "Có API key thì AI tự viết câu mới; không có thì dùng kho câu có sẵn.")
        form = FormGrid(c)
        self.cmb_ai_prov = Dropdown(form, ["gemini", "openai", "groq", "openrouter", "custom"], width=14)
        self.cmb_ai_prov.set(ai.get("provider", "gemini"))
        form.row("Nhà cung cấp", self.cmb_ai_prov)
        self.ent_ai_key = form.row("API key", entry(form, width=36, show="•"), info=INFO["ai_key"])
        self.ent_ai_key.insert(0, ai.get("api_key", ""))
        form.pack(fill="x")
        row = self._row(c, (12, 0))
        self._btn(row, "Lưu", self._save_ai_config, "primary", width=90).pack(side="left")
        self._btn(row, "Thử tạo câu", self._test_ai_generation).pack(side="left", padx=(8, 0))
        self.lbl_ai_status = label(c, "", size=9, color="text3", bg=self.p["surface"], wraplength=560, justify="left")
        self.lbl_ai_status.pack(anchor="w", pady=(8, 0))

    def _var(self, cmd_name):
        return self._toggle_vars[cmd_name]

    def _save_focus_task(self):
        txt = self.ent_focus_task.get().strip()
        t = self.app.config.setdefault("focus_task", {})
        t["text"] = txt
        t["enabled"] = self.var_task_enabled.get() and bool(txt)
        self.app.save_config()
        self.app.update_extra_info_visibility()

    def _save_ai_config(self, notify=True):
        ai = self.app.config.setdefault("ai_quotes", {})
        ai["provider"] = self.cmb_ai_prov.get().strip()
        ai["api_key"] = self.ent_ai_key.get().strip()
        self.app.save_config()
        if notify:
            self.lbl_ai_status.configure(text="Đã lưu cấu hình AI.", fg=self.p["success"])

    def _test_ai_generation(self):
        self._save_ai_config(notify=False)
        self.lbl_ai_status.configure(text="Đang gọi AI...", fg=self.p["text2"])

        def _on_result(quote, is_ai, error):
            try:
                if not self.winfo_exists():
                    return
            except Exception:
                return
            if is_ai and quote:
                self.lbl_ai_status.configure(text=f"Thành công: \"{quote[:80]}\"", fg=self.p["success"])
            else:
                msg = f"Lỗi API: {error}" if error else f"Đã đổi câu: \"{quote[:80]}\""
                self.lbl_ai_status.configure(text=msg[:160], fg=self.p["warn"])
            self.app.current_quote = quote

        self.app.ai_mgr.fetch_ai_quote("afternoon", callback=_on_result, dispatcher=lambda fn: self.app.root.after(0, fn))

    # ---- các công tắc (giữ nguyên logic cũ) ----
    def _toggle_mascot_cat_setting(self):
        self.app.config["show_mascot"] = self._var("_toggle_mascot_cat_setting").get()
        self.app.update_mascot_visibility()
        self.app.save_config()

    def _toggle_mini_mode_setting(self):
        self.app.config["mini_mode"] = self._var("_toggle_mini_mode_setting").get()
        self.app.apply_mini_mode()
        self.app.save_config()

    def _toggle_dynamic_color_setting(self):
        self.app.config["dynamic_time_color"] = self._var("_toggle_dynamic_color_setting").get()
        self.app.save_config()

    def _toggle_autostart_setting(self):
        var = self._var("_toggle_autostart_setting")
        val = var.get()
        success = set_start_with_windows(val)
        actual = is_start_with_windows()  # đồng bộ theo trạng thái thật (path chết / ghi registry lỗi)
        var.set(actual)
        if not (success and actual == val):
            messagebox.showerror("Khởi động cùng Windows",
                                 "Không cập nhật được. Đường dẫn ứng dụng có thể đã đổi hoặc không ghi được Registry.",
                                 parent=self)

    def _toggle_sys_monitor_setting(self):
        self.app.config["show_sys_monitor"] = self._var("_toggle_sys_monitor_setting").get()
        self.app.update_extra_info_visibility()
        self.app.save_config()

    def _toggle_hide_with_dialogs_setting(self):
        """
        Bật: mở bảng mới thì đồng hồ & bảng cũ tạm ẩn; đóng bảng (nút X) thì bảng trước hiện lại,
        đóng hết bảng thì đồng hồ hiện lại.
        """
        self.app.config["hide_clock_with_dialogs"] = self._var("_toggle_hide_with_dialogs_setting").get()
        self.app.save_config()
        if hasattr(self.app, "_refresh_dialog_hide"):
            self.app._refresh_dialog_hide()

    def _toggle_autohide_setting(self):
        val = self._var("_toggle_autohide_setting").get()
        self.app.config["auto_hide"] = val
        # Tự làm mờ và Xuyên chuột loại trừ nhau (tránh xung đột compositing)
        if val and self.app.config.get("click_through", False):
            self.app.config["click_through"] = False
            self.app.apply_click_through(False)
        self.app.save_config()
        self.app.root.after(120, lambda v=val: self.app._apply_autohide_after_toggle(v))

    def _toggle_quote_setting(self):
        self.app.config["show_quote"] = self._var("_toggle_quote_setting").get()
        self.app.update_quote_visibility()
        self.app.save_config()

    def _toggle_water_setting(self):
        self.app.config.setdefault("water_reminder", {})["enabled"] = self._var("_toggle_water_setting").get()
        self.app.save_config()

    def _toggle_progress_setting(self):
        self.app.config["show_progress"] = self._var("_toggle_progress_setting").get()
        self.app.save_config()

    def _toggle_sound_setting(self):
        val = self._var("_toggle_sound_setting").get()
        self.app.config["sound_enabled"] = val
        sound_mgr.sound_enabled = val
        self.app.save_config()

    def _toggle_check_update_setting(self):
        self.app.config["check_updates_on_startup"] = self._var("_toggle_check_update_setting").get()
        self.app.save_config()

    # =====================================================================
    # Hướng dẫn
    # =====================================================================
    def _page_help(self, page):
        p = self.p
        c = self._card(page, HELP_TEXTS["mouse_title"])
        self._help_table(c, HELP_TEXTS["mouse_rows"])

        c = self._card(page, HELP_TEXTS["keys_title"], HELP_TEXTS["keys_hint"])
        self._help_table(c, HELP_TEXTS["keys_rows"], keycaps=True)

        c = self._card(page, HELP_TEXTS["faq_title"])
        for i, (question, answer) in enumerate(HELP_TEXTS["faq"]):
            label(c, question, weight="bold", bg=p["surface"], wraplength=560, justify="left").pack(
                anchor="w", pady=(14 if i else 0, 2))
            label(c, answer, color="text2", bg=p["surface"], wraplength=560, justify="left").pack(anchor="w")

        c = self._card(page, HELP_TEXTS["tips_title"], HELP_TEXTS["tips_hint"])
        self.var_tips_enabled = tk.BooleanVar(value=self.app.tips.enabled)
        ToggleSwitch(c, HELP_TEXTS["tips_toggle"], self.var_tips_enabled, command=self._toggle_tips_setting).pack(anchor="w")
        row = self._row(c, (10, 0))
        self.lbl_tips_progress = label(row, "", color="text3", bg=p["surface"])
        self.lbl_tips_progress.pack(side="left")
        self._btn(row, HELP_TEXTS["tips_reset"], self._reset_tips, height=32, font_size=9).pack(side="right")
        self._refresh_tips_progress()

    def _help_table(self, parent, rows, keycaps=False):
        """Bảng 2 cột "thao tác — tác dụng"; keycaps=True: cột trái vẽ như phím bấm."""
        p = self.p
        grid = tk.Frame(parent, bg=p["surface"])
        grid.pack(fill="x")
        key_w = 96 if keycaps else 190
        grid.grid_columnconfigure(0, minsize=key_w)
        # Thẻ rộng ~560 px: cột mô tả = phần còn lại sau cột trái (vượt quá là chữ bị cắt ở mép phải)
        wrap = 540 - key_w
        for i, (left, right) in enumerate(rows):
            if keycaps:
                cell = label(grid, left, size=9, weight="bold", bg=p["surface2"], padx=8, pady=2)
            else:
                cell = label(grid, left, bg=p["surface"])
            cell.grid(row=i, column=0, sticky="w", pady=4)
            label(grid, right, color="text2", bg=p["surface"], wraplength=wrap, justify="left").grid(
                row=i, column=1, sticky="w", padx=(12, 0), pady=4)

    def _refresh_tips_progress(self, text=None):
        tips = self.app.tips
        self.lbl_tips_progress.configure(
            text=text or HELP_TEXTS["tips_progress"].format(seen=tips.seen_count(), total=tips.total_count()))

    def _toggle_tips_setting(self):
        self.app.tips.set_enabled(self.var_tips_enabled.get())
        self.app.save_config()

    def _reset_tips(self):
        self.app.tips.reset()
        self.app.save_config()
        self._refresh_tips_progress(HELP_TEXTS["tips_reset_done"])
