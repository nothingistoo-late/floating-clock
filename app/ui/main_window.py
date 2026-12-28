"""
Floating Clock: cửa sổ đồng hồ nổi, nơi ráp các bộ phận lại với nhau và chạy vòng lặp chính.

Mỗi việc nằm ở một bộ phận riêng:
- app.view       : giao diện các dòng trên đồng hồ           (clock_view.py, clock_face.py)
- app.window     : vị trí, độ mờ, xuyên chuột, luôn trên cùng (window_controller.py)
- app.dialogs    : mở / xếp chồng các bảng                    (dialog_manager.py)
- app.alerts     : chuông & lời nhắc tới giờ                  (alerts.py)
- app.background : đếm giờ dùng app, heo đất, câu động viên... (background_tasks.py)
- app.mascot     : mèo, bong bóng thoại, mẹo                  (mascot_controller.py)
- app.updates    : kiểm tra & cài bản mới                     (update_controller.py)
- app.timer / stopwatch / pomodoro / alarms: phần tính toán, không dính giao diện (app/services/)
"""
import os
import time
import tkinter as tk
from datetime import datetime
from tkinter import colorchooser

from app.config import APP_DIR, BUNDLE_DIR, load_config, save_config
from app.core import features, shortcuts
from app.core.autostart import is_start_with_windows, set_start_with_windows
from app.core.license import LicenseManager
from app.core.logger import log_exception_throttled
from app.core.packaging import is_msix_packaged, open_startup_settings
from app.core.salary_calculator import calculate_salary_info, clear_ot_session, is_scheduled_workday
from app.core.win32_utils import GlobalHotkeyManager, ShowClockRequest
from app.core.work_schedule import departure_info, quote_context
from app.messages import STORE_TEXTS
from app.services.ai_service import AIManager
from app.services.alarm_scheduler import AlarmScheduler
from app.services.countdown_timer import CountdownTimer
from app.services.journal_tracker import JournalTracker
from app.services.mascot_service import MascotManager
from app.services.pomodoro import Pomodoro
from app.services.sound_service import FocusSoundManager, sound_mgr
from app.services.stopwatch import Stopwatch
from app.services.tip_service import TipService
from app.services.tray_icon import TrayIcon
from app.services.usage_tracker import UsageTracker
from app.services.weather_service import WeatherManager
from app.services.youtube_player import parse_youtube_url
from app.ui import theme
from app.ui.alerts import Alerts
from app.ui.background_tasks import BackgroundTasks
from app.ui.clock_face import TIMER_WARNING_SEC, static_color
from app.ui.clock_view import ClockView
from app.ui.context_menu import ContextMenuBuilder
from app.ui.dialog_manager import DialogManager
from app.ui.dialogs.control_center import ControlCenterDialog
from app.ui.dialogs.donate_dialog import DonateDialog
from app.ui.dialogs.goals_dialog import GoalsDialog
from app.ui.dialogs.overtime_start_dialog import OvertimeStartDialog
from app.ui.dialogs.pro_dialog import ProDialog
from app.ui.dialogs.profile_dialog import ProfileDialog
from app.ui.dialogs.salary_stats_dialog import SalaryStatsDialog
from app.ui.dialogs.task_dialog import QuickTaskDialog
from app.ui.dialogs.usage_report_dialog import UsageReportDialog
from app.ui.dialogs.weather_dialog import WeatherForecastDialog
from app.ui.dialogs.welcome_dialog import WelcomeDialog
from app.ui.dialogs.work_calendar_dialog import WorkCalendarDialog
from app.ui.dialogs.youtube_link_dialog import YouTubeLinkDialog
from app.ui.mascot_controller import MascotController
from app.ui.payslip_export import export_payslip
from app.ui.update_controller import UpdateController
from app.ui.window_controller import WindowController
from app.ui.youtube_overlay import YouTubeOverlay

APP_NAME = "Floating Clock"
FAST_TICK_MS, POLL_TICK_MS, IDLE_TICK_MS = 50, 200, 500
TICK_MARGIN_MS = 5          # dậy ngay SAU lúc đổi giây, khỏi vẽ trễ mất 1 nhịp


