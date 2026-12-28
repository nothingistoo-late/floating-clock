"""
Menu chuột phải của đồng hồ.

Menu chính chỉ giữ khoảng 10 mục, phần chi tiết nằm trong menu con: Chế độ · Tiền lương · Tiện ích · Hiển thị ·
Floating Clock Pro · Hệ thống · Trợ giúp. Nhóm tính năng nào tắt ở Bảng điều khiển → Hệ thống & dữ liệu thì ẩn khỏi menu.
Màu & font theo giao diện Sáng / Tối, không dùng emoji; mục bật / tắt dùng ô tick của menu.
"""
from datetime import date, datetime
import tkinter as tk

from app.core import features, shortcuts
from app.core.app_usage import fmt_duration, fmt_money, money_for, slack_seconds
from app.core.autostart import is_start_with_windows
from app.core.logger import log_exception_throttled
from app.core.packaging import is_msix_packaged
from app.core.salary_calculator import get_payday_countdown_info
from app.core.work_profile import BADGES, unlocked_badges
from app.messages import CAPTURE_TEXTS, GOALS_TEXTS, HELP_TEXTS, PRO_TEXTS, PROFILE_TEXTS, STORE_TEXTS, USAGE_TEXTS
from app.ui import theme
from app.ui.youtube_overlay import HOVER_DELAY_PRESETS, LOOP_LABELS, OPACITY_PRESETS, SIZE_PRESETS

# Màu số giờ cố định (rỗng = theo màu chữ của giao diện)
CLOCK_COLORS = [
    ("Xanh dương", "#3B6FE0"),
    ("Xanh lá", "#1E9E6A"),
    ("Xanh ngọc", "#0E9AA7"),
    ("Cam", "#D9692B"),
    ("Hồng", "#D6457A"),
    ("Tím", "#7A5AF8"),
]
MODE_LABELS = {
    "clock": "Đồng hồ", "target_time": "Đếm ngược tan làm", "timer": "Đếm ngược",
    "stopwatch": "Bấm giờ", "pomodoro": "Pomodoro",
}
QUICK_TIMERS = [
    ("1 phút", 60), ("3 phút", 180), ("5 phút", 300), ("10 phút", 600),
    ("15 phút", 900), ("25 phút", 1500), ("30 phút", 1800), ("1 giờ", 3600),
]
MASCOT_ACTIONS = [
    ("Tự động theo giờ & Pomodoro", "auto"), ("Luôn thư giãn", "idle"), ("Luôn gõ phím", "work"),
    ("Luôn nhảy mừng", "leaving"), ("Luôn ngủ", "sleep"),
]
CLOCK_OPACITIES = [1.0, 0.9, 0.75, 0.6, 0.4]
CLOCK_FONT_SIZES = [14, 16, 18, 20, 24, 28, 32, 38]
CLOCK_POSITIONS = [
    ("Giữa phía trên", "top_center"), ("Góc trên bên phải", "top_right"),
    ("Góc trên bên trái", "top_left"), ("Giữa phía dưới", "bottom_center"),
]


def _nearest(options, value):
    return min(options, key=lambda option: abs(option - value))


