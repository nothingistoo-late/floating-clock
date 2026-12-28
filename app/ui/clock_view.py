"""
Giao diện viên đồng hồ: dựng các dòng, xếp dòng nào hiện / ẩn, tô màu theo Sáng / Tối và cập nhật chữ.

Thứ tự các dòng chỉ khai báo 1 chỗ (ROWS). Muốn ẩn / hiện dòng nào thì sửa config rồi gọi refresh(),
không tự pack / pack_forget ở nơi khác.
"""
import tkinter as tk

from app.core.salary_calculator import calculate_salary_info, reset_ot_session_if_needed
from app.core.system_monitor import get_cpu_usage_percent, get_ram_usage_percent
from app.core.work_calendar import fmt_minutes
from app.core.work_schedule import VN_DAYS, departure_info
from app.ui import theme
from app.ui.clock_face import ClockFace, static_color
from app.ui.dpi import px
from app.ui.goal_bar import GoalBar
from app.ui.widgets import RoundedButton, TabularText

PAD_FULL = {"padx": 18, "pady": 6}
PAD_MINI = {"padx": 10, "pady": 2}
ALERT_BORDER = 2
MAX_TASK_CHARS, MAX_SOUND_CHARS = 33, 28


def ellipsis(text, limit):
    return text if len(text) <= limit else text[:limit - 3] + "..."