def next_tick_ms(fast, polling, until_changes):
    """
    Bao lâu nữa cần vẽ lại đồng hồ.
    :param fast: có thứ đổi liên tục (phần trăm giây, viền nháy) → 20 lần / giây
    :param polling: đang phải dò vị trí chuột (tự làm mờ)
    :param until_changes: số mili giây tới từng mốc sẽ đổi hình (sang giây mới, khung hình mèo kế tiếp...)
    """
    if fast:
        return FAST_TICK_MS
    soonest = min([POLL_TICK_MS if polling else IDLE_TICK_MS, *until_changes])
    return max(TICK_MARGIN_MS, int(soonest) + TICK_MARGIN_MS)


def find_icon():
    for folder in (BUNDLE_DIR, os.path.join(BUNDLE_DIR, "app", "assets"), APP_DIR):
        path = os.path.join(folder, "icon.ico")
        if os.path.exists(path):
            return path
    return ""


class FloatingClock:
    VISIBILITY_CHECK_SEC = 4

    def __init__(self, root):
        self.root = root
        self.config = config = load_config()
        self.closing = False
        self.current_mode = config.get("mode", "clock")
        self._loop_id = None
        self._last_second = None
        self._last_visibility_check = 0.0
        self._window_ready = False      # cửa sổ chưa đặt xong chỗ thì chưa được lưu tọa độ
        self._bound_keys = []

        # ---- Phần tính toán & dữ liệu ----
        self.timer = CountdownTimer(config.get("timer_duration", 300), config.get("timer_remaining", 300),
                                    config.get("timer_state", "stopped"))
        self.stopwatch = Stopwatch()
        self.pomodoro = Pomodoro(config)
        self.alarms = AlarmScheduler(config)
        self.license = LicenseManager(config, save_callback=self.save_config)
        self.usage = UsageTracker(config, self_activity=lambda: self.background.self_activity())
        self.journal = JournalTracker(config)          # giờ đến / về cho Hồ sơ công sở
        self.tips = TipService(config)
        sound_mgr.sound_enabled = config.get("sound_enabled", True)
        theme.init(config, save_callback=self.save_config, root=root)
        self.weather_mgr = WeatherManager(config)
        self.focus_sound_mgr = FocusSoundManager(config)
        self.ai_mgr = AIManager(config)
        self.mascot_mgr = MascotManager(root, config)
        self.current_quote = self.ai_mgr.get_offline_quote(quote_context(datetime.now()))

        # ---- Các bộ phận giao diện ----
        self.window = WindowController(self)
        self.dialogs = DialogManager(self)
        self.youtube = YouTubeOverlay(self)
        self.background = BackgroundTasks(self)
        self.alerts = Alerts(self)
        self.mascot = MascotController(self)
        self.updates = UpdateController(self)

        icon = find_icon()
        if icon:
            # default=...: mọi hộp thoại mở sau cũng dùng icon này, thay vì icon lông vũ mặc định của Tk
            root.iconbitmap(default=icon)
        self.window.setup()
        self.view = ClockView(self)
        self._bind_mouse()
        self.bind_shortcuts()
        self.view.refresh(datetime.now())
        self.window.place_initial()
        self._window_ready = True
        root.protocol("WM_DELETE_WINDOW", self.quit_app)
        theme.subscribe(self._on_theme_changed)
        self.license.subscribe(self.window.apply_capture_privacy)   # gỡ key → tắt luôn tàng hình

        # ---- Phím toàn hệ thống, khay, "mở app lần nữa thì hiện đồng hồ" ----
        self.hotkey_mgr = GlobalHotkeyManager(self._hotkey(), lambda: self.run_on_ui(self.window.on_hotkey))
        self.hotkey_mgr.start()
        self.tray = TrayIcon(icon, APP_NAME, self._tray_menu, self.window.force_show, self.run_on_ui)
        self.apply_tray_setting()
        self._show_request = ShowClockRequest()
        self._show_request.listen()

        self._tick()
        # Chạy sau deiconify ở main(): style Win32 bị Tk ghi đè lúc map cửa sổ
        root.after(0, self.window.on_mapped)
        root.after(50, self.window.sync_alpha)
        self.updates.schedule_startup_check()
        if not config.get("onboarded", False):
            root.after(400, self.open_welcome_dialog)

    # ---------------- Tiện ích chung ----------------
    def run_on_ui(self, callback):
        """Đẩy 1 hàm về luồng giao diện (gọi được từ luồng khác)."""
        self.root.after(0, callback)

    def save_config(self):
        cfg = self.config
        if self._window_ready:
            cfg["x"], cfg["y"] = self.root.winfo_x(), self.root.winfo_y()
        cfg["mode"] = self.current_mode
        cfg["timer_duration"] = self.timer.duration
        cfg["timer_remaining"] = self.timer.remaining
        cfg["timer_state"] = self.timer.state
        save_config(cfg)

    def refresh_view(self):
        """Vừa đổi cài đặt hiển thị → vẽ lại đồng hồ ngay."""
        if not self.closing:
            self.view.refresh(datetime.now())

    def get_today_departure_info(self, now):
        return departure_info(self.config, now)

    def calculate_salary_info(self, now):
        return calculate_salary_info(now, self.config, self.get_today_departure_info)

    def _on_theme_changed(self):
        self.view.apply_theme()
        self.refresh_view()

    # ---------------- Vòng lặp chính ----------------
    def wake(self):
        """Vẽ lại ngay, khỏi chờ nhịp kế tiếp (vừa bấm chạy / dừng, chuông vừa reo...)."""
        if not self.closing:
            if self._loop_id is not None:
                self.root.after_cancel(self._loop_id)
            self._loop_id = self.root.after(0, self._tick)

    def _tick(self):
        self._loop_id = None
        if self.closing:
            return
        delay = IDLE_TICK_MS
        try:
            now = datetime.now()
            if self._show_request.poll():      # có người mở app lần nữa
                self.window.force_show()
            self.alerts.tick_countdowns()
            self.window.poll_autohide()
            second = int(now.timestamp())
            if second != self._last_second:
                self._last_second = second
                self._every_second(now)
            self.mascot.update_sprite()
            self.view.render(now)
            self._update_border()
            delay = self._next_delay()
        except Exception:
            log_exception_throttled(source="UpdateLoop")
        # Đang xử lý mà có chỗ gọi wake() thì nhịp kế tiếp đã được hẹn rồi
        if not self.closing and self._loop_id is None:
            self._loop_id = self.root.after(delay, self._tick)

    def _every_second(self, now):
        if time.monotonic() - self._last_visibility_check >= self.VISIBILITY_CHECK_SEC:
            self._last_visibility_check = time.monotonic()
            self.window.ensure_visible()       # sau sleep, đổi màn hình, đóng hộp thoại...
        self.alerts.check_schedule(now)
        self.view.update_details(now)
        self.background.tick(now)
        self.mascot.tick_tips()

    def _update_border(self):
        waiting = self.youtube.hover_progress()
        if sound_mgr.is_ringing():
            role = "danger" if int(time.monotonic() * 4) % 2 == 0 else "warn"
            self.view.set_border(theme.palette()[role])
        elif waiting is not None:
            # Đang giữ chuột chờ chuyển sang YouTube: viền nháy đỏ, càng gần lúc chuyển càng nhanh
            self.view.set_border(self.youtube.blink_color(waiting))
        else:
            self.view.set_border(None)

    def _next_delay(self):
        mode, timer, pomo = self.current_mode, self.timer, self.pomodoro
        fast = (
            (mode == "clock" and self.config.get("show_ms", False))
            or (mode == "stopwatch" and self.stopwatch.running)
            or (mode == "timer" and timer.running and timer.remaining <= TIMER_WARNING_SEC)
            or sound_mgr.is_ringing() or self.youtube.hover_progress() is not None
        )
        changes = [1000 - datetime.now().microsecond // 1000]
        # Đếm ngược không trùng nhịp với giây của đồng hồ → dậy đúng lúc số giây còn lại đổi
        changes += [c.remaining % 1 * 1000 for c in (timer, pomo) if c.running]
        frame = self.mascot.ms_to_next_frame()
        if frame is not None:
            changes.append(frame)
        return next_tick_ms(fast, self.config.get("auto_hide", False), changes)

    # ---------------- Chuột ----------------
    def _bind_mouse(self):
        """Kéo thả + menu cho mọi phần của đồng hồ; mỗi phần có thể có thêm thao tác bấm / bấm đúp riêng."""
        rows = self.view.rows
        on_click = {
            rows["quote"]: self.request_next_quote,
            self.view.mascot_label: self.mascot.on_click,
            rows["overtime"]: self._on_overtime_click,
        }
        on_double_click = {
            rows["salary_day"]: self.open_salary_stats_dialog,
            rows["salary_month"]: self.open_salary_stats_dialog,
            rows["goal"]: self.open_goals_dialog,
        }

        def release(event, click):
            moved = self.window.stop_drag(event)
            if click and not moved:
                click()
            return "break"

        def double_click(action):
            action()
            return "break"

        for widget in self.view.widgets():
            click = on_click.get(widget)
            # Chỗ bấm 1 lần đã có tác dụng thì bấm đúp không làm gì thêm
            double = on_double_click.get(widget, (lambda: None) if click else self.on_double_click)
            widget.bind("<ButtonPress-1>", self.window.start_drag)
            widget.bind("<B1-Motion>", self.window.do_drag)
            widget.bind("<ButtonRelease-1>", lambda e, c=click: release(e, c))
            widget.bind("<Double-Button-1>", lambda e, d=double: double_click(d))
            widget.bind("<Button-3>", self.show_context_menu)
        # Enter / Leave không truyền lên cửa sổ cha → gắn cho mọi phần nhìn thấy
        for widget in (self.root, *self.view.widgets()):
            widget.bind("<Enter>", self.window.on_mouse_enter, add="+")
            widget.bind("<Leave>", self.window.on_mouse_leave, add="+")

    def on_double_click(self):
        if not self.start_pause():
            self.toggle_mini_mode()

    def show_context_menu(self, event):
        self.window.popup_menu(ContextMenuBuilder.build(self, parent=self.root), event.x_root, event.y_root)
        return "break"

    # ---------------- Phím tắt ----------------
    def _hotkey(self):
        return shortcuts.resolve(self.config)["click_through"]

    def bind_shortcuts(self):
        """Gắn lại phím tắt trên đồng hồ theo cài đặt (phím xuyên chuột do Windows quản lý riêng)."""
        actions = {
            "next_mode": self.cycle_next_mode, "focus_sound": self.toggle_focus_sound, "start_pause": self.start_pause,
            "paste_youtube": self.paste_youtube, "mini_mode": self.toggle_mini_mode,
            "hide_salary": self.toggle_salary_hide, "focus_task": self.open_quick_task_dialog,
            "weather": self.open_weather_dialog, "auto_hide": self.toggle_autohide,
            "dynamic_color": self.toggle_dynamic_color, "mascot": self.toggle_mascot,
        }
        for sequence in self._bound_keys:
            self.root.unbind(sequence)
        self._bound_keys = []

        def handler(action):
            def run(_event):
                action()
                return "break"
            return run

        for name, key in shortcuts.resolve(self.config).items():
            if key and name in actions and features.shortcut_active(self.config, name):
                for sequence in shortcuts.tk_sequences(key):
                    self.root.bind(sequence, handler(actions[name]))
                    self._bound_keys.append(sequence)

    def apply_shortcuts(self):
        """Vừa đổi phím ở Bảng điều khiển."""
        self.bind_shortcuts()
        self.hotkey_mgr.rebind(self._hotkey())

    def features_changed(self):
        """Vừa bật / tắt nhóm tính năng: dừng phần đang chạy của nhóm bị tắt, gắn lại phím tắt."""
        if not features.is_on(self.config, "youtube"):
            self.youtube.stop()
        if not features.is_on(self.config, "focus") and self.focus_sound_mgr.is_playing:
            self.toggle_focus_sound()
        self.bind_shortcuts()
        if self.current_mode not in features.visible_modes(self.config):
            self.switch_mode("clock")
        self.refresh_view()
        self.save_config()

    # ---------------- Khay hệ thống ----------------
    def _tray_menu(self):
        """Gọi từ luồng của khay: chỉ đọc config."""
        key = self._hotkey()
        return [
            ("Hiện đồng hồ", False, self.window.force_show),
            ("Xuyên chuột" + (f"\t{key}" if key else ""), self.config.get("click_through", False),
             self.window.toggle_click_through),
            ("Bảng điều khiển...", False, self.open_control_center),
            None,
            ("Thoát", False, self.quit_app),
        ]

    def apply_tray_setting(self):
        if self.config.get("tray_icon", True):
            self.tray.start()
        else:
            self.tray.stop()

    # ---------------- Chế độ ----------------
    def switch_mode(self, mode):
        self.current_mode = mode
        self.refresh_view()
        self.save_config()
        self.wake()

    def cycle_next_mode(self):
        modes = features.visible_modes(self.config)
        index = modes.index(self.current_mode) if self.current_mode in modes else -1
        self.switch_mode(modes[(index + 1) % len(modes)])

    def activate_today_departure(self):
        target, day = self.get_today_departure_info(datetime.now())
        self.config.update(target_time_str=target, target_time_label=f"Tan làm ({day})",
                           target_time_active=True, target_time_is_work=True)
        self.switch_mode("target_time")

    def start_pause(self):
        """Bắt đầu / tạm dừng theo chế độ đang xem. Trả False nếu chế độ này không có gì để chạy."""
        if self.current_mode == "timer":
            if self.timer.running:
                self.pause_timer()
            else:
                self.start_timer()
        elif self.current_mode == "stopwatch":
            self.toggle_stopwatch()
        elif self.current_mode == "pomodoro":
            self.toggle_pomodoro()
        else:
            return False
        return True

    # ---- Đếm ngược ----
    def start_quick_timer(self, seconds):
        self.set_timer_seconds(seconds)
        self.switch_mode("timer")
        self.start_timer()

    def set_timer_seconds(self, seconds):
        self.timer.set_duration(seconds)
        self._timer_changed()

    def start_timer(self):
        self.timer.start()
        self.alerts.close_timer_alert()
        self._timer_changed()

    def pause_timer(self):
        self.timer.pause()
        self._timer_changed()

    def reset_timer(self):
        self.timer.reset()
        self._timer_changed()

    def _timer_changed(self):
        self.save_config()
        self.wake()

    # ---- Bấm giờ ----
    def toggle_stopwatch(self):
        self.stopwatch.toggle()
        self.wake()

    def reset_stopwatch(self):
        self.stopwatch.reset()
        self.wake()

    # ---- Pomodoro ----
    def toggle_pomodoro(self):
        self.pomodoro.toggle()
        self.wake()

    def reset_pomodoro(self):
        self.pomodoro.reset()
        self.wake()

    def skip_pomodoro(self):
        self.pomodoro.skip()
        self.wake()

    def start_pomodoro_work(self):
        self.pomodoro.enter("work")
        self.switch_mode("pomodoro")

    # ---------------- Bật / tắt phần hiển thị ----------------
    def _toggle(self, key, default):
        self.config[key] = not self.config.get(key, default)
        self.refresh_view()
        self.save_config()

    def toggle_mini_mode(self):
        self._toggle("mini_mode", False)

    def toggle_dynamic_color(self):
        self._toggle("dynamic_time_color", True)

    def toggle_mascot(self):
        self._toggle("show_mascot", True)

    def toggle_lock(self):
        self._toggle("locked", False)

    def toggle_autohide(self):
        self.window.set_autohide(not self.config.get("auto_hide", False))

    def toggle_salary_hide(self):
        salary = self.config.setdefault("salary", {})
        salary["hidden"] = not salary.get("hidden", False)
        self.refresh_view()
        self.save_config()

    def set_mascot_action(self, action):
        self.config["mascot_action"] = action
        self.save_config()
        self.wake()

    def set_text_color(self, color_hex):
        """Màu số giờ cố định. Rỗng = dùng màu chữ của giao diện Sáng / Tối."""
        self.config["clock_text_color"] = color_hex or ""
        if color_hex:
            self.config["dynamic_time_color"] = False
        self.refresh_view()
        self.save_config()

    def pick_custom_color(self):
        try:
            color = colorchooser.askcolor(color=static_color(self.config), title="Chọn màu chữ")[1]
        finally:
            # Bảng chọn màu của Windows hay làm cửa sổ không viền biến mất sau khi đóng
            self.root.after(50, self.window.ensure_visible)
        if color:
            self.set_text_color(color)

    def set_font_size(self, size):
        self.config["font_size"] = size
        self.view.set_font_size()
        self.save_config()

    def request_next_quote(self):
        self.background.next_quote()

    # ---------------- Âm thanh tập trung ----------------
    def _sound_changed(self, *_result):
        self.run_on_ui(self.refresh_view)

    def toggle_focus_sound(self):
        self.focus_sound_mgr.toggle(sound_type=self.config.get("focus_sound", {}).get("sound_type", "rain"),
                                    callback=self._sound_changed)
        self.refresh_view()

    def select_and_play_sound(self, sound_type):
        self.config.setdefault("focus_sound", {}).update(sound_type=sound_type, enabled=True)
        self.save_config()
        self.focus_sound_mgr.play(sound_type=sound_type, callback=self._sound_changed)
        self.refresh_view()

    # ---------------- Tăng ca ----------------
    def _on_overtime_click(self):
        # Đang tăng ca → mở thống kê (sửa / dừng)
        if self.view.salary.get("ot_active"):
            self.open_salary_stats_dialog()
        else:
            self.open_overtime_start_dialog()

    def stop_overtime_session(self):
        # Lưu số phút của phiên vào Lịch đi làm trước khi dừng → không mất tiền tăng ca khi qua ngày
        minutes = self.calculate_salary_info(datetime.now()).get("ot_minutes", 0)
        clear_ot_session(self.config, minutes)
        self.save_config()
        self.refresh_view()

    # ---------------- YouTube ----------------
    def play_youtube_url(self, raw_url):
        ok, message = self.youtube.play_url(raw_url)
        if not ok:
            self.dialogs.message("showwarning", "Xem YouTube", message)

    def paste_youtube(self):
        """Clipboard có link YouTube thì phát luôn, không thì mở hộp thoại dán link."""
        try:
            text = self.root.clipboard_get()
        except tk.TclError:
            text = ""        # clipboard trống hoặc đang chứa ảnh
        if parse_youtube_url(text):
            self.play_youtube_url(text)
        else:
            self.open_youtube_link_dialog()

    # ---------------- Mở các bảng ----------------
    def open_control_center(self, page=None):
        dialog = self.dialogs.open("control_center", lambda: ControlCenterDialog(self, initial_tab=page))
        if page is not None:
            dialog.select_page(page)

    def open_help(self):
        self.open_control_center("help")

    def open_salary_stats_dialog(self):
        self.dialogs.open("salary_stats", lambda: SalaryStatsDialog(self))

    def open_work_calendar_dialog(self, on_change=None):
        """Lịch đi làm: bấm ngày nào để đổi Đi làm ⇄ Nghỉ (tính lương theo đó)."""
        dialog = self.dialogs.open("work_calendar", lambda: WorkCalendarDialog(self, on_change=on_change))
        dialog.on_change = on_change or dialog.on_change

    def open_overtime_start_dialog(self):
        now = datetime.now()
        # Ngày nghỉ / lễ: tăng ca tính cả ngày → gợi ý giờ hiện tại thay vì giờ tan ca
        start = self.get_today_departure_info(now)[0][:5] if is_scheduled_workday(now, self.config) else f"{now:%H:%M}"
        self.dialogs.open("overtime", lambda: OvertimeStartDialog(self, default_time=start))

    def open_quick_task_dialog(self):
        self.dialogs.open("task", lambda: QuickTaskDialog(self))

    def open_weather_dialog(self):
        self.dialogs.open("weather", lambda: WeatherForecastDialog(self))

    def open_youtube_link_dialog(self):
        self.dialogs.open("youtube_link", lambda: YouTubeLinkDialog(self, initial_url=""))

    def open_donate_dialog(self):
        self.dialogs.open("donate", lambda: DonateDialog(self))

    def open_usage_dialog(self):
        self.dialogs.open("usage", lambda: UsageReportDialog(self))

    def open_goals_dialog(self):
        self.dialogs.open("goals", lambda: GoalsDialog(self))

    def open_profile_dialog(self):
        self.dialogs.open("profile", lambda: ProfileDialog(self))

    def open_pro_dialog(self, reason=None):
        """reason: tên tính năng Pro vừa bấm khi chưa kích hoạt."""
        old = self.dialogs.get("pro")
        if reason and old is not None:
            old.close()          # mở lại để hiện đúng dòng "X là tính năng Pro"
        self.dialogs.open("pro", lambda: ProDialog(self, reason=reason))

    def open_welcome_dialog(self):
        self.dialogs.open("welcome", lambda: WelcomeDialog(self))

    def export_payslip(self):
        """Xuất phiếu lương kỳ này (HTML in đẹp → trình duyệt → Lưu PDF)."""
        try:
            export_payslip(self.config, self.root)
        finally:
            self.root.after(50, self.window.ensure_visible)

    # ---------------- Khởi động cùng Windows ----------------
    def open_startup_settings(self):
        """Bản Microsoft Store: hướng dẫn rồi mở Cài đặt Windows > Ứng dụng > Khởi động."""
        self.dialogs.message("showinfo", STORE_TEXTS["autostart_title"], STORE_TEXTS["autostart_body"])
        if not open_startup_settings():
            self.dialogs.message("showwarning", STORE_TEXTS["autostart_title"], STORE_TEXTS["autostart_open_failed"])

    def toggle_windows_autostart(self):
        if is_msix_packaged():
            self.open_startup_settings()
            return
        want = not is_start_with_windows()
        if set_start_with_windows(want) and is_start_with_windows() == want:
            self.dialogs.message("showinfo", "Khởi động cùng Windows",
                                 f"Đã {'bật' if want else 'tắt'} tự khởi động cùng Windows!")
        else:
            self.dialogs.message(
                "showerror", "Khởi động cùng Windows",
                "Không cập nhật được autostart.\nPath app có thể đã đổi hoặc không ghi được Registry.")

    # ---------------- Áp lại sau khi nhập cài đặt / Thoát ----------------
    def reload_settings(self):
        """Config vừa bị thay nội dung (nhập file cài đặt): áp lại mọi thứ đang phụ thuộc vào nó."""
        self.current_mode = self.config.get("mode", "clock")
        self.timer.set_duration(self.config.get("timer_duration", 300))
        self.pomodoro.reset()
        sound_mgr.sound_enabled = self.config.get("sound_enabled", True)
        self.focus_sound_mgr.set_volume(self.config.get("focus_sound", {}).get("volume", 50))
        self.apply_shortcuts()
        self.apply_tray_setting()
        self.window.sync_alpha()
        theme.refresh()
        self.save_config()

    def quit_app(self):
        """Mỗi bước dọn dẹp lỗi riêng thì ghi log rồi đi tiếp, không để app kẹt lại."""
        self.closing = True
        steps = (
            self.mascot.close_bubble,
            self.root.withdraw,             # ẩn ngay để không thấy đơ trên màn hình
            self.save_config,
            self.tray.stop,
            self.youtube.shutdown,
            self.focus_sound_mgr.stop,
            sound_mgr.stop_alarm,
            self.hotkey_mgr.stop,
            self.usage.flush,
            self.journal.flush,
            self.root.destroy,
        )
        for step in steps:
            try:
                step()
            except Exception:
                log_exception_throttled(source="Quit")
        # Thoát ngay lập tức (tránh Python bị giật lag khi dọn dẹp các luồng nền)
        os._exit(0)