class ContextMenuBuilder:
    @staticmethod
    def build(app, parent=None):
        return ContextMenuBuilder(app, parent or app.root)._build()

    def __init__(self, app, target):
        self.app = app
        self.config = app.config
        self.target = target
        self.keys = shortcuts.resolve(app.config)
        self._vars = []      # giữ tham chiếu BooleanVar / StringVar để ô tick hiện đúng
        p = theme.palette()
        self._style = dict(
            tearoff=0, bg=p["surface"], fg=p["text"],
            activebackground=theme.tint("accent", 0.16), activeforeground=p["text"],
            disabledforeground=p["text3"], selectcolor=p["accent"],
            font=theme.font(target, 10), relief="flat", bd=0, activeborderwidth=0,
        )

    # ---------------- Mảnh ghép dùng chung ----------------
    def _submenu(self, parent, label, **options):
        menu = tk.Menu(parent, **self._style)
        parent.add_cascade(label=label, menu=menu, **options)
        return menu

    def _item(self, menu, label, command, action=None, **options):
        """action: mã thao tác trong app/core/shortcuts.py → ghi phím đang dùng bên phải."""
        menu.add_command(label=label, command=command, accelerator=self.keys.get(action, ""), **options)

    def _check(self, menu, label, value, command, action=None):
        var = tk.BooleanVar(self.target, value=bool(value))
        self._vars.append(var)
        menu.add_checkbutton(label=label, variable=var, command=command, accelerator=self.keys.get(action, ""))

    def _radio(self, menu, current, choices, command):
        """choices: [(tên, giá trị)]; chọn mục nào thì gọi command(giá trị)."""
        var = tk.StringVar(self.target, value=str(current))
        self._vars.append(var)
        for label, value in choices:
            menu.add_radiobutton(label=label, variable=var, value=str(value), command=lambda v=value: command(v))

    # ---------------- Menu chính ----------------
    def _build(self):
        app = self.app
        menu = tk.Menu(self.target, **self._style)
        menu._vars = self._vars
        bold = theme.font(self.target, 10, "bold")

        self._item(menu, "Bảng điều khiển...", app.open_control_center, font=bold)
        departure, day = app.get_today_departure_info(datetime.now())
        self._item(menu, f"Đếm ngược tan làm  ·  {day} {departure[:5]}", app.activate_today_departure)
        menu.add_separator()

        self._mode_menu(menu)
        if features.is_on(self.config, "salary"):
            self._salary_menu(menu)
        self._tools_menu(menu)
        self._view_menu(menu)
        self._pro_menu(menu, bold)
        menu.add_separator()

        self._system_menu(menu)
        self._help_menu(menu)
        self._item(menu, "Thoát", app.quit_app)
        return menu

    def _mode_menu(self, menu):
        app = self.app
        # Mục có menu con không đặt accelerator (chữ phím tắt đè lên mũi tên) → ghi phím trong tên
        key = self.keys["next_mode"]
        sub = self._submenu(menu, "Chế độ" + (f"  ({key})" if key else ""))
        modes = features.visible_modes(self.config)
        self._radio(sub, app.current_mode, [(MODE_LABELS[m], m) for m in modes], app.switch_mode)
        if features.is_on(self.config, "focus"):
            sub.add_separator()
            quick = self._submenu(sub, "Đếm ngược nhanh")
            for label, seconds in QUICK_TIMERS:
                self._item(quick, label, lambda s=seconds: app.start_quick_timer(s))

    def _salary_menu(self, menu):
        app = self.app
        sub = self._submenu(menu, "Tiền lương")
        days, payday = get_payday_countdown_info(datetime.now(), self.config.get("payday_day", 5))
        self._item(sub, "Hôm nay nhận lương" if days == 0 else f"Còn {days} ngày nhận lương  ·  {payday[:5]}",
                   lambda: app.open_control_center("salary"))
        if self.config.get("salary", {}).get("enabled", False):
            self._item(sub, "Thống kê lương...", app.open_salary_stats_dialog)
            self._item(sub, "Lịch đi làm & ngày nghỉ...", app.open_work_calendar_dialog)
            self._item(sub, "Xuất phiếu lương kỳ này...", app.export_payslip)
            sub.add_separator()
            self._check(sub, "Che số tiền lương", self.config["salary"].get("hidden", False),
                        app.toggle_salary_hide, "hide_salary")
        else:
            self._item(sub, "Cài đặt lương...", lambda: app.open_control_center("salary"))

    def _tools_menu(self, menu):
        app = self.app
        sub = self._submenu(menu, "Tiện ích")
        if features.is_on(self.config, "focus"):
            self._item(sub, "Việc quan trọng hôm nay...", app.open_quick_task_dialog, "focus_task")
            self._sound_menu(sub)
        if features.is_on(self.config, "weather"):
            self._item(sub, self._weather_label(), app.open_weather_dialog, "weather")
        if features.is_on(self.config, "youtube"):
            if app.youtube.is_active():
                self._youtube_menu(sub)
            else:
                self._item(sub, "Xem YouTube khi rê chuột...", app.open_youtube_link_dialog, "paste_youtube")
        self._item(sub, "Đổi câu động viên", app.request_next_quote)

    def _sound_menu(self, parent):
        app = self.app
        playing = app.focus_sound_mgr.is_playing
        sub = self._submenu(parent, "Âm thanh tập trung" + ("  ·  đang phát" if playing else ""))
        current = self.config.get("focus_sound", {}).get("sound_type", "rain") if playing else ""
        self._radio(sub, current, [(s["name"], key) for key, s in app.focus_sound_mgr.SOUND_TYPES.items()],
                    app.select_and_play_sound)
        sub.add_separator()
        self._item(sub, "Tắt âm thanh" if playing else "Bật âm thanh", app.toggle_focus_sound, "focus_sound")

    def _weather_label(self):
        data = self.app.weather_mgr.current_data or {}
        try:
            temp = f"{float(data['temp']):.0f}°C"
        except (KeyError, TypeError, ValueError):
            return "Thời tiết..."
        return f"Thời tiết  ·  {self.config.get('weather', {}).get('city_name', '')} {temp}, {data.get('desc', '')}"

    def _view_menu(self, menu):
        app, cfg = self.app, self.config
        sub = self._submenu(menu, "Hiển thị")
        self._check(sub, "Thu nhỏ", cfg.get("mini_mode", False), app.toggle_mini_mode, "mini_mode")
        self._check(sub, "Giao diện tối", theme.is_dark(), theme.toggle)
        self._check(sub, "Màu động theo giờ tan làm", cfg.get("dynamic_time_color", True),
                    app.toggle_dynamic_color, "dynamic_color")
        self._check(sub, "Tự làm mờ khi rời chuột", cfg.get("auto_hide", False), app.toggle_autohide, "auto_hide")
        self._check(sub, "Mèo Pixel", cfg.get("show_mascot", True), app.toggle_mascot, "mascot")
        if cfg.get("show_mascot", True):
            self._radio(self._submenu(sub, "Hành động của mèo"), cfg.get("mascot_action", "auto"),
                        MASCOT_ACTIONS, app.set_mascot_action)
        sub.add_separator()

        colors = self._submenu(sub, "Màu số giờ")
        self._radio(colors, cfg.get("clock_text_color") or "", [("Theo giao diện", "")] + CLOCK_COLORS,
                    app.set_text_color)
        colors.add_separator()
        self._item(colors, "Màu khác...", app.pick_custom_color)
        self._radio(self._submenu(sub, "Độ trong"), _nearest(CLOCK_OPACITIES, cfg.get("opacity", 0.9)),
                    [(f"{int(v * 100)}%", v) for v in CLOCK_OPACITIES], app.window.set_opacity)
        self._radio(self._submenu(sub, "Cỡ chữ"), int(cfg.get("font_size", 20)),
                    [(f"Cỡ {size}", size) for size in CLOCK_FONT_SIZES], app.set_font_size)
        positions = self._submenu(sub, "Đưa về vị trí")
        for label, corner in CLOCK_POSITIONS:
            self._item(positions, label, lambda c=corner: app.window.move_to(c))

    def _pro_menu(self, menu, bold):
        """Nhóm "Floating Clock Pro": tiêu đề đậm màu nhấn cho dễ thấy, bên trong là các tính năng."""
        app = self.app
        accent, is_pro = theme.palette()["accent"], app.license.is_pro
        sub = self._submenu(menu, "Floating Clock Pro", font=bold, foreground=accent, activeforeground=accent)
        if features.is_on(self.config, "salary"):
            self._item(sub, self._goals_label(), app.open_goals_dialog)
        self._item(sub, self._usage_label(), app.open_usage_dialog)
        badges = len(unlocked_badges(self.config))
        self._item(sub, PROFILE_TEXTS["menu_badges"].format(n=badges, total=len(BADGES)) if badges
                   else PROFILE_TEXTS["menu"], app.open_profile_dialog)
        self._check(sub, CAPTURE_TEXTS["menu"] + ("" if is_pro else "  ·  Pro"),
                    app.window.capture_privacy_active(), app.window.toggle_hide_from_capture)
        sub.add_separator()
        self._item(sub, PRO_TEXTS["menu_active"] if is_pro else PRO_TEXTS["menu_section"], app.open_pro_dialog,
                   font=bold, foreground=accent, activeforeground=accent)

    def _system_menu(self, menu):
        app, cfg = self.app, self.config
        sub = self._submenu(menu, "Hệ thống")
        self._check(sub, "Xuyên chuột", cfg.get("click_through", False), app.window.toggle_click_through,
                    "click_through")
        self._check(sub, "Khoá vị trí", cfg.get("locked", False), app.toggle_lock)
        if is_msix_packaged():
            # Bản Microsoft Store: bật / tắt trong Cài đặt Windows
            self._item(sub, STORE_TEXTS["autostart_menu"], app.open_startup_settings)
        else:
            self._check(sub, "Khởi động cùng Windows", is_start_with_windows(), app.toggle_windows_autostart)
        sub.add_separator()
        self._item(sub, "Phím tắt...", lambda: app.open_control_center("shortcuts"))
        self._item(sub, "Hệ thống & dữ liệu...", lambda: app.open_control_center("system"))

    def _help_menu(self, menu):
        app = self.app
        sub = self._submenu(menu, "Trợ giúp")
        self._item(sub, HELP_TEXTS["menu"], app.open_help)
        if not is_msix_packaged():      # bản Microsoft Store do Store tự cập nhật
            self._item(sub, "Kiểm tra bản cập nhật...", lambda: app.updates.check(interactive=True))
        self._item(sub, "Ủng hộ tác giả...", app.open_donate_dialog)

    # ---------------- Nhãn có số liệu ----------------
    def _goals_label(self):
        """Nhãn mục Heo đất: đang có mục tiêu thì hiện luôn % của mục tiêu đầu."""
        try:
            goals = self.app.background.active_goals()
            if goals and self.config.get("salary", {}).get("enabled", False):
                percent = int(self.app.background.progress_of(goals[0])["fraction"] * 100)
                return GOALS_TEXTS["menu_progress"].format(name=goals[0]["name"], pct=percent)
        except Exception:
            log_exception_throttled(source="MenuGoals")
        return GOALS_TEXTS["menu"]

    def _usage_label(self):
        """
        Nhãn mục "Lương của tôi đi đâu?": đang theo dõi thì nhá trước số tiền / thời gian "lướt" hôm nay.
        Đang bật "Che số tiền lương" thì chỉ hiện thời gian (menu có thể lọt vào lúc share màn hình).
        """
        usage = self.app.usage
        if not usage.enabled:
            return USAGE_TEXTS["menu"]
        try:
            today = date.today()
            slack = slack_seconds(usage.store.summarize(today, today))
        except Exception:
            log_exception_throttled(source="MenuUsage")
            return USAGE_TEXTS["menu"]
        if slack < 60:
            return USAGE_TEXTS["menu_counting"]
        salary = self.config.get("salary", {})
        rate = self.app.view.salary.get("minute_rate")
        if salary.get("enabled", False) and not salary.get("hidden", False) and rate and rate > 0:
            return USAGE_TEXTS["menu_slack_money"].format(money=fmt_money(money_for(slack, rate)))
        return USAGE_TEXTS["menu_slack_time"].format(time=fmt_duration(slack))

    # ---------------- YouTube đang mở ----------------
    def _youtube_menu(self, parent):
        app, video = self.app, self.app.youtube
        status = video.player.status or {}
        sub = self._submenu(parent, "YouTube  ·  đang mở")
        self._item(sub, "Đổi link khác...", app.open_youtube_link_dialog, "paste_youtube")
        if video.is_playlist():
            count, position = status.get("playlist_count") or 0, status.get("playlist_pos")
            place = f"  ·  {position + 1}/{count}" if isinstance(position, int) and count > 1 else ""
            self._item(sub, f"Video tiếp theo{place}", video.next_video)
            self._item(sub, "Video trước", video.prev_video)
        self._item(sub, "Xem lại từ đầu" + ("  ·  đã xem hết" if status.get("eof") else ""), video.replay)
        self._radio(self._submenu(sub, "Lặp lại"), video.cfg.get("loop", "off"),
                    [(label, key) for key, label in LOOP_LABELS], video.set_loop)
        sub.add_separator()

        self._check(sub, "Hiện video khi rê chuột", video.cfg.get("hover_enabled", True), video.toggle_hover_enabled)
        delay = video.get_hover_delay()
        self._radio(self._submenu(sub, f"Giữ chuột bao lâu thì hiện  ·  {delay:g}s"),
                    _nearest(HOVER_DELAY_PRESETS, delay), [(f"{s:g} giây", s) for s in HOVER_DELAY_PRESETS],
                    video.set_hover_delay)
        self._radio(self._submenu(sub, "Kích thước video"),
                    _nearest([w for _, w in SIZE_PRESETS], int(video.cfg.get("width", 480))),
                    [(f"{name}  ·  {w}×{w * 9 // 16}", w) for name, w in SIZE_PRESETS], video.set_width)
        self._radio(self._submenu(sub, "Độ mờ video"), _nearest(OPACITY_PRESETS, video.get_opacity()),
                    [(f"{int(v * 100)}%  ·  " + ("rõ hẳn" if v >= 1.0 else f"mờ {round((1 - v) * 100)}%"), v)
                     for v in OPACITY_PRESETS], video.set_opacity)
        sub.add_separator()
        self._item(sub, "Tắt video YouTube", video.stop)