class ClockView:
    # (tên dòng, khoảng cách trên / dưới) theo đúng thứ tự từ trên xuống
    ROWS = (
        ("sub", (0, 1)), ("main", 0), ("pomo_buttons", 2), ("date", (1, 0)), ("quote", (2, 0)),
        ("salary_day", (2, 0)), ("salary_month", (1, 0)), ("goal", (2, 0)), ("overtime", (1, 0)),
        ("task", (2, 0)), ("system", (1, 0)), ("weather", (1, 0)), ("sound", (1, 0)),
    )
    # (tên dòng, cỡ chữ, độ đậm, vai trò màu)
    TEXT_STYLES = (
        ("sub", 9, "bold", "text3"), ("date", 9, "normal", "text3"), ("quote", 9, "normal", "text2"),
        ("salary_day", 10, "bold", "success"), ("salary_month", 10, "normal", "text"),
        ("overtime", 9, "bold", "warn"), ("task", 10, "bold", "accent"), ("system", 9, "normal", "text3"),
        ("weather", 9, "normal", "text2"), ("sound", 9, "normal", "text2"),
    )
    CLICKABLE = ("quote", "salary_day", "salary_month", "overtime")

    def __init__(self, app):
        self.app = app
        self.config = app.config
        self.root = app.root
        self.face = ClockFace(app.config, app.timer, app.stopwatch, app.pomodoro, app.alarms)
        self.salary = {}             # kết quả tính lương của giây gần nhất
        self._visible_rows = None    # các dòng đang hiện
        self._fit_key = None         # nội dung lần co giãn cửa sổ gần nhất
        self._pomo_running_shown = None
        self._build()
        self.apply_theme()

    # ---------------- Dựng ----------------
    def _build(self):
        self.frame = tk.Frame(self.root, highlightthickness=0)
        self.frame.pack(fill="both", expand=True)

        main = tk.Frame(self.frame)
        self.mascot_label = tk.Label(main, cursor="hand2")
        # Chữ số rộng đều → không rung mỗi giây dù font Be Vietnam Pro có số tỉ lệ
        self.time_label = TabularText(main, text="00:00:00", font=self._time_font())
        self.time_label.pack(side="left")

        # Thanh điều khiển Pomodoro (chỉ hiện ở chế độ Pomodoro)
        buttons = tk.Frame(self.frame)
        self.pomo_toggle = self._pomo_button(buttons, "Bắt đầu", self.app.toggle_pomodoro, "primary")
        self._pomo_button(buttons, "Đặt lại", self.app.reset_pomodoro)
        self._pomo_button(buttons, "Bỏ qua", self.app.skip_pomodoro)

        self.goal_bar = GoalBar(self.frame)
        self.rows = {"main": main, "pomo_buttons": buttons, "goal": self.goal_bar}
        for name, *_style in self.TEXT_STYLES:
            self.rows[name] = tk.Label(self.frame, cursor="hand2" if name in self.CLICKABLE else "")

    @staticmethod
    def _pomo_button(parent, text, command, variant="secondary"):
        button = RoundedButton(parent, text, command=command, variant=variant, height=26, font_size=9, radius=8)
        button.pack(side="left", padx=2)
        return button

    def widgets(self):
        """Mọi widget nhìn thấy trên đồng hồ (để gắn thao tác chuột)."""
        return [self.frame, self.mascot_label, self.time_label, *self.rows.values()]

    # ---------------- Màu & font ----------------
    def _time_font(self):
        return theme.font(self.root, int(self.config.get("font_size", 20)) + 4, "bold", "display")

    def apply_theme(self):
        """Tô màu + font toàn bộ đồng hồ theo giao diện Sáng / Tối hiện tại."""
        p = theme.palette()
        bg = p["surface"]
        for widget in (self.root, *self.widgets()):
            widget.configure(bg=bg)
        self.time_label.configure(fg=static_color(self.config), font=self._time_font())
        for name, size, weight, role in self.TEXT_STYLES:
            self.rows[name].configure(fg=p[role], font=theme.font(self.root, size, weight))
        for button in self.rows["pomo_buttons"].winfo_children():
            button.restyle(bg=bg)
        self.goal_bar.redraw()
        theme.round_corners(self.root, border=p["border_strong" if theme.is_dark() else "border"])

    # ---------------- Dòng nào hiện ----------------
    @property
    def mini(self):
        return bool(self.config.get("mini_mode", False))

    def _wanted_rows(self):
        if self.mini:
            return ["main"]
        cfg, mode = self.config, self.app.current_mode
        salary = cfg.get("salary", {})
        salary_on = salary.get("enabled", False)
        task = cfg.get("focus_task", {})
        wanted = {
            "main": True,
            "sub": cfg.get("show_sublabel", True),
            "pomo_buttons": mode == "pomodoro",
            "date": cfg.get("show_date", True) and mode == "clock",
            "quote": cfg.get("show_quote", True),
            "salary_day": salary_on and salary.get("show_daily", True),
            "salary_month": salary_on and salary.get("show_monthly", True),
            "goal": salary_on and self.app.background.goal_on_clock() is not None,
            # Sau giờ tan làm thì mời bấm tăng ca; đang tăng ca thì hiện số phút
            "overtime": salary_on and (self.salary.get("show_ot_button") or self.salary.get("ot_active")),
            "task": task.get("enabled", False) and task.get("text"),
            "system": cfg.get("show_sys_monitor", False),
            "weather": cfg.get("weather", {}).get("enabled", True) and self.app.weather_mgr.current_weather_str,
            "sound": self.app.focus_sound_mgr.is_playing,
        }
        return [name for name, _ in self.ROWS if wanted[name]]

    def _layout(self):
        """Xếp lại các dòng nếu danh sách dòng cần hiện vừa đổi."""
        wanted = self._wanted_rows()
        if wanted == self._visible_rows:
            return
        self._visible_rows = wanted
        self.frame.configure(**(PAD_MINI if self.mini else PAD_FULL))
        # Gỡ hết rồi xếp lại từ trên xuống: pack 1 dòng đang hiện sẵn thì Tk giữ nguyên chỗ cũ, sai thứ tự
        for row in self.rows.values():
            row.pack_forget()
        for name, pady in self.ROWS:
            if name in wanted:
                self.rows[name].pack(anchor="center", pady=pady)

    def _layout_mascot(self):
        if self.config.get("show_mascot", True) and not self.mini:
            self.mascot_label.pack(side="left", padx=(0, 6), before=self.time_label)
        else:
            self.mascot_label.pack_forget()

    def row_visible(self, name):
        return name in (self._visible_rows or ())

    # ---------------- Cập nhật ----------------
    def refresh(self, now):
        """Vừa đổi cài đặt / chế độ: cập nhật toàn bộ rồi co giãn cửa sổ ngay."""
        self._layout_mascot()
        self.update_details(now)
        self.render(now)
        self.app.window.fit()

    def render(self, now):
        """Mỗi nhịp của vòng lặp: số giờ + dòng phụ."""
        face = self.face.render(self.app.current_mode, now)
        self.time_label.configure(text=face.time, fg=face.color)
        self._set_text("sub", face.sub)
        if self.app.pomodoro.running != self._pomo_running_shown:
            self._pomo_running_shown = running = self.app.pomodoro.running
            self.pomo_toggle.configure_button("Tạm dừng" if running else "Bắt đầu",
                                              "secondary" if running else "primary")
        self._fit_if_needed()

    def update_details(self, now):
        """Mỗi giây: các dòng thông tin thêm (lương, heo đất, việc chính, CPU, thời tiết, âm thanh)."""
        if not self.mini:
            cfg = self.config
            self._update_salary(now)
            self._set_text("date", f"{VN_DAYS[now.weekday()].capitalize()}, {now:%d/%m/%Y}")
            self._set_text("quote", self.app.current_quote)
            self._set_text("task", "Việc chính: " + ellipsis(cfg.get("focus_task", {}).get("text", ""), MAX_TASK_CHARS))
            if cfg.get("show_sys_monitor", False):
                self._set_text("system", f"CPU {get_cpu_usage_percent()}%  ·  RAM {get_ram_usage_percent()}%")
            self._set_text("weather", self.app.weather_mgr.current_weather_str or "")
            self._set_text("sound", f"Đang phát: {ellipsis(self.app.focus_sound_mgr.playing_title(), MAX_SOUND_CHARS)}")
            goal = self.app.background.goal_on_clock()
            if goal is not None:
                self.goal_bar.show(*goal)
        self._layout()

    def _update_salary(self, now):
        if not self.config.get("salary", {}).get("enabled", False):
            self.salary = {}
            return
        if reset_ot_session_if_needed(self.config, now):
            self.app.save_config()
        self.salary = info = calculate_salary_info(now, self.config, lambda n: departure_info(self.config, n))
        self._set_text("salary_day", info["daily_str"])
        self._set_text("salary_month", info["month_str"])
        if info.get("ot_active"):
            text = f"Đang tăng ca {fmt_minutes(info.get('ot_minutes', 0))} ×{info.get('ot_multiplier_used', 1):g}"
        else:
            text = "Bắt đầu tăng ca  ›"
        self._set_text("overtime", text)

    def _set_text(self, name, text):
        """Chỉ gọi Tk khi chữ thực sự đổi."""
        if self.rows[name].cget("text") != text:
            self.rows[name].configure(text=text)

    def _fit_if_needed(self):
        """
        Co giãn cửa sổ khi nội dung đổi. Các dòng số nhảy liên tục (giờ, lương, CPU) chỉ xét ĐỘ DÀI chuỗi:
        chữ số rộng hẹp khác nhau vài pixel mà cũng co giãn thì đồng hồ sẽ rung mỗi giây.
        """
        texts = {name: self.rows[name].cget("text") for name in self._visible_rows or () if name in
                 ("sub", "quote", "overtime", "task", "weather", "sound", "salary_day", "salary_month", "system")}
        for name in ("salary_day", "salary_month", "system"):
            texts[name] = len(texts.get(name, ""))
        key = (len(self.time_label.cget("text")), tuple(self._visible_rows or ()), tuple(texts.items()),
               self.goal_bar.width if self.row_visible("goal") else 0)
        if key != self._fit_key:
            self._fit_key = key
            self.app.window.fit()

    def set_font_size(self):
        self.time_label.configure(font=self._time_font())
        self.app.window.fit()

    def set_border(self, color=None):
        """Viền báo hiệu (chuông reo, sắp chuyển sang video). None = bỏ: viền thường do Windows vẽ."""
        if color:
            self.frame.configure(highlightbackground=color, highlightthickness=px(ALERT_BORDER))
        elif int(self.frame.cget("highlightthickness")):
            self.frame.configure(highlightthickness=0)
