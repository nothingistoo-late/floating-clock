"""
Main Floating Clock Window UI and Core Event Loops
"""
from datetime import datetime, timedelta
import math
import os
import random
import time
import tkinter as tk
from tkinter import colorchooser

from app.config import APP_DIR, BUNDLE_DIR, load_config, save_config
from app.constants import APP_VERSION, POMO_DURATION_LIMITS
from app.core.autostart import is_start_with_windows, set_start_with_windows
from app.core.packaging import is_msix_packaged, open_startup_settings
from app.core.salary_calculator import calculate_salary_info
from app.core.system_monitor import get_cpu_usage_percent, get_ram_usage_percent
from app.core.win32_utils import (
    GlobalHotkeyManager,
    ShowClockRequest,
    is_popup_menu_open,
    force_topmost,
    get_monitor_work_area,
    get_virtual_screen_rect,
    hide_from_taskbar,
    is_any_mouse_button_down,
    is_click_through_active,
    is_window_visible_win32,
    raise_topmost_noactivate,
    set_click_through,
)
from app.services.ai_service import AIManager
from app.services.sound_service import FocusSoundManager, sound_mgr
from app.services.update_installer import UpdateInstaller
from app.services.update_service import UpdateManager
from app.services.ytdlp_updater import YtDlpUpdater
from app.services.weather_service import WeatherManager
from app.ui.context_menu import ContextMenuBuilder
from app.ui.dialogs.alert_dialog import AlertNotificationDialog
from app.ui.dialogs.control_center import ControlCenterDialog
from app.ui.dialogs.donate_dialog import DonateDialog
from app.ui.dialogs.hydration_dialog import HydrationReminderDialog
from app.ui.dialogs.task_dialog import QuickTaskDialog
from app.ui.dialogs.update_dialog import UpdateNotificationDialog
from app.ui.dialogs.update_install_dialog import UpdateInstallDialog
from app.ui.dialogs.update_progress_dialog import UpdateProgressDialog
from app.ui.dialogs.weather_dialog import WeatherForecastDialog
from app.ui.dialogs.overtime_start_dialog import OvertimeStartDialog
from app.ui.dialogs.salary_stats_dialog import SalaryStatsDialog
from app.ui.dialogs.work_calendar_dialog import WorkCalendarDialog
from app.core.work_calendar import fmt_minutes
from app.ui import theme
from app.ui.widgets import RoundedButton, TabularText
from app.ui.dialogs.youtube_link_dialog import YouTubeLinkDialog
from app.ui.youtube_overlay import YouTubeOverlay
from app.services.youtube_player import parse_youtube_url
from app.core.salary_calculator import clear_ot_session, is_holiday_date, is_scheduled_workday, reset_ot_session_if_needed
from app.core.logger import log_exception_throttled
from app.services.mascot_service import MascotManager
from app.services.tip_service import TipService
from app.messages import (
    ALERT_MESSAGES, CAPTURE_TEXTS, GOALS_TEXTS, PROFILE_TEXTS, STORE_TEXTS, TIP_PREFIX, TIPS, UPDATE_TEXTS,
    USAGE_TEXTS,
)
from app.core.app_usage import CAT_FUN, fmt_duration, fmt_money, is_paid_moment, money_for
from app.core.license import LicenseManager
from app.core.savings_goals import GoalProgress, get_goals, goals_settings, save_goals
from app.core.screen_privacy import set_hidden_from_capture, supports_hide_from_capture
from app.core.work_profile import BADGE_NAMES, unlock_new_badges
from app.services.journal_tracker import JournalTracker
from app.services.usage_tracker import UsageTracker
from app.ui.dialogs.goals_dialog import GoalsDialog
from app.ui.dialogs.pro_dialog import ProDialog
from app.ui.dialogs.profile_dialog import ProfileDialog
from app.ui.dialogs.usage_report_dialog import UsageReportDialog
from app.ui.payslip_export import export_payslip
from app.ui.widgets import text_width
from tkinter import messagebox


class FloatingClock:
    def __init__(self, root):
        self.root = root
        self.config = load_config()
        # Bản quyền Pro (key ký số, kiểm tra offline) + các tính năng Pro
        self.license = LicenseManager(self.config, save_callback=self.save_config)
        self.license.subscribe(self._on_license_changed)
        self.usage = UsageTracker(self.config, self_activity=self._usage_self_activity)
        self.journal = JournalTracker(self.config)          # giờ đến / về cho Hồ sơ công sở
        self.goal_progress = GoalProgress(self.config)      # Heo đất mục tiêu
        self._goal_bar_sig = None
        self._next_badge_check = time.monotonic() + 20      # khởi động xong một lúc mới xét huy hiệu

        sound_mgr.sound_enabled = self.config.get("sound_enabled", True)
        # Bộ quy chuẩn giao diện (Sáng mềm / Than chì) — cửa sổ đã chuyển sang theme mới tự vẽ lại khi đổi
        theme.init(self.config, save_callback=self.save_config, root=self.root)
        self.weather_mgr = WeatherManager(self.config)
        self.focus_sound_mgr = FocusSoundManager(self.config)
        self.ai_mgr = AIManager(self.config)
        self.mascot_mgr = MascotManager(self.root, self.config)
        # Mèo nhắc mẹo sử dụng đúng lúc, mỗi mẹo một lần
        self.tips = TipService(self.config)
        self.update_mgr = UpdateManager(self.config)
        # Cập nhật yt-dlp (trình lấy video YouTube) cùng lúc với kiểm tra cập nhật app
        self.ytdlp_updater = YtDlpUpdater()
        self._last_mascot_state = None
        # Popup xem YouTube khi rê chuột vào đồng hồ
        self.youtube = YouTubeOverlay(self)
        # Mở app lần nữa (double-click run_clock.bat) → bản đang chạy này được gọi hiện đồng hồ lại
        self._show_request = ShowClockRequest()
        try:
            self._show_request.listen()
        except Exception:
            pass

        # Global Hotkey Manager (Fix F8 click-through lock)
        # Debounce F8: tránh queue nhiều after() khi giữ/spam phím → config lệch với style thật
        self._click_through_toggle_ts = 0.0
        self._last_visibility_check = 0.0
        self.hotkey_mgr = GlobalHotkeyManager(on_f8_pressed=lambda: self.root.after(0, self._on_f8_hotkey))
        self.hotkey_mgr.start()

        self.current_mode = self.config.get("mode", "clock")
        self.timer_duration = self.config.get("timer_duration", 300)
        self.timer_remaining = self.config.get("timer_remaining", 300)
        self.timer_state = self.config.get("timer_state", "stopped")
        self.timer_last_tick = time.monotonic()

        # Stopwatch State
        self.stopwatch_running = False
        self.stopwatch_start_time = 0.0
        self.stopwatch_elapsed = 0.0
        self.stopwatch_laps = []
        self.stopwatch_last_lap_time = 0.0

        # Pomodoro State
        self.pomo_running = False
        self.pomo_stage = "work"
        self.pomo_remaining = self.pomo_stage_seconds("work")
        self.pomo_last_tick = time.monotonic()
        self.pomo_cycle_count = 0
        # Tăng mỗi lần chuyển giai đoạn — dialog hết phiên cũ không được bật chạy giai đoạn người dùng đã tự đổi
        self._pomo_gen = 0

        self.last_water_remind_time = time.time()
        self.last_alarm_checked_min = -1
        self.last_quote_update_time = time.time()
        self.current_quote = self.ai_mgr.get_offline_quote("morning")

        self.drag_start_x = 0
        self.drag_start_y = 0
        self.drag_moved = False
        self.alert_dialog = None
        self.flash_step = 0

        self._last_rendered_text = ""
        self._last_sublabel_text = ""
        self._last_quote_rendered = ""
        self._last_sd_rendered = ""
        self._last_sm_rendered = ""
        self._last_task_rendered = ""
        self._last_sys_rendered = ""
        self._last_weather_rendered = ""
        self._last_snd_rendered = ""

        # Performance throttles
        self._last_sec_rendered = -1
        self._cached_salary_info = {}

        # Context Menu State & Ghost Window Prevention
        self._current_menu = None
        self._menu_anchor = None
        self._is_menu_open = False
        self._hydration_dialog = None

        # Thiết lập Icon cho ứng dụng.
        # default=...: mọi hộp thoại (Toplevel) mở sau cũng dùng icon này, thay vì icon lông vũ mặc định của Tk
        icon_candidates = [
            os.path.join(BUNDLE_DIR, "icon.ico"),
            os.path.join(BUNDLE_DIR, "app", "assets", "icon.ico"),
            os.path.join(APP_DIR, "icon.ico"),
        ]
        for ipath in icon_candidates:
            if os.path.exists(ipath):
                try:
                    self.root.iconbitmap(default=ipath)
                    break
                except Exception:
                    pass

        # Tool window: không nút taskbar và không vào Alt+Tab.
        # Đặt trước overrideredirect để Tk tạo wrapper đúng kiểu.
        try:
            self.root.attributes("-toolwindow", True)
        except Exception:
            pass
        self.root.overrideredirect(True)
        self.root.attributes("-topmost", True)
        self.root.attributes("-alpha", self.config.get("opacity", 0.90))
        self._build_ui()
        # Đổi Sáng / Tối → tô lại đồng hồ ngay
        self._theme_token = theme.subscribe(self._on_theme_changed)
        self.setup_bindings()
        self.adjust_size_and_position(initial=True)

        # Đảm bảo auto_hide và click_through chỉ được bật 1 trong 2 (loại trừ lẫn nhau)
        if self.config.get("click_through", False) and self.config.get("auto_hide", False):
            self.config["auto_hide"] = False

        # Click-through lúc này cửa sổ còn withdraw — chỉ đánh dấu, apply thật sau khi map
        self._pending_click_through = bool(self.config.get("click_through", False))

        # First weather fetch
        if self.config.get("weather", {}).get("enabled", True):
            self.refresh_weather()

        self._is_closing = False
        try:
            self.root.protocol("WM_DELETE_WINDOW", self.quit_app)
        except Exception:
            pass

        self.update_loop()
        # Chạy sau deiconify ở main(): Win32 style bị Tk ghi đè lúc map cửa sổ.
        self.root.after(0, self._on_window_mapped)
        # auto_hide bật sẵn thì làm mờ ngay nếu chuột không nằm trên đồng hồ
        self.root.after(50, self._sync_autohide_alpha)

        # Tự động kiểm tra bản cập nhật ngầm sau khi app khởi động xong
        if self.config.get("check_updates_on_startup", True) and not is_msix_packaged():
            self.root.after(4000, lambda: self.check_for_updates(interactive=False))

    def save_config(self):
        try:
            self.config["x"] = self.root.winfo_x()
            self.config["y"] = self.root.winfo_y()
            self.config["mode"] = self.current_mode
            self.config["timer_duration"] = self.timer_duration
            self.config["timer_remaining"] = self.timer_remaining
            self.config["timer_state"] = self.timer_state
            save_config(self.config)
        except Exception:
            pass

    def get_today_departure_info(self, now):
        work_cfg = self.config.get("work_departure", {
            "start_time": "08:30",
            "mon_fri_time": "17:45",
            "sat_time": "16:00",
            "auto_schedule": True
        })
        weekday = now.weekday()
        vn_days = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ Nhật"]
        tag = vn_days[weekday]
        if weekday == 5:
            dep_time = work_cfg.get("sat_time", "16:00") + ":00"
        else:
            dep_time = work_cfg.get("mon_fri_time", "17:45") + ":00"
        return dep_time, tag

    @staticmethod
    def _normalize_time_str(time_str, default="00:00:00"):
        """Đảm bảo chuỗi giờ luôn chuẩn định dạng HH:MM:SS kể cả khi người dùng nhập HH:MM"""
        if not time_str:
            return default
        parts = str(time_str).strip().split(":")
        if len(parts) == 2:
            return f"{parts[0].zfill(2)}:{parts[1].zfill(2)}:00"
        elif len(parts) == 3:
            return f"{parts[0].zfill(2)}:{parts[1].zfill(2)}:{parts[2].zfill(2)}"
        return default

    def calculate_workday_progress(self, now):
        work_cfg = self.config.get("work_departure", {})
        start_str = work_cfg.get("start_time", "08:30")
        dep_time, _ = self.get_today_departure_info(now)
        try:
            today_str = now.strftime("%Y-%m-%d")
            norm_start = self._normalize_time_str(start_str, "08:30:00")
            norm_dep = self._normalize_time_str(dep_time, "17:45:00")
            dt_start = datetime.strptime(f"{today_str} {norm_start}", "%Y-%m-%d %H:%M:%S")
            dt_end = datetime.strptime(f"{today_str} {norm_dep}", "%Y-%m-%d %H:%M:%S")
            total_sec = (dt_end - dt_start).total_seconds()
            if total_sec <= 0:
                return 0.0, 0, 0
            if now < dt_start:
                return 0.0, total_sec, 0
            elif now > dt_end:
                return 100.0, total_sec, total_sec
            else:
                elapsed = (now - dt_start).total_seconds()
                pct = max(0.0, min(100.0, (elapsed / total_sec) * 100.0))
                return pct, total_sec, elapsed
        except Exception:
            return 0.0, 0, 0

    def get_current_context_tag(self, now):
        weekday = now.weekday()
        hour = now.hour
        minute = now.minute

        if weekday == 4 and hour >= 14:
            return "friday"
        if weekday == 5:
            return "saturday"
        if 16 <= hour < 18:
            return "leaving_soon"
        if 11 <= hour < 13:
            return "lunch"
        if 6 <= hour < 11:
            return "morning"
        if 13 <= hour < 16:
            return "afternoon"
        return "night"

    def request_next_quote(self):
        now_ts = time.time()
        # Chống spam gọi API AI liên tục khi click nhanh hoặc double-click
        if now_ts - getattr(self, "_last_quote_request_ts", 0) < 1.0:
            return
        self._last_quote_request_ts = now_ts

        now = datetime.now()
        ctx = self.get_current_context_tag(now)

        def _on_quote_received(quote, is_ai, error):
            if quote:
                self.current_quote = quote
                self.last_quote_update_time = time.time()
                if self.config.get("show_quote", True):
                    self.quote_label.configure(text=quote)
                self._check_and_resize(self.time_label.cget("text"), self.sub_label.cget("text"))

        self.ai_mgr.fetch_ai_quote(ctx, callback=_on_quote_received, dispatcher=lambda fn: self.root.after(0, fn))

    def get_dynamic_color_by_seconds(self, remaining_sec, is_elapsed=False):
        if not self.config.get("dynamic_time_color", True):
            return self._clock_text_color()

        # Ngưỡng > 6h / > 3h / >= 2h / >= 1h — bảng màu đọc rõ trên cả nền sáng lẫn tối
        hrs = max(0.0, float(remaining_sec) / 3600.0)
        for i, (limit, color) in enumerate(theme.time_colors()):
            if (hrs > limit) if i < 2 else (hrs >= limit):
                return color
        return theme.palette()["text"]

    def calculate_salary_info(self, now):
        return calculate_salary_info(now, self.config, self.get_today_departure_info)

    def toggle_salary_hide(self):
        self.config.setdefault("salary", {})
        self.config["salary"]["hidden"] = not self.config["salary"].get("hidden", False)
        self.save_config()

    def open_salary_stats_dialog(self):
        """Double-click dòng lương → thống kê gross / OT / BHXH / net."""
        if hasattr(self, "_salary_stats_dialog") and self._salary_stats_dialog:
            try:
                if self._salary_stats_dialog.winfo_exists():
                    self._show_tracked_dialog(self._salary_stats_dialog)
                    return
            except Exception:
                pass
        self._salary_stats_dialog = SalaryStatsDialog(self)
        self._bind_dialog_restore(self._salary_stats_dialog)

    def export_payslip(self):
        """Menu → Xuất phiếu lương kỳ này (HTML in đẹp → trình duyệt → Lưu PDF)."""
        try:
            export_payslip(self.config, self.root)
        finally:
            self.root.after(50, self.ensure_window_visible)

    def open_work_calendar_dialog(self, on_change=None):
        """Lịch đi làm: tick sẵn ngày đi làm, bấm ngày nào để đổi Đi làm ⇄ Nghỉ (tính lương theo đó)."""
        dlg = getattr(self, "_work_calendar_dialog", None)
        if dlg:
            try:
                if dlg.winfo_exists():
                    dlg.on_change = on_change or dlg.on_change
                    self._show_tracked_dialog(dlg)
                    return
            except Exception:
                pass
        self._work_calendar_dialog = WorkCalendarDialog(self, on_change=on_change)
        self._bind_dialog_restore(self._work_calendar_dialog)

    def open_overtime_start_dialog(self):
        """Sau tan làm: nhập giờ bắt đầu tăng ca."""
        now = datetime.now()
        dep, _ = self.get_today_departure_info(now)
        default_t = (dep or "17:45")[:5]
        # Ngày nghỉ / lễ: OT tính cả ngày → gợi ý giờ hiện tại thay vì giờ tan ca
        if not is_scheduled_workday(now, self.config):
            default_t = now.strftime("%H:%M")
        if hasattr(self, "_ot_dialog") and self._ot_dialog:
            try:
                if self._ot_dialog.winfo_exists():
                    self._show_tracked_dialog(self._ot_dialog)
                    return
            except Exception:
                pass
        self._ot_dialog = OvertimeStartDialog(self, default_time=default_t)
        self._bind_dialog_restore(self._ot_dialog)

    # ---------------- 📺 YOUTUBE KHI HOVER ----------------
    def open_youtube_link_dialog(self):
        """Mở hộp thoại dán link YouTube."""
        if getattr(self, "_yt_dialog", None):
            try:
                if self._yt_dialog.winfo_exists():
                    self._show_tracked_dialog(self._yt_dialog)
                    return
            except Exception:
                pass
        self._yt_dialog = YouTubeLinkDialog(self, initial_url="")
        self._bind_dialog_restore(self._yt_dialog)

    def play_youtube_url(self, raw_url):
        ok, msg = self.youtube.play_url(raw_url)
        if not ok:
            self._safe_messagebox("showwarning", "Xem YouTube", msg)

    def stop_youtube(self):
        self.youtube.stop()

    def toggle_youtube_hover(self):
        self.youtube.toggle_hover_enabled()

    def _on_paste_youtube(self, event=None):
        """Ctrl+V trên đồng hồ: clipboard có link YouTube thì phát luôn, không thì mở hộp thoại."""
        try:
            txt = self.root.clipboard_get()
        except Exception:
            txt = ""
        if parse_youtube_url(txt):
            self.play_youtube_url(txt)
        else:
            self.open_youtube_link_dialog()
        return "break"

    def stop_overtime_session(self):
        # Lưu số phút của phiên vào Lịch đi làm trước khi dừng → không mất tiền tăng ca khi qua ngày
        try:
            minutes = self.calculate_salary_info(datetime.now()).get("ot_minutes", 0)
        except Exception:
            minutes = 0
        clear_ot_session(self.config, minutes)
        self.save_config()
        self.update_extra_info_visibility()

    def _on_salary_label_release(self, event):
        self.stop_drag(event)
        return "break"

    def _on_salary_label_double_click(self, event):
        self.open_salary_stats_dialog()
        return "break"

    def _on_ot_btn_release(self, event):
        self.stop_drag(event)
        if getattr(self, "drag_moved", False):
            return "break"
        sal = self.config.get("salary", {})
        if sal.get("ot_start") and sal.get("ot_date") == datetime.now().strftime("%Y-%m-%d"):
            # Đang OT → mở thống kê (sửa/dừng)
            self.open_salary_stats_dialog()
        else:
            self.open_overtime_start_dialog()
        return "break"

    def _update_ot_button_visibility(self, s_info=None):
        """Hiện nút OT sau tan làm; đổi chữ khi đang tăng ca."""
        if self.config.get("mini_mode", False):
            if hasattr(self, "ot_btn"):
                self.ot_btn.pack_forget()
            return
        sal_cfg = self.config.get("salary", {})
        if not sal_cfg.get("enabled", False):
            self.ot_btn.pack_forget()
            return
        if s_info is None:
            try:
                s_info = self.calculate_salary_info(datetime.now())
            except Exception:
                s_info = {}
        show = bool(s_info.get("show_ot_button"))
        ot_active = bool(s_info.get("ot_active"))
        if not show and not ot_active:
            self.ot_btn.pack_forget()
            return
        if ot_active:
            mins = s_info.get("ot_minutes", 0)
            mult = s_info.get("ot_multiplier_used", 1)
            self.ot_btn.configure(text=f"Đang tăng ca {fmt_minutes(mins)} ×{mult:g}", fg=theme.palette()["warn"])
        else:
            self.ot_btn.configure(text="Bắt đầu tăng ca  ›", fg=theme.palette()["warn"])
        # Pack sau dòng lương tháng nếu có, không thì sau daily
        if not self.ot_btn.winfo_manager():
            self.ot_btn.pack(anchor="center", pady=(1, 0))

    def open_quick_task_dialog(self):
        if hasattr(self, "_task_dialog") and self._task_dialog:
            try:
                if self._task_dialog.winfo_exists():
                    self._show_tracked_dialog(self._task_dialog)
                    return
            except Exception:
                pass
        self._task_dialog = QuickTaskDialog(self)
        self._bind_dialog_restore(self._task_dialog)

    def open_weather_dialog(self):
        if hasattr(self, "_weather_dialog") and self._weather_dialog:
            try:
                if self._weather_dialog.winfo_exists():
                    self._show_tracked_dialog(self._weather_dialog)
                    return
            except Exception:
                pass
        self._weather_dialog = WeatherForecastDialog(self)
        self._bind_dialog_restore(self._weather_dialog)

    def open_donate_dialog(self):
        """Menu chuột phải → Ủng hộ tác giả (QR / chuyển khoản / Momo / Ko-fi / sao GitHub)."""
        dlg = getattr(self, "_donate_dialog", None)
        if dlg:
            try:
                if dlg.winfo_exists():
                    self._show_tracked_dialog(dlg)
                    return
            except Exception:
                pass
        self._donate_dialog = DonateDialog(self)
        self._bind_dialog_restore(self._donate_dialog)

    # ---------------- 💎 FLOATING CLOCK PRO ----------------
    def _open_single_dialog(self, attr, factory):
        """Mở hộp thoại (mỗi loại 1 cái): đang mở rồi thì đưa lên trên, chưa có thì tạo mới."""
        dlg = getattr(self, attr, None)
        if dlg:
            try:
                if dlg.winfo_exists():
                    self._show_tracked_dialog(dlg)
                    return dlg
            except Exception:
                pass
        dlg = factory()
        setattr(self, attr, dlg)
        self._bind_dialog_restore(dlg)
        return dlg

    def open_pro_dialog(self, reason=None):
        """Menu → Floating Clock Pro; hoặc bấm vào tính năng Pro khi chưa kích hoạt (reason = tên tính năng)."""
        old = getattr(self, "_pro_dialog", None)
        if reason and old:
            try:
                old.close()   # mở lại để hiện đúng dòng "X là tính năng Pro"
            except Exception:
                pass
            self._pro_dialog = None
        self._open_single_dialog("_pro_dialog", lambda: ProDialog(self, reason=reason))

    def open_usage_dialog(self):
        """Menu → Tiện ích → Lương của tôi đi đâu?"""
        self._open_single_dialog("_usage_dialog", lambda: UsageReportDialog(self))

    def _usage_self_activity(self):
        """
        Đang dùng chính đồng hồ: video YouTube trên đồng hồ đang phát → tính là "YouTube"
        (mpv vẽ vào cửa sổ của app nên Windows báo cửa sổ đang dùng là đồng hồ). Còn lại → không tính.
        """
        yt = getattr(self, "youtube", None)
        try:
            if yt is not None and yt.is_active() and not (yt.player.status or {}).get("paused"):
                return "YouTube", CAT_FUN
        except Exception:
            pass
        return None

    def open_goals_dialog(self):
        """Menu → Heo đất mục tiêu (hoặc double-click thanh heo đất trên đồng hồ)."""
        self._open_single_dialog("_goals_dialog", lambda: GoalsDialog(self))

    def open_profile_dialog(self):
        """Menu → Hồ sơ công sở"""
        self._open_single_dialog("_profile_dialog", lambda: ProfileDialog(self))

    def _on_license_changed(self):
        # Gỡ key → tắt luôn tàng hình (tính năng Pro); kích hoạt → bật lại nếu trước đó đã chọn
        self.apply_capture_privacy()

    def toggle_hide_from_capture(self):
        """Menu → Hiển thị → Tàng hình khi chia sẻ màn hình (Pro)."""
        if not self.license.is_pro:
            self.open_pro_dialog(CAPTURE_TEXTS["menu"])
            return
        if not supports_hide_from_capture():
            self._safe_messagebox("showwarning", CAPTURE_TEXTS["menu"], CAPTURE_TEXTS["unsupported"])
            return
        want = not self.config.get("hide_from_capture", False)
        self.config["hide_from_capture"] = want
        if not self.apply_capture_privacy() and want:
            self.config["hide_from_capture"] = False
            self._safe_messagebox("showwarning", CAPTURE_TEXTS["menu"], CAPTURE_TEXTS["failed"])
        elif want:
            self.show_mascot_speech_bubble(CAPTURE_TEXTS["on_toast"])
        self.save_config()

    def capture_privacy_active(self):
        return bool(self.config.get("hide_from_capture", False) and self.license.is_pro)

    def apply_capture_privacy(self, window=None):
        """
        Áp tàng hình (hoặc bỏ) cho đồng hồ + các cửa sổ nổi đi kèm (bong bóng thoại, popup YouTube).
        window: chỉ áp cho 1 cửa sổ vừa tạo. Trả về True nếu đồng hồ chính áp được.
        """
        enable = self.capture_privacy_active()
        if window is not None:
            if enable:
                set_hidden_from_capture(window, True)
            return True
        ok = set_hidden_from_capture(self.root, enable) if (enable or supports_hide_from_capture()) else True
        for extra in (getattr(self, "_mascot_bubble", None), getattr(getattr(self, "youtube", None), "win", None)):
            try:
                if extra is not None and extra.winfo_exists():
                    set_hidden_from_capture(extra, enable)
            except Exception:
                pass
        return ok

    # ---------------- Chạy nền: đếm giờ dùng app, sổ giờ đến / về, heo đất, huy hiệu ----------------
    def _is_paid_moment(self, now=None):
        """Lúc này có đang trong giờ được trả lương không (giờ làm trừ nghỉ trưa, hoặc đang tăng ca)."""
        now = now or datetime.now()
        wd = self.config.get("work_departure", {})
        try:
            dep, _ = self.get_today_departure_info(now)
        except Exception:
            dep = wd.get("mon_fri_time", "17:45")
        ot_active = bool((self._cached_salary_info or {}).get("ot_active"))
        return is_paid_moment(now, wd.get("start_time", "08:30"), dep, wd.get("lunch_start", "12:00"),
                              wd.get("lunch_end", "13:15"), workday=is_scheduled_workday(now, self.config),
                              ot_active=ot_active)

    def _today_schedule(self, now):
        """(giờ vào làm, giờ tan làm "HH:MM", hôm nay có phải ngày làm) — ghi kèm sổ giờ đến / về."""
        wd = self.config.get("work_departure", {})
        try:
            dep, _ = self.get_today_departure_info(now)
        except Exception:
            dep = wd.get("mon_fri_time", "17:45")
        return wd.get("start_time", "08:30"), str(dep)[:5], is_scheduled_workday(now, self.config)

    def _tick_background_features(self, now):
        try:
            self.usage.tick(now, lambda: self._is_paid_moment(now))
            alert = self.usage.pop_slack_alert()
            if alert:
                self._show_slack_alert(*alert)
        except Exception:
            log_exception_throttled(source="UsageTracker")
        try:
            self.journal.tick(now, lambda: self._today_schedule(now))
        except Exception:
            log_exception_throttled(source="JournalTracker")
        if time.monotonic() >= self._next_badge_check:
            self._next_badge_check = time.monotonic() + 600   # 10 phút xét 1 lần
            self.check_badges()

    def _show_slack_alert(self, label, seconds):
        """Mèo nhắc "lướt quá đà": có lương (và không bật Che số tiền) thì nói luôn số tiền đã "bay"."""
        sal = self.config.get("salary", {})
        rate = (self._cached_salary_info or {}).get("minute_rate")
        money = money_for(seconds, rate) if sal.get("enabled", False) and not sal.get("hidden", False) else None
        fmt = {"label": label, "time": fmt_duration(seconds)}
        if money:
            text = random.choice(USAGE_TEXTS["slack_alert_money"]).format(money=fmt_money(money), **fmt)
        else:
            text = random.choice(USAGE_TEXTS["slack_alert_time"]).format(**fmt)
        self.show_mascot_speech_bubble(text, duration_ms=7000)

    def check_badges(self):
        """Xét huy hiệu mới (Hồ sơ công sở) → lưu + bong bóng chúc mừng. Bản miễn phí cũng mở được, chỉ là
        xem bộ sưu tập cần Pro."""
        try:
            new = unlock_new_badges(self.config, self.journal.journal, self.usage.store)
        except Exception:
            log_exception_throttled(source="Badges")
            return
        if not new:
            return
        self.save_config()
        key = "badge_toast" if self.license.is_pro else "badge_toast_free"
        self.show_mascot_speech_bubble(PROFILE_TEXTS[key].format(name=BADGE_NAMES[new[-1]]))

    # ---------------- Heo đất mục tiêu trên đồng hồ ----------------
    def active_goals(self):
        """Mục tiêu chưa đầy heo (bản miễn phí chỉ dùng mục tiêu đầu tiên)."""
        goals = [g for g in get_goals(self.config) if not g["done"]]
        return goals if self.license.is_pro else goals[:1]

    def goal_progress_of(self, goal, now=None):
        now = now or datetime.now()
        return self.goal_progress.progress(goal, now.date(), self._cached_salary_info)

    def _goal_bar_wanted(self):
        sal = self.config.get("salary", {})
        return bool(sal.get("enabled", False) and goals_settings(self.config).get("show_on_clock", True)
                    and not self.config.get("mini_mode", False) and self.active_goals())

    def _update_goal_bar(self, now):
        """Gọi mỗi giây (cùng lúc với dòng lương): đánh dấu mục tiêu vừa đầy heo, vẽ lại thanh tiến độ."""
        self._check_goals_done(now)
        if not self._goal_bar_wanted():
            if self.goal_bar.winfo_manager():
                self.goal_bar.pack_forget()
                self._goal_bar_sig = None
                self.adjust_size_and_position(initial=False)
            return
        goals = self.active_goals()
        goal = goals[int(time.time() // 8) % len(goals)]   # Pro nhiều mục tiêu → xoay vòng 8 giây / cái
        pct = int(self.goal_progress_of(goal, now)["fraction"] * 100)
        sig = (goal["name"], pct, theme.is_dark())
        if sig != self._goal_bar_sig:
            self._goal_bar_sig = sig
            self._draw_goal_bar(goal["name"], pct)
        if not self.goal_bar.winfo_manager():
            self._pack_goal_bar()
            self.adjust_size_and_position(initial=False)

    def _pack_goal_bar(self):
        """Đặt thanh heo đất ngay dưới dòng lương cuối cùng đang hiện (không có thì cuối đồng hồ)."""
        anchor = next((w for w in (self.salary_month_label, self.salary_daily_label) if w.winfo_manager()), None)
        if anchor is not None:
            self.goal_bar.pack(anchor="center", pady=(2, 0), after=anchor)
        else:
            self.goal_bar.pack(anchor="center", pady=(2, 0))

    def _draw_goal_bar(self, name, pct):
        """Vẽ "Heo đất  iPhone ▬▬▬▬──── 37%" lên Canvas nhỏ (không dùng ký tự khối — font nào cũng đẹp)."""
        p = theme.palette()
        c = self.goal_bar
        c.delete("all")
        f_name = theme.font(self.root, 9)
        f_pct = theme.font(self.root, 9, "bold")
        name = name if len(name) <= 22 else name[:21] + "…"
        bar_w, gap, h = 90, 8, 18
        w_name = text_width(self.root, f_name, name)
        w_pct = text_width(self.root, f_pct, "100%")
        total = w_name + gap + bar_w + gap + w_pct
        c.configure(width=total, height=h, bg=p["surface"])
        mid = h // 2
        c.create_text(0, mid, text=name, anchor="w", font=f_name, fill=p["text2"])
        x0 = w_name + gap
        c.create_line(x0 + 3, mid, x0 + bar_w - 3, mid, width=6, capstyle="round", fill=p["border"])
        if pct > 0:
            fill_to = x0 + 3 + (bar_w - 6) * min(100, pct) / 100.0
            c.create_line(x0 + 3, mid, max(x0 + 3.5, fill_to), mid, width=6, capstyle="round", fill=p["accent"])
        c.create_text(total, mid, text=f"{pct}%", anchor="e", font=f_pct, fill=p["accent"])

    def _check_goals_done(self, now):
        """Mục tiêu vừa đủ tiền → ghi ngày đầy heo, chúc mừng, xét huy hiệu "Heo đầy bụng"."""
        if not self.config.get("salary", {}).get("enabled", False):
            return
        goals = get_goals(self.config)
        changed = []
        for g in goals:
            if not g["done"] and self.goal_progress_of(g, now)["fraction"] >= 1.0:
                g["done"] = now.date().isoformat()
                changed.append(g)
        if not changed:
            return
        save_goals(self.config, goals)
        self.save_config()
        self.show_mascot_speech_bubble(GOALS_TEXTS["done_toast"].format(name=changed[0]["name"]))
        self._next_badge_check = 0

    def check_for_updates(self, interactive=False):
        """Kiểm tra bản cập nhật mới từ GitHub Releases (chỉ tự động chạy ngầm 1 lần/ngày khi khởi động)"""
        if is_msix_packaged():
            # Bản Microsoft Store: Store tự cập nhật, không tải bộ cài từ GitHub
            if interactive:
                self._safe_messagebox("showinfo", STORE_TEXTS["update_title"], STORE_TEXTS["update_body"])
            return
        today_str = datetime.now().strftime("%Y-%m-%d")
        if not interactive:
            # Nếu là tự động kiểm tra ngầm, chỉ thực hiện nếu hôm nay chưa kiểm tra
            last_checked = self.config.get("last_update_check_date", "")
            if last_checked == today_str:
                return

        # Đang kiểm tra dở (bấm 2 lần / lượt tự kiểm tra lúc khởi động chưa xong)
        if getattr(self, "_update_check_running", False):
            if interactive:
                dlg = getattr(self, "_update_progress_dialog", None)
                try:
                    if dlg is not None and dlg.winfo_exists():
                        dlg.lift()
                        return
                except Exception:
                    pass
                self._safe_messagebox(
                    "showinfo", "Kiểm tra cập nhật",
                    "App đang kiểm tra cập nhật ở nền, chờ chút rồi thử lại nha (・ω・)ノ",
                )
            return
        self._update_check_running = True

        # Bấm tay → hiện cửa sổ tiến trình cho người dùng biết đang làm gì (tự kiểm tra ngầm thì không)
        progress = UpdateProgressDialog(self) if interactive else None
        self._update_progress_dialog = progress
        if progress is not None:
            self._bind_dialog_restore(progress, stack=False)

        # Chạy song song 2 việc: kiểm tra bản app mới + cập nhật yt-dlp. Đủ cả 2 kết quả mới báo 1 lần.
        results = {}

        def _finish():
            if "app" not in results or "ytdlp" not in results:
                return
            self._update_check_running = False
            if progress is not None:
                progress.close()
            self._update_progress_dialog = None
            has_update, update_info, err = results["app"]
            yt_note = self._ytdlp_result_text(results["ytdlp"])
            if not err:
                self.config["last_update_check_date"] = today_str
                self.save_config()

            if has_update and update_info:
                if hasattr(self, "_update_dialog") and self._update_dialog:
                    try:
                        if self._update_dialog.winfo_exists():
                            self._show_tracked_dialog(self._update_dialog)
                            return
                    except Exception:
                        pass
                auto = self.start_self_update if UpdateInstaller.can_self_update(update_info) else None
                self._update_dialog = UpdateNotificationDialog(
                    self, update_info, extra_note=yt_note, on_auto_update=auto,
                )
                self._bind_dialog_restore(self._update_dialog, stack=False)
                self.root.after(80, self.ensure_window_visible)
            elif interactive:
                if err:
                    app_line = f"Ứng dụng: không thể kết nối đến máy chủ GitHub:\n{err}"
                else:
                    app_line = f"Ứng dụng: bạn đang dùng phiên bản mới nhất ({APP_VERSION}) rồi nha! (づ｡◕‿‿◕｡)づ"
                yt_failed = bool(results["ytdlp"].get("error"))
                self._safe_messagebox(
                    "showwarning" if (err or yt_failed) else "showinfo",
                    "Kiểm tra cập nhật",
                    f"{app_line}\n\n{yt_note}" if yt_note else app_line,
                )

        def _on_app_result(has_update, update_info, err):
            results["app"] = (has_update, update_info, err)
            if progress is not None:
                if err:
                    progress.set_app_status("Ứng dụng: không kết nối được GitHub", done=True)
                elif has_update:
                    latest = (update_info or {}).get("latest_version", "")
                    progress.set_app_status(f"Ứng dụng: có bản mới {latest}!", done=True)
                else:
                    progress.set_app_status(f"Ứng dụng: đang là bản mới nhất ({APP_VERSION})", done=True)
            _finish()

        def _on_ytdlp_progress(text):
            if progress is not None:
                done = text.endswith("✓")
                progress.set_ytdlp_status(f"yt-dlp: {text.rstrip(' ✓')}", done=done)

        def _on_ytdlp_result(res):
            results["ytdlp"] = res or {}
            if progress is not None:
                progress.set_ytdlp_status("yt-dlp: xong", done=True)
            _finish()

        started = self.ytdlp_updater.update_async(
            callback=_on_ytdlp_result,
            dispatcher=lambda fn: self.root.after(0, fn),
            on_progress=_on_ytdlp_progress,
        )
        if not started:
            results["ytdlp"] = {"skipped": True}   # đang cập nhật dở từ lượt trước

        def _watchdog():
            # Phòng 1 trong 2 kết quả không bao giờ về → đừng treo cửa sổ / khóa lượt kiểm tra sau
            if "app" in results and "ytdlp" in results:
                return
            results.setdefault("app", (False, None, "Hết thời gian chờ phản hồi từ GitHub"))
            results.setdefault("ytdlp", {"error": "Hết thời gian chờ cập nhật"})
            _finish()
        self.root.after(5 * 60 * 1000, _watchdog)

        self.update_mgr.check_for_updates(
            callback=_on_app_result,
            dispatcher=lambda fn: self.root.after(0, fn),
        )

    def start_self_update(self, update_info):
        """Bấm "Cập nhật ngay": mở cửa sổ tải + xác minh bộ cài (bản cài bằng Setup từ GitHub)."""
        dlg = getattr(self, "_update_install_dialog", None)
        try:
            if dlg is not None and dlg.winfo_exists():
                self._show_tracked_dialog(dlg)
                return
        except Exception:
            pass
        if getattr(self, "update_installer", None) is None:
            self.update_installer = UpdateInstaller()
        self._update_install_dialog = UpdateInstallDialog(
            self, update_info, self.update_installer, on_install=self.install_update_and_quit,
        )
        self._bind_dialog_restore(self._update_install_dialog, stack=False)

    def install_update_and_quit(self, setup_path):
        """Chạy bộ cài đã xác minh (im lặng, cài xong tự mở lại app) rồi thoát để nhường file exe."""
        if not UpdateInstaller.launch_installer(setup_path):
            self._safe_messagebox("showerror", UPDATE_TEXTS["dlg_title"], UPDATE_TEXTS["launch_failed"])
            UpdateManager.open_release_page()
            return
        self.quit_app()

    @staticmethod
    def _ytdlp_result_text(res):
        """Một dòng tóm tắt kết quả cập nhật yt-dlp để ghép vào thông báo."""
        res = res or {}
        if res.get("skipped"):
            return "yt-dlp (trình lấy video YouTube): đang cập nhật ở nền, thử lại sau ít phút."
        if res.get("updated"):
            return f"yt-dlp (trình lấy video YouTube): đã cập nhật {res.get('before')} → {res.get('after')} ✓"
        if res.get("ok"):
            return f"yt-dlp (trình lấy video YouTube): đang là bản mới nhất ({res.get('after')})."
        if res.get("error"):
            return f"yt-dlp (trình lấy video YouTube): chưa cập nhật được (｡•́︿•̀｡)\n{res.get('error')}"
        return ""

    def toggle_autohide(self):
        new_val = not self.config.get("auto_hide", False)
        self.config["auto_hide"] = new_val

        # Loại trừ tương hỗ: Nếu bật Tự làm mờ thì bắt buộc tắt Xuyên chuột
        if new_val and self.config.get("click_through", False):
            self.config["click_through"] = False
            self.apply_click_through(False)

        self.save_config()
        # Hủy timer cũ + ép áp dụng sau khi menu đóng (reset flag kẹt)
        self._cancel_autohide_timer()
        self.root.after(200, lambda v=new_val: self._apply_autohide_after_toggle(v))

    def _apply_autohide_after_toggle(self, enabled):
        """Sau bật/tắt từ menu: clear flag kẹt rồi sync alpha đúng trạng thái."""
        self._heal_menu_open_flag(force_clear=True)
        if not enabled or not self.config.get("auto_hide", False):
            self._sync_autohide_alpha(force_full=True)
        else:
            self._sync_autohide_alpha(force_full=False)

    def _cancel_autohide_timer(self):
        pending = getattr(self, "_autohide_after", None)
        if pending:
            try:
                self.root.after_cancel(pending)
            except Exception:
                pass
        self._autohide_after = None

    def _heal_menu_open_flag(self, force_clear=False):
        """
        Sửa _is_menu_open bị kẹt True (Unmap menu đôi khi không chạy sau vài lần bật/tắt).
        Khi flag kẹt, auto-hide ngừng dim mãi.
        """
        if force_clear:
            self._is_menu_open = False
            self._current_menu = None
            return
        if not getattr(self, "_is_menu_open", False):
            return
        menu = getattr(self, "_current_menu", None)
        alive = False
        if menu is not None:
            try:
                alive = bool(menu.winfo_exists()) and bool(menu.winfo_ismapped())
            except Exception:
                alive = False
        if not alive:
            # Menu chuột phải trên Windows là menu gốc của hệ điều hành: đang hiện mà Tk vẫn báo
            # "không mapped" → trước đây cờ bị gỡ giữa chừng, đồng hồ ép topmost đè lên menu.
            try:
                alive = is_popup_menu_open()
            except Exception:
                alive = False
        if not alive:
            self._is_menu_open = False
            self._current_menu = None

    def _full_opacity(self):
        try:
            op = float(self.config.get("opacity", 0.90))
        except Exception:
            op = 0.90
        return max(0.15, min(1.0, op))

    def _dimmed_opacity(self):
        """Mờ rõ khi rời chuột, vẫn đủ nhìn (~40% sàn)."""
        full = self._full_opacity()
        return max(0.40, full * 0.40)

    def force_show_clock(self):
        """
        Bắt đồng hồ hiện lại bằng mọi giá (người dùng mở app lần nữa vì "không thấy đồng hồ đâu"):
        gỡ hết các cờ tàng hình (video, bảng đang mở, menu kẹt), cất popup video, trả độ đậm & topmost.
        Các bảng đang mở vẫn giữ nguyên; mở / đóng bảng tiếp thì việc tạm ẩn đồng hồ chạy lại như thường.
        """
        if getattr(self, "_is_closing", False):
            return
        try:
            yt = getattr(self, "youtube", None)
            if yt is not None and getattr(yt, "shown", False):
                yt._hide()
        except Exception:
            pass
        self._hidden_for_video = False
        self._hidden_for_dialog = False
        self._heal_menu_open_flag(force_clear=True)
        try:
            if self.root.state() != "normal":
                self.root.deiconify()
        except Exception:
            pass
        self._set_window_alpha(self._full_opacity())
        self.ensure_window_visible(restore_alpha=True)
        try:
            force_topmost(self.root)
        except Exception:
            pass

    def hide_clock_for_video(self):
        """Video YouTube đang hiện → đồng hồ tàng hình hẳn (tránh hai lớp chồng nhau gây nhiễu)."""
        self._hidden_for_video = True
        self._set_window_alpha(0.0)

    def restore_clock_after_video(self):
        """Video ẩn đi → trả đồng hồ về độ trong suốt bình thường (theo auto-hide nếu bật)."""
        if not getattr(self, "_hidden_for_video", False):
            return
        self._hidden_for_video = False
        self._sync_autohide_alpha()
        try:
            self.root.attributes("-topmost", True)
        except Exception:
            pass
        self._raise_dialogs_above_clock()

    def _raise_dialogs_above_clock(self):
        """
        Đưa các cửa sổ con topmost đang hiện (Bảng điều khiển, hộp thoại...) lên TRÊN đồng hồ.
        Windows xếp các cửa sổ topmost theo thứ tự ai gọi sau thì nằm trên, nên mỗi lần đồng hồ
        tự ép topmost là nó đè lên hộp thoại → phải kéo hộp thoại lên lại.
        Dùng `wm stackorder` (dưới → trên) để giữ nguyên thứ tự giữa các hộp thoại với nhau;
        SWP_NOACTIVATE nên không cướp focus bàn phím.
        """
        try:
            # splitlist trả về Tcl object (không phải str) → ép str để so sánh / nametowidget được
            names = [str(n) for n in self.root.tk.splitlist(self.root.tk.call("wm", "stackorder", "."))]
        except Exception:
            return
        for name in names:
            if name == ".":
                continue
            try:
                win = self.root.nametowidget(name)
                if win.winfo_viewable() and bool(int(win.attributes("-topmost"))):
                    raise_topmost_noactivate(win)
            except Exception:
                pass

    def _set_window_alpha(self, alpha):
        try:
            if getattr(self, "_hidden_for_video", False) or getattr(self, "_hidden_for_dialog", False):
                # Đang xem video / đang mở bảng: mọi nơi muốn chỉnh alpha (auto-hide, đổi opacity...) đều giữ tàng hình
                a = 0.0
            else:
                a = max(0.15, min(1.0, float(alpha)))
            # Tránh gọi attributes lặp vô ích (giảm giật); vẫn ép khi lệch
            try:
                cur = float(self.root.attributes("-alpha"))
                if abs(cur - a) < 0.02:
                    return
            except Exception:
                pass
            self.root.attributes("-alpha", a)
        except Exception:
            pass

    def _pointer_over_clock(self):
        """Chuột còn nằm trong khung đồng hồ hay đã ra ngoài hẳn."""
        try:
            px, py = self.root.winfo_pointerxy()
            rx, ry = self.root.winfo_rootx(), self.root.winfo_rooty()
            rw, rh = self.root.winfo_width(), self.root.winfo_height()
            return rw > 1 and rh > 1 and rx <= px < rx + rw and ry <= py < ry + rh
        except Exception:
            return False

    def _sync_autohide_alpha(self, force_full=False):
        """Đặt alpha theo vị trí chuột. force_full dùng khi tắt tính năng."""
        self._autohide_after = None
        self._heal_menu_open_flag()
        if force_full or not self.config.get("auto_hide", False):
            self._set_window_alpha(self._full_opacity())
            return
        if getattr(self, "_is_menu_open", False):
            return
        try:
            if self._pointer_over_clock():
                self._set_window_alpha(self._full_opacity())
            else:
                self._set_window_alpha(self._dimmed_opacity())
        except Exception:
            pass

    def on_mouse_enter(self, event):
        if not self.config.get("auto_hide", False):
            return
        self._heal_menu_open_flag()
        if getattr(self, "_is_menu_open", False):
            return
        self._cancel_autohide_timer()
        self._set_window_alpha(self._full_opacity())

    def on_mouse_leave(self, event):
        # Enter/Leave KHÔNG bubble — bind từng widget.
        # Hoãn rồi đo pointer: chỉ dim khi chuột đã ra ngoài cả khung đồng hồ.
        if not self.config.get("auto_hide", False):
            return
        self._heal_menu_open_flag()
        if getattr(self, "_is_menu_open", False):
            return
        self._cancel_autohide_timer()
        self._autohide_after = self.root.after(60, self._sync_autohide_alpha)

    def toggle_mini_mode(self):
        self.config["mini_mode"] = not self.config.get("mini_mode", False)
        self.apply_mini_mode()
        self.save_config()

    def toggle_dynamic_color(self):
        self.config["dynamic_time_color"] = not self.config.get("dynamic_time_color", True)
        self.save_config()

    def apply_mini_mode(self):
        is_mini = self.config.get("mini_mode", False)
        if is_mini:
            self.sub_label.pack_forget()
            self.date_label.pack_forget()
            self.quote_label.pack_forget()
            if hasattr(self, "pomo_ctrl_frame"):
                self.pomo_ctrl_frame.pack_forget()
            self.salary_daily_label.pack_forget()
            self.salary_month_label.pack_forget()
            self.goal_bar.pack_forget()
            if hasattr(self, "ot_btn"):
                self.ot_btn.pack_forget()
            self.task_label.pack_forget()
            self.sys_info_label.pack_forget()
            self.weather_label.pack_forget()
            self.sound_status_label.pack_forget()
            if hasattr(self, "mascot_label"):
                self.mascot_label.pack_forget()
            self.frame.configure(padx=10, pady=2)
        else:
            self.frame.configure(padx=16, pady=4)
            self.update_mascot_visibility()
            if self.config.get("show_sublabel", True):
                self.sub_label.pack(anchor="center", pady=(0, 1), before=self.main_row)
            if self.config.get("show_date", True) and self.current_mode == "clock":
                self.date_label.pack(anchor="center", pady=(1, 0))
            if self.config.get("show_quote", True):
                self.quote_label.pack(anchor="center", pady=(2, 0))
            self.update_pomo_ctrl_visibility()
            self.update_extra_info_visibility()

        self.adjust_size_and_position(initial=False)

    def _build_ui(self):
        """Dựng các thành phần của đồng hồ nổi. Màu & font gán ở apply_clock_theme() (đổi sáng/tối là tô lại)."""
        self.frame = tk.Frame(self.root, padx=18, pady=6, highlightthickness=0)
        self.frame.pack(fill="both", expand=True)

        self.sub_label = tk.Label(self.frame, text="")
        if self.config.get("show_sublabel", True) and not self.config.get("mini_mode", False):
            self.sub_label.pack(anchor="center", pady=(2, 0))

        self.main_row = tk.Frame(self.frame)
        self.main_row.pack(anchor="center")

        self.mascot_label = tk.Label(self.main_row, cursor="hand2")
        if self.config.get("show_mascot", True) and not self.config.get("mini_mode", False):
            self.mascot_label.pack(side="left", padx=(0, 6))

        # Số giờ: chữ số rộng đều → không rung mỗi giây dù font Be Vietnam Pro có số tỉ lệ
        self.time_label = TabularText(self.main_row, text="00:00:00", font=self._time_font())
        self.time_label.pack(side="left")

        # Cập nhật sprite ban đầu cho bé mèo
        self.update_mascot_sprite(force=True)

        # Thanh điều khiển Pomodoro (chỉ hiện ở chế độ Pomodoro)
        self.pomo_ctrl_frame = tk.Frame(self.frame)
        self.btn_pomo_toggle = RoundedButton(self.pomo_ctrl_frame, "Bắt đầu", command=self.toggle_pomodoro,
                                             variant="primary", height=26, font_size=9, radius=8)
        self.btn_pomo_toggle.pack(side="left", padx=2)
        self.btn_pomo_reset = RoundedButton(self.pomo_ctrl_frame, "Đặt lại", command=self.reset_pomodoro,
                                            variant="secondary", height=26, font_size=9, radius=8)
        self.btn_pomo_reset.pack(side="left", padx=2)
        self.btn_pomo_skip = RoundedButton(self.pomo_ctrl_frame, "Bỏ qua", command=self.skip_pomodoro_stage,
                                           variant="secondary", height=26, font_size=9, radius=8)
        self.btn_pomo_skip.pack(side="left", padx=2)
        if self.current_mode == "pomodoro" and not self.config.get("mini_mode", False):
            self.pomo_ctrl_frame.pack(anchor="center", pady=(4, 2))

        self.date_label = tk.Label(self.frame, text="")
        # Dòng ngày tháng chỉ có chữ ở chế độ Đồng hồ — mở app ở chế độ khác (đếm ngược tan làm...)
        # mà vẫn pack thì nó thành 1 dòng trống, đẩy câu động viên ra xa giờ
        if (self.config.get("show_date", True) and not self.config.get("mini_mode", False)
                and self.current_mode == "clock"):
            self.date_label.pack(anchor="center", pady=(0, 2))

        self.quote_label = tk.Label(self.frame, text=self.current_quote, cursor="hand2")
        if self.config.get("show_quote", True) and not self.config.get("mini_mode", False):
            self.quote_label.pack(anchor="center", pady=(2, 0))

        self.salary_daily_label = tk.Label(self.frame, text="", cursor="hand2")
        self.salary_month_label = tk.Label(self.frame, text="", cursor="hand2")
        # Heo đất mục tiêu: "iPhone ▬▬▬── 37%" ngay dưới dòng lương (vẽ ở _draw_goal_bar)
        self.goal_bar = tk.Canvas(self.frame, height=18, width=1, highlightthickness=0, bd=0, cursor="hand2")
        # Nút bắt đầu / đang tăng ca (chỉ hiện sau tan làm)
        self.ot_btn = tk.Label(self.frame, text="Bắt đầu tăng ca", cursor="hand2")
        self.task_label = tk.Label(self.frame, text="")
        self.sys_info_label = tk.Label(self.frame, text="")
        self.weather_label = tk.Label(self.frame, text="")
        self.sound_status_label = tk.Label(self.frame, text="")

        self.apply_clock_theme()
        self.update_extra_info_visibility()

    def _time_font(self):
        return theme.font(self.root, int(self.config.get("font_size", 20)) + 4, "bold", "display")

    def _clock_text_color(self):
        """Màu số giờ khi không dùng màu động: màu người dùng tự chọn, không thì màu chữ của giao diện."""
        return self.config.get("clock_text_color") or theme.palette()["text"]

    def apply_clock_theme(self):
        """Tô màu + font toàn bộ đồng hồ theo giao diện Sáng / Tối hiện tại."""
        p = theme.palette()
        f = lambda size, weight="normal": theme.font(self.root, size, weight)
        bg = p["surface"]
        self.root.configure(bg=bg)
        self.frame.configure(bg=bg)
        self.main_row.configure(bg=bg)
        self.pomo_ctrl_frame.configure(bg=bg)
        self.mascot_label.configure(bg=bg)
        self.time_label.configure(bg=bg, fg=self._clock_text_color(), font=self._time_font())
        roles = (
            (self.sub_label, 9, "bold", "text3"),
            (self.date_label, 9, "normal", "text3"),
            (self.quote_label, 9, "normal", "text2"),
            (self.salary_daily_label, 10, "bold", "success"),
            (self.salary_month_label, 10, "normal", "text"),
            (self.ot_btn, 9, "bold", "warn"),
            (self.task_label, 10, "bold", "accent"),
            (self.sys_info_label, 9, "normal", "text3"),
            (self.weather_label, 9, "normal", "text2"),
            (self.sound_status_label, 9, "normal", "text2"),
        )
        for w, size, weight, color in roles:
            w.configure(bg=bg, fg=p[color], font=f(size, weight))
        self.goal_bar.configure(bg=bg)
        self._goal_bar_sig = None   # vẽ lại thanh heo đất theo màu mới ở giây kế tiếp
        for btn in (self.btn_pomo_toggle, self.btn_pomo_reset, self.btn_pomo_skip):
            btn.restyle(bg=bg)
        self._apply_window_corners()

    def _apply_window_corners(self):
        """Bo góc + viền mảnh cho viên đồng hồ (DWM Windows 11; Windows 10 giữ góc vuông)."""
        try:
            import ctypes
            from ctypes import wintypes
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id()) or self.root.winfo_id()
            pref = ctypes.c_int(2)  # DWMWCP_ROUND
            ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 33, ctypes.byref(pref), 4)
            # Màu viền DWM theo giao diện (COLORREF = 0x00BBGGRR)
            hexcol = theme.palette()["border_strong" if theme.is_dark() else "border"].lstrip("#")
            r, g, b = int(hexcol[0:2], 16), int(hexcol[2:4], 16), int(hexcol[4:6], 16)
            border = ctypes.c_uint(r | (g << 8) | (b << 16))
            ctypes.windll.dwmapi.DwmSetWindowAttribute(wintypes.HWND(hwnd), 34, ctypes.byref(border), 4)  # DWMWA_BORDER_COLOR
        except Exception:
            pass

    def _on_theme_changed(self):
        """Đổi Sáng / Tối: tô lại đồng hồ (các hộp thoại tự vẽ lại theo theme)."""
        try:
            self.apply_clock_theme()
            self._update_pomo_ctrl_ui()
            self._last_sec_rendered = None
            self.adjust_size_and_position(initial=False)
        except Exception:
            log_exception_throttled(source="ThemeChange")

    def update_date_visibility(self):
        if self.config.get("mini_mode", False):
            self.date_label.pack_forget()
            return
        if self.config.get("show_date", True) and self.current_mode == "clock":
            if self.quote_label.winfo_manager():
                self.date_label.pack(anchor="center", pady=(1, 0), before=self.quote_label)
            elif self.salary_daily_label.winfo_manager():
                self.date_label.pack(anchor="center", pady=(1, 0), before=self.salary_daily_label)
            elif self.task_label.winfo_manager():
                self.date_label.pack(anchor="center", pady=(1, 0), before=self.task_label)
            elif self.sys_info_label.winfo_manager():
                self.date_label.pack(anchor="center", pady=(1, 0), before=self.sys_info_label)
            elif self.weather_label.winfo_manager():
                self.date_label.pack(anchor="center", pady=(1, 0), before=self.weather_label)
            elif self.sound_status_label.winfo_manager():
                self.date_label.pack(anchor="center", pady=(1, 0), before=self.sound_status_label)
            elif hasattr(self, "pomo_ctrl_frame") and self.pomo_ctrl_frame.winfo_manager():
                self.date_label.pack(anchor="center", pady=(1, 0), after=self.pomo_ctrl_frame)
            else:
                self.date_label.pack(anchor="center", pady=(1, 0), after=self.main_row)
        else:
            self.date_label.pack_forget()

    def update_quote_visibility(self):
        if self.config.get("mini_mode", False):
            self.quote_label.pack_forget()
            return
        if self.config.get("show_quote", True):
            if self.salary_daily_label.winfo_manager():
                self.quote_label.pack(anchor="center", pady=(2, 0), before=self.salary_daily_label)
            elif self.task_label.winfo_manager():
                self.quote_label.pack(anchor="center", pady=(2, 0), before=self.task_label)
            elif self.sys_info_label.winfo_manager():
                self.quote_label.pack(anchor="center", pady=(2, 0), before=self.sys_info_label)
            elif self.weather_label.winfo_manager():
                self.quote_label.pack(anchor="center", pady=(2, 0), before=self.weather_label)
            elif self.sound_status_label.winfo_manager():
                self.quote_label.pack(anchor="center", pady=(2, 0), before=self.sound_status_label)
            elif self.date_label.winfo_manager():
                self.quote_label.pack(anchor="center", pady=(2, 0), after=self.date_label)
            elif hasattr(self, "pomo_ctrl_frame") and self.pomo_ctrl_frame.winfo_manager():
                self.quote_label.pack(anchor="center", pady=(2, 0), after=self.pomo_ctrl_frame)
            else:
                self.quote_label.pack(anchor="center", pady=(2, 0), after=self.main_row)
        else:
            self.quote_label.pack_forget()

    def update_sublabel_visibility(self):
        if self.config.get("mini_mode", False):
            self.sub_label.pack_forget()
            return
        if self.config.get("show_sublabel", True):
            self.sub_label.pack(anchor="center", pady=(0, 1), before=self.main_row)
        else:
            self.sub_label.pack_forget()

    def update_pomo_ctrl_visibility(self):
        if not hasattr(self, "pomo_ctrl_frame"):
            return
        if self.config.get("mini_mode", False) or self.current_mode != "pomodoro":
            self.pomo_ctrl_frame.pack_forget()
        else:
            if self.date_label.winfo_manager():
                self.pomo_ctrl_frame.pack(anchor="center", pady=(2, 2), before=self.date_label)
            elif self.quote_label.winfo_manager():
                self.pomo_ctrl_frame.pack(anchor="center", pady=(2, 2), before=self.quote_label)
            else:
                self.pomo_ctrl_frame.pack(anchor="center", pady=(2, 2), after=self.main_row)
            self._update_pomo_ctrl_ui()

    def toggle_focus_sound(self):
        st = self.config.get("focus_sound", {}).get("sound_type", "rain")
        self.focus_sound_mgr.toggle(
            sound_type=st,
            callback=lambda ok, msg: self.root.after(0, self.update_extra_info_visibility)
        )
        self.update_extra_info_visibility()

    def select_and_play_sound(self, sound_type):
        self.config.setdefault("focus_sound", {})["sound_type"] = sound_type
        self.config["focus_sound"]["enabled"] = True
        self.save_config()
        self.focus_sound_mgr.play(
            sound_type=sound_type,
            callback=lambda ok, msg: self.root.after(0, self.update_extra_info_visibility)
        )
        self.update_extra_info_visibility()

    def refresh_weather(self):
        self.weather_mgr.fetch_weather(
            callback=lambda txt, data: self.update_extra_info_visibility(),
            dispatcher=lambda fn: self.root.after(0, fn)
        )

    def update_extra_info_visibility(self):
        if self.config.get("mini_mode", False):
            self.salary_daily_label.pack_forget()
            self.salary_month_label.pack_forget()
            self.goal_bar.pack_forget()
            self.ot_btn.pack_forget()
            self.task_label.pack_forget()
            self.sys_info_label.pack_forget()
            self.weather_label.pack_forget()
            self.sound_status_label.pack_forget()
            return

        sal_cfg = self.config.get("salary", {})
        sal_on = sal_cfg.get("enabled", False)
        if sal_on and sal_cfg.get("show_daily", True):
            self.salary_daily_label.pack(anchor="center", pady=(2, 0))
        else:
            self.salary_daily_label.pack_forget()

        if sal_on and sal_cfg.get("show_monthly", True):
            self.salary_month_label.pack(anchor="center", pady=(1, 0))
        else:
            self.salary_month_label.pack_forget()
        # Dòng lương vừa được xếp lại (có thể xuống cuối) → đặt lại thanh heo đất ngay dưới dòng lương
        self.goal_bar.pack_forget()
        if self._goal_bar_wanted() and self._goal_bar_sig is not None:
            self._pack_goal_bar()

        self._update_ot_button_visibility()

        if self.config.get("focus_task", {}).get("enabled", False) and self.config.get("focus_task", {}).get("text", ""):
            self.task_label.pack(anchor="center", pady=(2, 0))
        else:
            self.task_label.pack_forget()

        if self.config.get("show_sys_monitor", False):
            self.sys_info_label.pack(anchor="center", pady=(1, 0))
        else:
            self.sys_info_label.pack_forget()

        if self.config.get("weather", {}).get("enabled", True) and self.weather_mgr.current_weather_str:
            self.weather_label.configure(text=self.weather_mgr.current_weather_str)
            self.weather_label.pack(anchor="center", pady=(1, 0))
        else:
            self.weather_label.pack_forget()

        if self.focus_sound_mgr.is_playing:
            snd_info = self.focus_sound_mgr.SOUND_TYPES.get(self.focus_sound_mgr.current_sound, {})
            title_txt = self.focus_sound_mgr.current_title or snd_info.get("name", "Âm thanh tập trung")
            # Cắt ngắn nếu tiêu đề quá dài
            if len(title_txt) > 28:
                title_txt = title_txt[:25] + "..."
            self.sound_status_label.configure(text=f"Đang phát: {title_txt}")
            self.sound_status_label.pack(anchor="center", pady=(1, 0))
        else:
            self.sound_status_label.pack_forget()

        self.adjust_size_and_position(initial=False)

    def setup_bindings(self):
        # Chỉ bind lên các widget giao diện bên trong, KHÔNG bind self.root để tránh Tkinter bubble nhân đôi sự kiện chuột
        widgets = [self.frame, self.main_row, self.time_label, self.sub_label, self.date_label,
                   self.task_label,
                   self.sys_info_label, self.weather_label, self.sound_status_label]
        if hasattr(self, "pomo_ctrl_frame"):
            widgets.append(self.pomo_ctrl_frame)

        for w in widgets:
            w.bind("<ButtonPress-1>", self.start_drag)
            w.bind("<B1-Motion>", self.do_drag)
            w.bind("<ButtonRelease-1>", self.stop_drag)
            w.bind("<Button-3>", self.show_context_menu)
            w.bind("<Double-Button-1>", self.on_double_click)

        # Dòng lương: kéo thả bình thường, double-click → mở thống kê chi tiết
        for sal_w in (self.salary_daily_label, self.salary_month_label):
            sal_w.bind("<ButtonPress-1>", self.start_drag)
            sal_w.bind("<B1-Motion>", self.do_drag)
            sal_w.bind("<ButtonRelease-1>", self._on_salary_label_release)
            sal_w.bind("<Button-3>", self.show_context_menu)
            sal_w.bind("<Double-Button-1>", self._on_salary_label_double_click)

        # Thanh heo đất: kéo thả bình thường, double-click → mở Heo đất mục tiêu
        self.goal_bar.bind("<ButtonPress-1>", self.start_drag)
        self.goal_bar.bind("<B1-Motion>", self.do_drag)
        self.goal_bar.bind("<ButtonRelease-1>", self.stop_drag)
        self.goal_bar.bind("<Button-3>", self.show_context_menu)
        self.goal_bar.bind("<Double-Button-1>", lambda e: (self.open_goals_dialog(), "break")[1])

        # Nút tăng ca
        self.ot_btn.bind("<ButtonPress-1>", self.start_drag)
        self.ot_btn.bind("<B1-Motion>", self.do_drag)
        self.ot_btn.bind("<ButtonRelease-1>", self._on_ot_btn_release)
        self.ot_btn.bind("<Button-3>", self.show_context_menu)
        self.ot_btn.bind("<Double-Button-1>", lambda e: "break")

        # Quote label: cho phép kéo thả, nhả chuột đổi quote, chặn double-click đè lên mini mode
        self.quote_label.bind("<ButtonPress-1>", self.start_drag)
        self.quote_label.bind("<B1-Motion>", self.do_drag)
        self.quote_label.bind("<ButtonRelease-1>", self._on_quote_release)
        self.quote_label.bind("<Double-Button-1>", lambda e: "break")
        self.quote_label.bind("<Button-3>", self.show_context_menu)

        # Mascot interactions: kéo thả, click kêu meow, chặn double-click đè lên mini mode
        self.mascot_label.bind("<ButtonPress-1>", self.start_drag)
        self.mascot_label.bind("<B1-Motion>", self.do_drag)
        self.mascot_label.bind("<ButtonRelease-1>", self._on_mascot_release)
        self.mascot_label.bind("<Double-Button-1>", lambda e: "break")
        self.mascot_label.bind("<Button-3>", self.show_context_menu)

        # Auto-hide: Enter/Leave không bubble lên root — bind mọi widget nhìn thấy
        hover_widgets = [
            self.root, self.frame, self.main_row, self.time_label, self.sub_label,
            self.date_label, self.quote_label, self.mascot_label,
            self.salary_daily_label, self.salary_month_label, self.goal_bar, self.ot_btn, self.task_label,
            self.sys_info_label, self.weather_label, self.sound_status_label,
        ]
        if hasattr(self, "pomo_ctrl_frame"):
            hover_widgets.append(self.pomo_ctrl_frame)
        for w in hover_widgets:
            w.bind("<Enter>", self.on_mouse_enter, add="+")
            w.bind("<Leave>", self.on_mouse_leave, add="+")

        # Keyboard shortcuts (F8 được quản lý độc quyền bởi Win32 GlobalHotkeyManager)
        self.root.bind("<p>", lambda e: self.toggle_mascot())
        self.root.bind("<P>", lambda e: self.toggle_mascot())
        self.root.bind("<F2>", lambda e: self.cycle_next_mode())
        self.root.bind("<Control-v>", self._on_paste_youtube)
        self.root.bind("<Control-V>", self._on_paste_youtube)
        self.root.bind("<F9>", lambda e: self.toggle_focus_sound())
        self.root.bind("<m>", lambda e: self.toggle_mini_mode())
        self.root.bind("<M>", lambda e: self.toggle_mini_mode())
        self.root.bind("<d>", lambda e: self.toggle_dynamic_color())
        self.root.bind("<D>", lambda e: self.toggle_dynamic_color())
        self.root.bind("<s>", lambda e: self.toggle_salary_hide())
        self.root.bind("<S>", lambda e: self.toggle_salary_hide())
        self.root.bind("<t>", lambda e: self.open_quick_task_dialog())
        self.root.bind("<T>", lambda e: self.open_quick_task_dialog())
        self.root.bind("<w>", lambda e: self.open_weather_dialog())
        self.root.bind("<W>", lambda e: self.open_weather_dialog())
        self.root.bind("<h>", lambda e: self.toggle_autohide())
        self.root.bind("<H>", lambda e: self.toggle_autohide())
        self.root.bind("<space>", lambda e: self.on_space_key())

    def toggle_mascot(self):
        self.config["show_mascot"] = not self.config.get("show_mascot", True)
        self.update_mascot_visibility()
        self.save_config()

    def update_mascot_visibility(self):
        if not hasattr(self, "mascot_label"):
            return
        if self.config.get("show_mascot", True) and not self.config.get("mini_mode", False):
            self.mascot_label.pack(side="left", padx=(0, 6), before=self.time_label)
            self.update_mascot_sprite(force=True)
        else:
            self.mascot_label.pack_forget()
        self.adjust_size_and_position(initial=False)

    def _close_mascot_bubble(self):
        if hasattr(self, "_bubble_timer") and self._bubble_timer:
            try:
                self.root.after_cancel(self._bubble_timer)
            except Exception:
                pass
            self._bubble_timer = None

        if hasattr(self, "_mascot_bubble") and self._mascot_bubble:
            try:
                if self._mascot_bubble.winfo_exists():
                    self._mascot_bubble.destroy()
            except Exception:
                pass
            self._mascot_bubble = None

    def show_mascot_speech_bubble(self, text, duration_ms=3000, wraplength=0):
        """
        Bong bóng thoại phía trên mèo (mèo đang ẩn → bám theo đồng hồ). Bấm vào bong bóng để tắt sớm.
        :param wraplength: > 0 → tự xuống dòng khi rộng quá ngần này px (câu dài như mẹo sử dụng)
        :return: True nếu bong bóng đã hiện
        """
        self._close_mascot_bubble()
        if getattr(self, "_hidden_for_dialog", False) or getattr(self, "_hidden_for_video", False):
            return False  # đồng hồ đang tạm ẩn → không hiện bong bóng lơ lửng
        try:
            bubble = tk.Toplevel(self.root)
            bubble.withdraw()
            bubble.overrideredirect(True)
            bubble.attributes("-topmost", True)
            bubble.attributes("-alpha", 0.95)
            pal = theme.palette()
            bubble.configure(bg=pal["surface"])

            frame = tk.Frame(bubble, bg=pal["surface"], padx=12, pady=6)
            frame.pack(fill="both", expand=True)

            lbl = tk.Label(
                frame,
                text=text,
                font=theme.font(bubble, 10, "bold"),
                bg=pal["surface"],
                fg=pal["text"],
                wraplength=wraplength,
                justify="left",
            )
            lbl.pack()
            for w in (bubble, frame, lbl):
                w.bind("<Button-1>", lambda e: self._close_mascot_bubble())

            bubble.update_idletasks()
            bw = bubble.winfo_reqwidth()
            bh = bubble.winfo_reqheight()

            # Vị trí: nổi ngay phía trên đầu bé mèo (mèo đang ẩn → bám theo đồng hồ)
            anchor = self.mascot_label if self.mascot_label.winfo_ismapped() else self.root
            mx = anchor.winfo_rootx()
            my = anchor.winfo_rooty()
            # Giữ bong bóng trong màn hình đang chứa đồng hồ (câu dài dễ tràn mép phải)
            left, top, right, _bottom = get_monitor_work_area(mx, my)

            bx = max(left + 10, min(mx - (bw // 3), right - bw - 10))
            by = my - bh - 6
            if by < top + 10:  # Nếu sát mép trên màn hình thì hiện phía dưới
                by = my + anchor.winfo_height() + 6

            bubble.geometry(f"{bw}x{bh}+{bx}+{by}")
            bubble.deiconify()
            self._mascot_bubble = bubble
            bubble.after(0, lambda: hide_from_taskbar(bubble))
            bubble.after(0, lambda: theme.round_corners(bubble))
            bubble.after(0, lambda: self.apply_capture_privacy(bubble))

            # Tự động đóng bong bóng thoại sau duration_ms (mặc định 3 giây; hủy timer cũ nếu click liên tiếp)
            self._bubble_timer = self.root.after(duration_ms, self._close_mascot_bubble)
            return True
        except Exception:
            return False

    # ---------------- 💡 MẸO CỦA MÈO ----------------
    TIP_BUBBLE_MS = 10000
    TIP_WRAP_PX = 300

    def _tip_state(self):
        """Ảnh chụp trạng thái đồng hồ cho TipService chọn mẹo (xem app/services/tip_service.py)."""
        mini = bool(self.config.get("mini_mode", False))
        yt = getattr(self, "youtube", None)
        return {
            "mode": self.current_mode,
            "mini_mode": mini,
            "click_through": bool(self.config.get("click_through", False)),
            "auto_hide": bool(self.config.get("auto_hide", False)),
            # Dòng tiền lương / mèo / câu động viên bị ẩn ở chế độ thu nhỏ → đừng nhắc mẹo về chúng lúc đó
            "salary_on": bool(self.config.get("salary", {}).get("enabled", False)) and not mini,
            "ot_button": bool(hasattr(self, "ot_btn") and self.ot_btn.winfo_ismapped()),
            "youtube": bool(yt is not None and yt.is_active()),
            "focus_sound": bool(getattr(self.focus_sound_mgr, "is_playing", False)),
            "has_alarm": any(isinstance(a, dict) and a.get("enabled") for a in self.config.get("alarms", [])),
            "mascot": bool(self.config.get("show_mascot", True)) and not mini,
            "quote": bool(self.config.get("show_quote", True)) and not mini,
        }

    def _can_show_tip(self):
        """Chỉ nhắc mẹo lúc yên ổn: không chuông kêu, không menu / video, không đang kéo đồng hồ, không bong bóng khác."""
        if sound_mgr.is_ringing() or getattr(self, "_is_menu_open", False):
            return False
        if getattr(self, "_hidden_for_dialog", False) or getattr(self, "_hidden_for_video", False):
            return False
        if getattr(self, "_mascot_bubble", None) is not None:
            return False
        yt = getattr(self, "youtube", None)
        if yt is not None and getattr(yt, "shown", False):
            return False
        if is_any_mouse_button_down():
            return False
        return self.root.state() != "withdrawn"

    def _tick_tips(self):
        try:
            if not self.tips.enabled or not self._can_show_tip():
                return
            tip_id = self.tips.next_tip(self._tip_state())
            if tip_id and self.show_mascot_speech_bubble(TIP_PREFIX + TIPS[tip_id], duration_ms=self.TIP_BUBBLE_MS,
                                                         wraplength=self.TIP_WRAP_PX):
                self.tips.mark_seen(tip_id)
                self.save_config()
        except Exception:
            log_exception_throttled(source="Tips")

    def open_help(self):
        """Mở Bảng điều khiển ở trang Hướng dẫn (phím tắt, thao tác chuột, câu hỏi hay gặp)."""
        self.open_control_center(initial_tab="help")

    def on_mascot_click(self, event=None):
        now_ts = time.time()
        # Chống click dồn dập (debounce 350ms)
        if now_ts - getattr(self, "_last_mascot_click_ts", 0) < 0.35:
            return "break"
        self._last_mascot_click_ts = now_ts

        sound_mgr.play_tick()
        # Kích hoạt trạng thái vui sướng nhảy nhót trong 3.0 giây (đúng 2 chu kỳ nhảy hoàn chỉnh)
        self._mascot_happy_until = time.time() + 3.0
        meow = self.mascot_mgr.get_random_meow()
        self.show_mascot_speech_bubble(meow)
        return "break"

    def is_near_departure_time(self, now):
        try:
            today_dep, _ = self.get_today_departure_info(now)
            today_str = now.strftime("%Y-%m-%d")
            dt_dep = datetime.strptime(f"{today_str} {today_dep}", "%Y-%m-%d %H:%M:%S")
            diff_min = (dt_dep - now).total_seconds() / 60.0
            # Chỉ coi là sắp tan làm trong vòng 30 phút trước giờ tan làm
            return 0 <= diff_min <= 30
        except Exception:
            return False

    def set_mascot_action(self, action):
        self.config["mascot_action"] = action
        self.save_config()
        self.update_mascot_sprite(force=True)

    def update_mascot_sprite(self, force=False):
        if not self.config.get("show_mascot", True) or self.config.get("mini_mode", False):
            return

        # Nếu vừa được click cưng nựng, mèo chuyển sang nhảy nhót vui sướng trong 3 giây
        if getattr(self, "_mascot_happy_until", 0) > time.time():
            state = "leaving"
        else:
            configured_action = self.config.get("mascot_action", "auto")
            if configured_action in ("idle", "work", "leaving", "sleep"):
                state = configured_action
            else:
                now = datetime.now()
                is_leaving_soon = self.is_near_departure_time(now)
                state = self.mascot_mgr.get_state(
                    current_mode=self.current_mode,
                    pomo_running=self.pomo_running,
                    pomo_stage=self.pomo_stage,
                    is_leaving_soon=is_leaving_soon,
                    now=now
                )

        now_ts = time.time()
        img = self.mascot_mgr.get_animated_sprite(state, now_ts)
        if img and (force or getattr(self.mascot_label, "image", None) != img):
            self.mascot_label.configure(image=img)
            self.mascot_label.image = img

    def _on_mascot_release(self, event):
        self.stop_drag(event)
        if not getattr(self, "drag_moved", False):
            self.on_mascot_click(event)
        return "break"

    def _on_quote_release(self, event):
        self.stop_drag(event)
        if not getattr(self, "drag_moved", False):
            self.request_next_quote()
        return "break"

    def start_drag(self, event):
        if not self.config["locked"]:
            self.drag_start_x = event.x_root - self.root.winfo_x()
            self.drag_start_y = event.y_root - self.root.winfo_y()
            self.drag_moved = False
        return "break"

    def do_drag(self, event):
        if not self.config["locked"]:
            self.drag_moved = True
            x = event.x_root - self.drag_start_x
            y = event.y_root - self.drag_start_y
            # Multi-monitor drag fix: Cho phép di chuyển mượt mà trên nhiều màn hình
            self.root.geometry(f"+{x}+{y}")
        return "break"

    def stop_drag(self, event=None):
        # Chỉ lưu cấu hình khi vị trí thực sự bị di dời (tránh ghi đĩa vô ích mỗi lần click chuột)
        if getattr(self, "drag_moved", False):
            self.save_config()
            self.drag_moved = False
        return "break"

    def on_double_click(self, event):
        if self.current_mode == "timer":
            if self.timer_state == "running":
                self.pause_timer()
            else:
                self.start_timer()
        elif self.current_mode == "stopwatch":
            if self.stopwatch_running:
                self.pause_stopwatch()
            else:
                self.start_stopwatch()
        elif self.current_mode == "pomodoro":
            self.toggle_pomodoro()
        else:
            self.toggle_mini_mode()
        return "break"

    def on_space_key(self):
        if self.current_mode == "timer":
            if self.timer_state == "running":
                self.pause_timer()
            else:
                self.start_timer()
        elif self.current_mode == "stopwatch":
            if self.stopwatch_running:
                self.pause_stopwatch()
            else:
                self.start_stopwatch()
        elif self.current_mode == "pomodoro":
            self.toggle_pomodoro()

    def _close_context_menu(self):
        old = getattr(self, "_current_menu", None)
        self._is_menu_open = False
        self._current_menu = None
        try:
            if old:
                old.unpost()
        except Exception:
            pass

    def show_context_menu(self, event):
        """Menu chuột phải — giữ logic đơn giản, không đụng topmost/alpha của đồng hồ."""
        self._close_context_menu()
        self._is_menu_open = True
        self._menu_generation = getattr(self, "_menu_generation", 0) + 1
        gen = self._menu_generation

        menu = ContextMenuBuilder.build(self, parent=self.root)
        self._current_menu = menu

        def _on_menu_dismiss():
            # Chỉ nhận Unmap của đúng generation hiện tại (tránh race bật/tắt nhiều lần)
            if getattr(self, "_menu_generation", 0) != gen:
                return
            if self._current_menu is not None and self._current_menu is not menu:
                return
            self._is_menu_open = False
            if self._current_menu is menu:
                self._current_menu = None
            self.root.after(80, self._sync_autohide_alpha)

        menu.bind("<Unmap>", lambda e: self.root.after(50, _on_menu_dismiss))

        # Mở đúng chỗ bấm chuột. KHÔNG tự đẩy menu lên / sang trái: trước đây ước lượng chiều cao
        # menu (~28px/dòng) lớn hơn thật nhiều → bấm ở nửa dưới màn hình là menu nhảy tít lên trên.
        # Windows tự lật menu lên trên / sang trái khi sát mép màn hình.
        x, y = int(event.x_root), int(event.y_root)
        try:
            menu.tk_popup(x, y)
        finally:
            try:
                menu.grab_release()
            except Exception:
                pass
        # Trên Windows tk_popup chờ tới khi menu đóng mới trả về (không có <Unmap>) → gỡ cờ tại đây
        if not is_popup_menu_open():
            self.root.after(50, _on_menu_dismiss)
        return "break"

    def open_control_center(self, initial_tab=0):
        if hasattr(self, "_ctrl_dialog") and self._ctrl_dialog:
            try:
                if self._ctrl_dialog.winfo_exists():
                    self._show_tracked_dialog(self._ctrl_dialog)
                    if initial_tab is not None:
                        try:
                            self._ctrl_dialog.select_page(initial_tab)
                        except Exception:
                            pass
                    return
            except Exception:
                pass
        self._ctrl_dialog = ControlCenterDialog(self, initial_tab=initial_tab)
        self._bind_dialog_restore(self._ctrl_dialog)

    def activate_today_departure(self):
        now = datetime.now()
        today_dep, today_tag = self.get_today_departure_info(now)
        self.config["target_time_str"] = today_dep
        self.config["target_time_label"] = f"Tan làm ({today_tag})"
        self.config["target_time_active"] = True
        self.config["target_time_is_work"] = True
        self.switch_mode("target_time")
        self.save_config()

    def switch_mode(self, mode_name):
        self.current_mode = mode_name
        self.config["mode"] = mode_name
        self.update_date_visibility()
        self.update_sublabel_visibility()
        self.update_pomo_ctrl_visibility()
        self.adjust_size_and_position(initial=False)
        self.save_config()

    def cycle_next_mode(self):
        mode_order = ["clock", "target_time", "timer", "stopwatch", "pomodoro"]
        try:
            curr_idx = mode_order.index(self.current_mode)
            next_mode = mode_order[(curr_idx + 1) % len(mode_order)]
        except ValueError:
            next_mode = "clock"
        self.switch_mode(next_mode)

    def start_quick_timer(self, duration_sec):
        self.set_timer_seconds(duration_sec)
        self.switch_mode("timer")
        self.start_timer()

    def set_timer_seconds(self, duration_sec):
        self.timer_duration = duration_sec
        self.timer_remaining = duration_sec
        self.timer_state = "stopped"
        self.save_config()

    def add_timer_seconds(self, delta_sec):
        self.timer_remaining = max(0, self.timer_remaining + delta_sec)
        self.timer_duration = max(self.timer_remaining, self.timer_duration)
        self.save_config()

    def start_timer(self):
        # Restart / Start khi remaining đã về 0 phải nạp lại duration — tránh loop báo thức
        if self.timer_remaining <= 0:
            self.timer_remaining = max(1, int(self.timer_duration) or 300)
        self.timer_state = "running"
        self.timer_last_tick = time.monotonic()
        if self.alert_dialog and self.alert_dialog.winfo_exists():
            try:
                self.alert_dialog.destroy()
            except Exception:
                pass
        self.save_config()

    def pause_timer(self):
        self.timer_state = "paused"
        self.save_config()

    def reset_timer(self):
        self.timer_state = "stopped"
        self.timer_remaining = self.timer_duration
        self.save_config()

    def trigger_timer_finished(self):
        self.timer_state = "stopped"
        sound_mgr.play_alarm_loop("Hết giờ đếm ngược!")

        if self.alert_dialog and self.alert_dialog.winfo_exists():
            try:
                self.alert_dialog.destroy()
            except Exception:
                pass

        self.alert_dialog = AlertNotificationDialog(
            self.root,
            ALERT_MESSAGES["timer_finished_title"],
            ALERT_MESSAGES["timer_finished_body"],
            on_dismiss=self._dialog_closed_then(),
            on_restart=self._dialog_closed_then(self.start_timer)
        )

    # ---------------- ⏱️ STOPWATCH LOGIC ----------------
    def start_stopwatch(self):
        self.stopwatch_running = True
        self.stopwatch_start_time = time.monotonic() - self.stopwatch_elapsed

    def pause_stopwatch(self):
        if self.stopwatch_running:
            self.stopwatch_elapsed = time.monotonic() - self.stopwatch_start_time
            self.stopwatch_running = False

    def reset_stopwatch(self):
        self.stopwatch_running = False
        self.stopwatch_elapsed = 0.0
        self.stopwatch_laps.clear()
        self.stopwatch_last_lap_time = 0.0

    def lap_stopwatch(self):
        if not self.stopwatch_running and self.stopwatch_elapsed == 0.0:
            return
        cur_total = (time.monotonic() - self.stopwatch_start_time) if self.stopwatch_running else self.stopwatch_elapsed
        lap_time = cur_total - self.stopwatch_last_lap_time
        self.stopwatch_last_lap_time = cur_total

        total_str = self._format_stopwatch_str(cur_total)
        lap_str = self._format_stopwatch_str(lap_time)
        self.stopwatch_laps.append({
            "lap_time": lap_time,
            "total_time": cur_total,
            "lap_str": lap_str,
            "total_str": total_str
        })

    def _format_stopwatch_str(self, sec):
        m = int(sec // 60)
        s = int(sec % 60)
        cs = int((sec - int(sec)) * 100)
        if m >= 60:
            h = m // 60
            m = m % 60
            return f"{h:02d}:{m:02d}:{s:02d}.{cs:02d}"
        else:
            return f"{m:02d}:{s:02d}.{cs:02d}"

    # ---------------- 🍅 POMODORO LOGIC ----------------
    def pomo_stage_seconds(self, stage=None):
        """
        Thời lượng (giây) của giai đoạn Pomodoro `stage` (mặc định: giai đoạn hiện tại).
        Đọc phòng thủ: config sửa tay thành chuỗi / số âm / số quá lớn vẫn ra số phút hợp lệ.
        """
        key, default, max_min = POMO_DURATION_LIMITS.get(stage or self.pomo_stage, POMO_DURATION_LIMITS["work"])
        try:
            minutes = int(float(self.config.get(key, default)))
        except (TypeError, ValueError):
            minutes = default
        return max(1, min(max_min, minutes)) * 60

    def apply_pomodoro_durations(self, old_stage_sec):
        """
        Vừa đổi thời lượng ở Control Center: giai đoạn chưa bấm chạy lần nào (còn nguyên thời lượng cũ)
        nhận ngay thời lượng mới — không bắt người dùng phải bấm "Đặt lại" mới thấy.
        Phiên đang chạy / đang tạm dừng giữa chừng thì giữ nguyên.
        """
        if not self.pomo_running and abs(self.pomo_remaining - old_stage_sec) < 0.001:
            self.pomo_remaining = self.pomo_stage_seconds()

    def toggle_pomodoro(self):
        # Phòng thủ: không cho chạy với 0 giây (tick kế tiếp sẽ bắn thêm 1 dialog và cộng sai số vòng)
        if not self.pomo_running and self.pomo_remaining <= 0:
            return
        self.pomo_running = not self.pomo_running
        self.pomo_last_tick = time.monotonic()
        self._update_pomo_ctrl_ui()

    def reset_pomodoro(self):
        self.pomo_running = False
        self.pomo_remaining = self.pomo_stage_seconds()
        self.pomo_last_tick = time.monotonic()
        self._update_pomo_ctrl_ui()

    def _pomo_cycles(self):
        try:
            return max(1, int(self.config.get("pomo_cycles", 4) or 4))
        except Exception:
            return 4

    def skip_pomodoro_stage(self):
        self.pomo_running = False
        if self.pomo_stage == "work":
            self.pomo_cycle_count += 1
            if self.pomo_cycle_count % self._pomo_cycles() == 0:
                self.start_pomodoro_break(is_long=True)
            else:
                self.start_pomodoro_break(is_long=False)
        else:
            self.start_pomodoro_work()
        self._update_pomo_ctrl_ui()

    def _update_pomo_ctrl_ui(self):
        if not hasattr(self, "btn_pomo_toggle"):
            return
        self._last_pomo_btn_running = self.pomo_running
        if self.pomo_running:
            self.btn_pomo_toggle.configure_button(text="Tạm dừng", variant="secondary")
        else:
            self.btn_pomo_toggle.configure_button(text="Bắt đầu", variant="primary")

    def _enter_pomo_stage(self, stage, run=True):
        """Chuyển sang giai đoạn `stage` với đủ thời lượng (run=False: chờ người dùng bấm chạy)."""
        self.pomo_stage = stage
        self.pomo_remaining = self.pomo_stage_seconds(stage)
        self.pomo_running = run
        self._pomo_gen += 1
        # Bắt buộc mốc tick lại: nếu không, thời gian chờ bấm dialog / lúc tạm dừng bị trừ oan vào phiên mới
        self.pomo_last_tick = time.monotonic()
        self._update_pomo_ctrl_ui()

    def start_pomodoro_work(self):
        self._enter_pomo_stage("work")

    def start_pomodoro_break(self, is_long=False):
        self._enter_pomo_stage("long_break" if is_long else "break")

    def _resume_pomodoro_after_alert(self, gen):
        """
        Tắt dialog hết phiên → chạy giai đoạn kế tiếp.
        Bỏ qua nếu trong lúc dialog mở người dùng đã tự chuyển giai đoạn (Bỏ qua, Bắt đầu phiên mới) hoặc đã bấm chạy.
        """
        if gen != self._pomo_gen or self.pomo_running:
            return
        self.pomo_running = True
        self.pomo_last_tick = time.monotonic()
        self._update_pomo_ctrl_ui()

    def trigger_pomodoro_stage_complete(self):
        if self.pomo_stage == "work":
            self.pomo_cycle_count += 1
            if self.pomo_cycle_count % self._pomo_cycles() == 0:
                msg = ALERT_MESSAGES["pomo_long_break_body"].format(cycle=self.pomo_cycle_count)
                next_stage = "long_break"
            else:
                msg = ALERT_MESSAGES["pomo_short_break_body"]
                next_stage = "break"
            title = ALERT_MESSAGES["pomo_work_complete_title"]
        else:
            msg = ALERT_MESSAGES["pomo_break_complete_body"]
            next_stage = "work"
            title = ALERT_MESSAGES["pomo_break_complete_title"]

        # Chuyển giai đoạn NGAY (chưa chạy) thay vì đợi tắt dialog: bấm "Bỏ qua" / "Đặt lại" lúc dialog
        # còn mở sẽ tác động lên giai đoạn mới — không cộng số vòng 2 lần, không chạy lại giai đoạn từ đầu
        self._enter_pomo_stage(next_stage, run=False)
        gen = self._pomo_gen
        sound_mgr.play_pomo_break()
        AlertNotificationDialog(
            self.root,
            title,
            msg,
            on_dismiss=self._dialog_closed_then(lambda: self._resume_pomodoro_after_alert(gen))
        )

    # ---------------- ⏰ ALARMS CHECKER ----------------
    # Máy sleep / treo lâu: chỉ bù các báo thức lỡ trong tối đa ngần này phút (tránh réo dồn báo thức cũ)
    ALARM_CATCHUP_MINUTES = 10
    # Timer còn từ ngần này giây trở xuống thì số giờ nháy màu cảnh báo
    TIMER_WARNING_SEC = 10

    def _due_alarm_minutes(self, now):
        """
        Các mốc "HH:MM" cần xét báo thức kể từ lần kiểm tra trước đến phút hiện tại.
        - Mỗi phút chỉ xét đúng 1 lần (không bắn lại trong cùng phút).
        - Bị lỡ phút nào (sleep, treo UI, máy lag) thì bù lại, tối đa ALARM_CATCHUP_MINUTES phút.
        - Lần đầu chạy app: chỉ xét phút hiện tại (không réo báo thức đã qua trước khi mở app).
        """
        cur_minute = now.replace(second=0, microsecond=0)
        last = getattr(self, "_last_alarm_minute", None)
        if last is not None and cur_minute == last:
            return []
        self._last_alarm_minute = cur_minute

        if last is None or cur_minute < last:
            # Lần đầu, hoặc giờ hệ thống bị chỉnh lùi → chỉ xét phút hiện tại
            start = cur_minute
        else:
            start = max(last + timedelta(minutes=1),
                        cur_minute - timedelta(minutes=self.ALARM_CATCHUP_MINUTES - 1))

        due = []
        t = start
        while t <= cur_minute:
            due.append(t.strftime("%H:%M"))
            t += timedelta(minutes=1)
        return due

    def check_alarms(self, now):
        due_minutes = self._due_alarm_minutes(now)
        if not due_minutes:
            return
        self.last_alarm_checked_min = now.minute

        alarms = self.config.get("alarms", [])
        changed = False
        for alm in list(alarms):
            if alm.get("enabled", False) and alm.get("time") in due_minutes:
                self.trigger_alarm_alert(alm)
                if not alm.get("repeat", True):
                    # One-shot / snooze: gỡ hẳn khỏi list sau khi kêu (tránh phình JSON)
                    if alm.get("is_snooze") or alm.get("id") == "__snooze__":
                        try:
                            alarms.remove(alm)
                        except ValueError:
                            alm["enabled"] = False
                    else:
                        alm["enabled"] = False
                    changed = True
        if changed:
            self.save_config()

    def trigger_alarm_alert(self, alm):
        sound_mgr.play_alarm_loop(alm.get("label", "Báo thức"))

        label_txt = alm.get("label", "Báo thức")
        time_txt = alm.get("time", "")
        # Tên gốc của báo thức: báo lại nhiều lần vẫn chỉ "(Báo lại 5p) <tên gốc>", không dài dần
        base_label = alm.get("snooze_base_label") or label_txt

        def snooze_action():
            snooze_dt = datetime.now() + timedelta(minutes=5)
            snooze_time = snooze_dt.strftime("%H:%M")
            snooze_lbl = ALERT_MESSAGES["alarm_snooze_label"].format(label=base_label)
            alarms = self.config.setdefault("alarms", [])
            # Chỉ giữ 1 entry snooze — ghi đè thay vì append mãi
            existing = next((a for a in alarms if a.get("is_snooze") or a.get("id") == "__snooze__"), None)
            payload = {
                "id": "__snooze__",
                "time": snooze_time,
                "label": snooze_lbl,
                "enabled": True,
                "repeat": False,
                "is_snooze": True,
                "snooze_base_label": base_label,
            }
            if existing:
                existing.update(payload)
            else:
                alarms.append(payload)
            self.save_config()

        AlertNotificationDialog(
            self.root,
            ALERT_MESSAGES["alarm_title"].format(time_str=time_txt),
            ALERT_MESSAGES["alarm_body"].format(time_str=time_txt, label=label_txt),
            on_dismiss=self._dialog_closed_then(),
            on_snooze=self._dialog_closed_then(snooze_action)
        )

    # ---------------- 💧 WATER REMINDER CHECKER ----------------
    def check_water_reminder(self):
        w_cfg = self.config.get("water_reminder", {"enabled": True, "interval_min": 45})
        if not w_cfg.get("enabled", True):
            return

        # Tránh mở chồng chéo nhiều dialog nếu người dùng chưa bấm tắt dialog cũ
        if hasattr(self, "_hydration_dialog") and self._hydration_dialog:
            try:
                if self._hydration_dialog.winfo_exists():
                    return
            except Exception:
                pass

        interval_sec = w_cfg.get("interval_min", 45) * 60
        if time.time() - self.last_water_remind_time >= interval_sec:
            self.last_water_remind_time = time.time()
            sound_mgr.play_water_chime()
            try:
                self._hydration_dialog = HydrationReminderDialog(self.root)
                self._bind_dialog_restore(self._hydration_dialog, stack=False)
            except Exception:
                pass

    # ---------------- 🎯 TARGET TIME CHECKER ----------------
    def check_target_time(self, now):
        if not self.config.get("target_time_active", False):
            return
        # Chỉ tin cờ target_time_is_work — không heuristic theo nhãn "Tan làm"
        # (tránh ghi đè mốc tùy chỉnh có nhãn bắt đầu bằng "Tan làm")
        is_work = bool(self.config.get("target_time_is_work", True))
        today_str = now.strftime("%Y-%m-%d")
        if is_work:
            # Chủ nhật, ngày lễ, thứ 7 nghỉ (theo Lịch đi làm khi bật lương) → không có ca, không báo tan làm
            if not is_scheduled_workday(now, self.config):
                return
            today_dep, today_tag = self.get_today_departure_info(now)
            tgt_str = today_dep
            lbl = f"Tan làm ({today_tag})"
            if getattr(self, "_last_work_departure_alert_date", None) == today_str:
                return
        else:
            tgt_str = self.config.get("target_time_str", "17:45:00")
            lbl = self.config.get("target_time_label", "Tan làm")

        try:
            norm_tgt = self._normalize_time_str(tgt_str, "17:45:00")
            tgt_dt = datetime.strptime(f"{today_str} {norm_tgt}", "%Y-%m-%d %H:%M:%S")
            diff = (tgt_dt - now).total_seconds()
            # Cho phép bắt kịp tối đa 10 phút sau mốc (sleep/lag) — cửa sổ ±2s trước đây dễ miss
            if -600 <= diff <= 1:
                if is_work:
                    self._last_work_departure_alert_date = today_str
                else:
                    self.config["target_time_active"] = False
                    self.save_config()
                sound_mgr.play_alarm_loop("Đã đến giờ mục tiêu!")
                AlertNotificationDialog(
                    self.root,
                    ALERT_MESSAGES["target_reached_title"].format(time_str=tgt_str[:5]),
                    ALERT_MESSAGES["target_reached_body"].format(time_str=tgt_str[:5], label=lbl),
                    on_dismiss=self._dialog_closed_then()
                )
        except Exception:
            pass

    def _dialog_closed_then(self, *callbacks):
        """Chạy callback rồi kéo đồng hồ hiện lại (tránh mất cửa sổ sau Toplevel/messagebox)."""
        def _runner(*_args):
            for cb in callbacks:
                if not cb:
                    continue
                try:
                    cb()
                except Exception:
                    pass
            try:
                self.root.after(50, self.ensure_window_visible)
            except Exception:
                pass
        return _runner

    def _bind_dialog_restore(self, dialog, stack=True):
        """
        Khi đóng Toplevel con, khôi phục đồng hồ nổi (bug Tk overrideredirect trên Windows).
        Đồng thời ghi nhận bảng đang mở → tạm ẩn đồng hồ cho đỡ rối (xem _refresh_dialog_hide).
        add="+": giữ nguyên các <Destroy> riêng của hộp thoại (hủy đăng ký theme, đóng hộp con...).
        """
        if not dialog:
            return
        try:
            dialog.bind(
                "<Destroy>",
                lambda e, d=dialog: self.root.after(50, self.ensure_window_visible) if e.widget is d else None,
                add="+",
            )
        except Exception:
            pass
        self._track_dialog(dialog, stack=stack)

    # ---------------- 🙈 XẾP CHỒNG BẢNG: MỞ BẢNG MỚI → ẨN BẢNG CŨ / ĐỒNG HỒ ----------------
    def _dialog_stack_enabled(self):
        return bool(self.config.get("hide_clock_with_dialogs", True))

    def _track_dialog(self, dialog, stack=True):
        """
        Ghi nhận 1 bảng / hộp thoại đang mở:
        - Còn bảng nào đang hiện → đồng hồ tạm tàng hình; đóng hết / thu nhỏ hết → đồng hồ hiện lại.
        - stack=True (bảng người dùng tự mở): bảng đang ở trên cùng tạm ẩn đi, đóng bảng mới (nút X)
          thì bảng trước đó hiện lại. stack=False (bảng tự bật lên: nhắc uống nước, cập nhật...)
          thì không ẩn bảng đang dùng.
        """
        if not hasattr(self, "_tracked_dialogs"):
            self._tracked_dialogs = set()
        if not hasattr(self, "_dialog_stack"):
            self._dialog_stack = []
        self._tracked_dialogs.add(dialog)
        if stack:
            prev = self._top_stack_dialog()
            self._dialog_stack.append(dialog)
            if prev is not None and prev is not dialog and self._dialog_stack_enabled():
                self._stash_dialog(prev)
        try:
            for seq in ("<Map>", "<Unmap>"):
                dialog.bind(seq, lambda e, d=dialog: self._refresh_dialog_hide() if e.widget is d else None, add="+")
            dialog.bind(
                "<Destroy>",
                lambda e, d=dialog: self._on_tracked_dialog_closed(d) if e.widget is d else None,
                add="+",
            )
        except Exception:
            pass
        self._refresh_dialog_hide()

    @staticmethod
    def _dialog_alive(dialog):
        try:
            return bool(dialog.winfo_exists())
        except Exception:
            return False

    def _top_stack_dialog(self):
        """Bảng trên cùng của chồng (còn tồn tại), không có → None."""
        stack = getattr(self, "_dialog_stack", [])
        stack[:] = [d for d in stack if self._dialog_alive(d)]
        return stack[-1] if stack else None

    def _stash_dialog(self, dialog):
        """Tạm cất 1 bảng (withdraw — không xuất hiện ở taskbar), nhớ lại để hiện ra sau."""
        try:
            if dialog.state() == "normal":
                dialog.withdraw()
                if not hasattr(self, "_stashed_dialogs"):
                    self._stashed_dialogs = set()
                self._stashed_dialogs.add(dialog)
        except Exception:
            pass

    def _unstash_dialog(self, dialog, focus=True):
        """Hiện lại bảng đã tạm cất (hoặc đang thu nhỏ), đưa lên trên & lấy focus."""
        getattr(self, "_stashed_dialogs", set()).discard(dialog)
        try:
            if dialog.state() != "normal":
                dialog.deiconify()
            dialog.lift()
            if focus:
                dialog.focus_force()
        except Exception:
            pass

    def _show_tracked_dialog(self, dialog):
        """
        Mở lại 1 bảng đang có sẵn (bấm menu lần nữa): đưa nó lên đầu chồng, bảng đang ở trên cùng tạm cất.
        Bảng đã bị cất / thu nhỏ cũng hiện ra được (lift() thường không làm được việc này).
        """
        stack = getattr(self, "_dialog_stack", [])
        top = self._top_stack_dialog()
        if dialog in stack and top is not dialog:
            stack.remove(dialog)
            stack.append(dialog)
            if top is not None and self._dialog_stack_enabled():
                self._stash_dialog(top)
        self._unstash_dialog(dialog)
        self._refresh_dialog_hide()

    def _on_tracked_dialog_closed(self, dialog):
        """Đóng 1 bảng: nếu nó đang trên cùng → hiện lại bảng ngay trước đó; hết bảng → đồng hồ hiện lại."""
        getattr(self, "_tracked_dialogs", set()).discard(dialog)
        getattr(self, "_stashed_dialogs", set()).discard(dialog)
        stack = getattr(self, "_dialog_stack", [])
        was_top = bool(stack) and stack[-1] is dialog
        if dialog in stack:
            stack.remove(dialog)
        if was_top and not getattr(self, "_is_closing", False):
            prev = self._top_stack_dialog()
            if prev is not None and prev in getattr(self, "_stashed_dialogs", set()):
                self._unstash_dialog(prev)
        try:
            self.root.after(60, self._refresh_dialog_hide)
        except Exception:
            pass

    def _restore_all_stashed_dialogs(self):
        """Tắt tính năng xếp chồng → trả lại mọi bảng đang bị cất."""
        for d in list(getattr(self, "_stashed_dialogs", set())):
            if self._dialog_alive(d):
                self._unstash_dialog(d, focus=False)
        self._stashed_dialogs = set()

    def _any_tracked_dialog_showing(self):
        """Còn bảng nào đang hiện trên màn hình không (bảng thu nhỏ / đang cất / đã đóng thì không tính)."""
        alive = set()
        showing = False
        for d in getattr(self, "_tracked_dialogs", set()):
            if not self._dialog_alive(d):
                continue
            alive.add(d)
            try:
                if d.state() == "normal" and d.winfo_viewable():
                    showing = True
            except Exception:
                continue
        self._tracked_dialogs = alive
        return showing

    def _refresh_dialog_hide(self):
        """Ẩn / hiện đồng hồ theo các bảng đang mở (tắt được ở Bảng điều khiển → Trên đồng hồ)."""
        if getattr(self, "_is_closing", False):
            return
        if not self._dialog_stack_enabled():
            self._restore_all_stashed_dialogs()
        want_hide = self._dialog_stack_enabled() and self._any_tracked_dialog_showing()
        was_hidden = getattr(self, "_hidden_for_dialog", False)
        if want_hide == was_hidden:
            return
        self._hidden_for_dialog = want_hide
        if want_hide:
            self._close_mascot_bubble()
            self._set_window_alpha(0.0)
        else:
            # Mở bảng từ menu chuột phải hay làm cờ "menu đang mở" kẹt lại → ensure_window_visible bỏ qua
            # → đồng hồ giữ nguyên tàng hình như bị tắt. Gỡ cờ & trả alpha TRỰC TIẾP trước cho chắc.
            self._heal_menu_open_flag()
            self._set_window_alpha(self._full_opacity())
            self._sync_autohide_alpha()
            self.ensure_window_visible(restore_alpha=True)

    def _safe_messagebox(self, kind, title, message):
        """
        messagebox với parent overrideredirect trên Windows dễ withdraw cửa sổ chính
        sau khi đóng hộp thoại — luôn khôi phục hiển thị sau đó.
        """
        fn = getattr(messagebox, kind, None)
        if not fn:
            return None
        try:
            return fn(title, message, parent=self.root)
        finally:
            self.root.after(50, self.ensure_window_visible)

    def _clamp_on_screen(self, margin=24):
        """Nếu đồng hồ nằm hoàn toàn ngoài desktop ảo (tháo monitor / đổi DPI) thì kéo lại vào."""
        try:
            self.root.update_idletasks()
            x = self.root.winfo_x()
            y = self.root.winfo_y()
            w = max(self.root.winfo_width(), self.frame.winfo_reqwidth() + 12, 40)
            h = max(self.root.winfo_height(), self.frame.winfo_reqheight() + 4, 20)
            vx, vy, vw, vh = get_virtual_screen_rect()
            if vw <= 0 or vh <= 0:
                return False

            fully_off = (x + w < vx + margin) or (x > vx + vw - margin) or (y + h < vy + margin) or (y > vy + vh - margin)
            if not fully_off:
                return False

            new_x = min(max(x, vx + margin), vx + vw - w - margin)
            new_y = min(max(y, vy + margin), vy + vh - h - margin)
            # Fallback nếu size lớn hơn cả desktop
            if new_x < vx:
                new_x = vx + margin
            if new_y < vy:
                new_y = vy + margin
            self.root.geometry(f"{w}x{h}+{int(new_x)}+{int(new_y)}")
            self.config["x"] = int(new_x)
            self.config["y"] = int(new_y)
            return True
        except Exception:
            return False

    def ensure_window_visible(self, restore_alpha=False):
        """
        Chống đồng hồ 'tự biến mất': withdraw sau dialog, mất topmost sau sleep/fullscreen,
        alpha về 0, hoặc tọa độ lệch khỏi mọi màn hình. Không có nút taskbar nên phải tự kéo lại.
        """
        if getattr(self, "_is_closing", False):
            return
        # Đang mở context menu: không ép topmost kẻo đè menu xuống dưới đồng hồ
        # (gỡ cờ kẹt trước — menu đã đóng mà cờ còn True thì đồng hồ không bao giờ được khôi phục)
        self._heal_menu_open_flag()
        if getattr(self, "_is_menu_open", False):
            return
        # Đang xem video YouTube: đồng hồ cố ý tàng hình & nằm dưới video → không ép topmost / khôi phục alpha
        if getattr(self, "_hidden_for_video", False):
            return
        # Đang mở bảng (Bảng điều khiển, Lịch đi làm...): đồng hồ cố ý tạm ẩn → để yên
        if getattr(self, "_hidden_for_dialog", False):
            return
        try:
            if not self.root.winfo_exists():
                return

            need_remap = False
            try:
                if self.root.state() == "withdrawn":
                    need_remap = True
            except Exception:
                pass
            try:
                if not self.root.winfo_viewable():
                    need_remap = True
            except Exception:
                pass
            if not is_window_visible_win32(self.root):
                need_remap = True

            if need_remap:
                self.root.deiconify()
                hide_from_taskbar(self.root)
                # Không gọi lại set_click_through ở đây — SetWindowPos lặp làm đơ mascot

            # Kích thước đổ sập về 1px (hiếm, sau lỗi layout) → đo lại
            try:
                if self.root.winfo_width() < 20 or self.root.winfo_height() < 10:
                    self.adjust_size_and_position(initial=False)
            except Exception:
                pass

            clamped = self._clamp_on_screen()
            if clamped:
                try:
                    self.save_config()
                except Exception:
                    pass

            # Topmost nhẹ: chỉ Tk attributes thường xuyên; Win32 khi vừa remap
            try:
                self.root.attributes("-topmost", True)
            except Exception:
                pass
            if need_remap:
                force_topmost(self.root)
            # Ép topmost ở trên đẩy đồng hồ lên đầu → kéo các hộp thoại đang mở lên lại, kẻo đồng hồ đè lên
            self._raise_dialogs_above_clock()

            if restore_alpha:
                self._sync_autohide_alpha()
            else:
                try:
                    alpha = float(self.root.attributes("-alpha"))
                    if alpha <= 0.05:
                        self._sync_autohide_alpha()
                except Exception:
                    pass
        except Exception:
            pass

    # ---------------- 🔄 MASTER UPDATE LOOP ----------------
    def update_loop(self):
        if getattr(self, "_is_closing", False):
            return
        try:
            if not self.root.winfo_exists():
                return
            now = datetime.now()
            cur_sec = int(now.timestamp())

            # Mỗi ~4s kiểm tra cửa sổ còn hiện không (sau sleep, dialog, đổi monitor...)
            if cur_sec - int(getattr(self, "_last_visibility_check", 0)) >= 4:
                self._last_visibility_check = cur_sec
                self.ensure_window_visible()

            # Có người mở app lần nữa → bắt đồng hồ hiện lại
            req = getattr(self, "_show_request", None)
            if req is not None and req.poll():
                self.force_show_clock()

            self.check_alarms(now)
            self.check_target_time(now)
            self.check_water_reminder()
            # Timer / Pomodoro phải đếm dù đang xem mode khác (trước đây chỉ tick khi render mode đó)
            self._tick_timer_and_pomodoro()

            # Auto-hide: poll pointer — nguồn chính, tự heal flag menu kẹt
            if self.config.get("auto_hide", False):
                now_ts = time.time()
                if now_ts - getattr(self, "_last_autohide_poll_ts", 0) >= 0.30:
                    self._last_autohide_poll_ts = now_ts
                    self._heal_menu_open_flag()
                    if not getattr(self, "_is_menu_open", False):
                        self._sync_autohide_alpha()

            # Rotate quote: offline ~45s; có AI key thì theo auto_refresh_min
            ai_cfg = self.config.get("ai_quotes", {})
            if ai_cfg.get("enabled", True) and str(ai_cfg.get("api_key", "")).strip():
                try:
                    quote_interval = max(60, int(ai_cfg.get("auto_refresh_min", 15) or 15) * 60)
                except Exception:
                    quote_interval = 900
            else:
                quote_interval = 45
            if time.time() - self.last_quote_update_time > quote_interval:
                self.request_next_quote()

            # Weather update check (every 30m by default)
            w_cfg = self.config.get("weather", {})
            if w_cfg.get("enabled", True):
                w_interval = max(5, w_cfg.get("auto_refresh_min", 30)) * 60
                # Chưa tải được lần nào (mở máy chưa có mạng...) → thử lại sau 2 phút, không chờ cả 30 phút
                if not self.weather_mgr.current_weather_str:
                    w_interval = min(w_interval, 120)
                if time.time() - getattr(self, "_last_weather_check", 0) > w_interval:
                    self._last_weather_check = time.time()
                    self.refresh_weather()

            # Render extra info (Salary ticker & Focus task throttled to 1s)
            if not self.config.get("mini_mode", False):
                if cur_sec != self._last_sec_rendered:
                    self._last_sec_rendered = cur_sec
                    sal_cfg = self.config.get("salary", {})
                    if sal_cfg.get("enabled", False):
                        if reset_ot_session_if_needed(self.config, now):
                            self.save_config()
                        s_info = self.calculate_salary_info(now)
                        self._cached_salary_info = s_info
                        if s_info.get("show_daily", True):
                            self.salary_daily_label.configure(text=s_info["daily_str"])
                        if s_info.get("show_monthly", True):
                            self.salary_month_label.configure(text=s_info["month_str"])
                        self._update_ot_button_visibility(s_info)
                    else:
                        if hasattr(self, "ot_btn"):
                            self.ot_btn.pack_forget()
                    try:
                        self._update_goal_bar(now)
                    except Exception:
                        log_exception_throttled(source="GoalBar")

                    if self.config.get("focus_task", {}).get("enabled", False):
                        t_txt = self.config.get("focus_task", {}).get("text", "")
                        if t_txt:
                            display_t = (t_txt[:30] + "...") if len(t_txt) > 33 else t_txt
                            self.task_label.configure(text=f"Việc chính: {display_t}")

                    # Realtime Win32 CPU & RAM monitor
                    if self.config.get("show_sys_monitor", False):
                        cpu_val = get_cpu_usage_percent()
                        ram_val = get_ram_usage_percent()
                        self.sys_info_label.configure(text=f"CPU {cpu_val}%  ·  RAM {ram_val}%")

            # Chạy nền: đếm giờ dùng app, sổ giờ đến / về, huy hiệu
            self._tick_background_features(now)

            # Mẹo của mèo: xét mỗi giây 1 lần
            if cur_sec != getattr(self, "_last_tip_check_sec", 0):
                self._last_tip_check_sec = cur_sec
                self._tick_tips()

            # Cập nhật trạng thái thú cưng Pixel Cat
            self.update_mascot_sprite()

            # Giao diện không dùng emoji: bỏ tiền tố linh vật (🚀, ☕...) ở dòng phụ
            mascot_prefix = ""

            if self.current_mode == "clock":
                self._render_clock_mode(now, mascot_prefix)
            elif self.current_mode == "timer":
                self._render_timer_mode(mascot_prefix)
            elif self.current_mode == "target_time":
                self._render_target_time_mode(now, mascot_prefix)
            elif self.current_mode == "stopwatch":
                self._render_stopwatch_mode(mascot_prefix)
            elif self.current_mode == "pomodoro":
                self._render_pomodoro_mode(mascot_prefix)

            if sound_mgr.is_ringing():
                self.flash_step += 1
                pal = theme.palette()
                fl_color = pal["danger"] if self.flash_step % 2 == 0 else pal["warn"]
                self.frame.configure(highlightbackground=fl_color, highlightthickness=2)
            elif (yt_prog := self.youtube.hover_progress()) is not None:
                # Đang giữ chuột chờ chuyển sang YouTube: viền nhấp nháy đỏ, càng gần lúc chuyển càng nháy nhanh
                self.frame.configure(highlightbackground=self.youtube.blink_color(yt_prog), highlightthickness=2)
            else:
                # Viền thường do DWM vẽ (bo góc) — khung Tk không cần viền riêng
                if int(self.frame.cget("highlightthickness")) != 0:
                    self.frame.configure(highlightthickness=0)
        except Exception:
            # Không nuốt lỗi im lặng nữa: ghi log (giới hạn 1 lần/phút cho mỗi lỗi để không phình file)
            log_exception_throttled(source="UpdateLoop")
        finally:
            if not getattr(self, "_is_closing", False):
                try:
                    self.root.after(50, self.update_loop)
                except Exception:
                    pass

    def _render_clock_mode(self, now, mascot_prefix):
        show_sec = self.config.get("show_seconds", True)
        show_ms = self.config.get("show_ms", False)
        is_12h = self.config.get("time_format_12h", False)

        if is_12h:
            fmt = "%I:%M:%S %p" if show_sec else "%I:%M %p"
        else:
            fmt = "%H:%M:%S" if show_sec else "%H:%M"

        time_str = now.strftime(fmt)
        if show_ms:
            ms = int(now.microsecond / 10000)
            time_str += f".{ms:02d}"

        # Màu động chỉ có nghĩa vào ngày có ca làm (Chủ nhật / ngày lễ dùng màu chữ cố định)
        if self.config.get("dynamic_time_color", True) and is_scheduled_workday(now, self.config):
            try:
                today_dep, _ = self.get_today_departure_info(now)
                today_str = now.strftime("%Y-%m-%d")
                norm_dep = self._normalize_time_str(today_dep, "17:45:00")
                dt_dep = datetime.strptime(f"{today_str} {norm_dep}", "%Y-%m-%d %H:%M:%S")
                rem_sec = (dt_dep - now).total_seconds()
                fg_col = self.get_dynamic_color_by_seconds(rem_sec)
            except Exception:
                fg_col = self._clock_text_color()
        else:
            fg_col = self._clock_text_color()

        self.time_label.configure(text=time_str, fg=fg_col)

        next_alm = self._get_next_upcoming_alarm(now)
        if next_alm:
            sub_txt = f"{mascot_prefix}ĐỒNG HỒ  ·  BÁO THỨC {next_alm.get('time', '')}"
        else:
            sub_txt = f"{mascot_prefix}ĐỒNG HỒ"

        self.sub_label.configure(text=sub_txt, fg=theme.palette()["text3"])

        if self.config.get("show_date", True) and not self.config.get("mini_mode", False):
            vn_days = ["Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ nhật"]
            date_str = f"{vn_days[now.weekday()]}, {now.strftime('%d/%m/%Y')}"
            self.date_label.configure(text=date_str)

        self._check_and_resize(time_str, sub_txt)

    def _tick_timer_and_pomodoro(self):
        """Cập nhật đếm ngược timer/pomodoro ngay cả khi đang xem clock / target time."""
        # monotonic: không bị nhảy khi Windows đồng bộ lại giờ hệ thống (NTP) hay đổi múi giờ
        now_ts = time.monotonic()
        if self.timer_state == "running":
            delta = now_ts - self.timer_last_tick
            self.timer_last_tick = now_ts
            self.timer_remaining -= delta
            if self.timer_remaining <= 0:
                self.timer_remaining = 0
                self.trigger_timer_finished()

        if self.pomo_running:
            delta = now_ts - self.pomo_last_tick
            self.pomo_last_tick = now_ts
            self.pomo_remaining -= delta
            if self.pomo_remaining <= 0:
                self.pomo_remaining = 0
                self.trigger_pomodoro_stage_complete()

    def _render_timer_mode(self, mascot_prefix):
        rem = max(0, int(math.ceil(self.timer_remaining)))
        h = rem // 3600
        m = (rem % 3600) // 60
        s = rem % 60
        time_str = f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"

        pal = theme.palette()
        if self.timer_state == "running":
            state_txt = "ĐANG CHẠY"
            if self.timer_remaining <= self.TIMER_WARNING_SEC:
                # 10 giây cuối: nháy đỏ / vàng mỗi nửa giây để cảnh báo sắp hết giờ
                fg_col = pal["danger"] if int(time.monotonic() * 2) % 2 == 0 else pal["warn"]
            elif self.config.get("dynamic_time_color", True):
                fg_col = self.get_dynamic_color_by_seconds(self.timer_remaining)
            else:
                fg_col = self._clock_text_color()
        elif self.timer_state == "paused":
            state_txt = "TẠM DỪNG"
            fg_col = pal["warn"]
        else:
            state_txt = "SẴN SÀNG"
            fg_col = pal["text3"]

        self.time_label.configure(text=time_str, fg=fg_col)
        dur_m = self.timer_duration // 60
        sub_txt = f"{mascot_prefix}ĐẾM NGƯỢC {dur_m} PHÚT  ·  {state_txt}"
        self.sub_label.configure(text=sub_txt, fg=pal["text3"])
        self._check_and_resize(time_str, sub_txt)

    def _get_next_upcoming_alarm(self, now):
        """Báo thức sắp tới theo giờ thực (không sort lexicographic sai lúc tối)."""
        active = [a for a in self.config.get("alarms", []) if a.get("enabled", False) and a.get("time")]
        if not active:
            return None
        cur = now.strftime("%H:%M")
        upcoming = sorted(
            [a for a in active if str(a.get("time", "")) >= cur],
            key=lambda x: str(x.get("time", "")),
        )
        if upcoming:
            return upcoming[0]
        return sorted(active, key=lambda x: str(x.get("time", "")))[0]

    def _render_target_time_mode(self, now, mascot_prefix):
        is_work = bool(self.config.get("target_time_is_work", True))
        if is_work:
            today_dep, today_tag = self.get_today_departure_info(now)
            tgt_str = today_dep
            lbl = f"Tan làm ({today_tag})"
            if self.config.get("target_time_str") != tgt_str or self.config.get("target_time_label") != lbl:
                self.config["target_time_str"] = tgt_str
                self.config["target_time_label"] = lbl
                self.save_config()
            # Chủ nhật / ngày lễ / thứ 7 nghỉ: không có ca → không đếm ngược tới giờ tan làm "ảo"
            if not is_scheduled_workday(now, self.config):
                _is_hol, hol_name = is_holiday_date(now, self.config)
                time_str = "NGHỈ"
                self.time_label.configure(text=time_str, fg=theme.palette()["success"])
                reason = hol_name if _is_hol else today_tag
                sub_txt = f"{mascot_prefix}HÔM NAY NGHỈ  ·  {reason.upper()}"
                self.sub_label.configure(text=sub_txt, fg=theme.palette()["text3"])
                self._check_and_resize(time_str, sub_txt)
                return
        else:
            tgt_str = self.config.get("target_time_str", "17:45:00")
            lbl = self.config.get("target_time_label", "Tan làm")

        try:
            today_str = now.strftime("%Y-%m-%d")
            norm_tgt = self._normalize_time_str(tgt_str, "17:45:00")
            tgt_dt = datetime.strptime(f"{today_str} {norm_tgt}", "%Y-%m-%d %H:%M:%S")
            diff = (tgt_dt - now).total_seconds()
            if diff <= 0:
                time_str = "00:00:00"
                fg_col = theme.palette()["success"]
                pct_str = "  ·  100%"
            else:
                rem = int(math.ceil(diff))
                h = rem // 3600
                m = (rem % 3600) // 60
                s = rem % 60
                time_str = f"{h:02d}:{m:02d}:{s:02d}" if h > 0 else f"{m:02d}:{s:02d}"
                fg_col = self.get_dynamic_color_by_seconds(diff)
                pct, _, _ = self.calculate_workday_progress(now)
                pct_str = f"  ·  {pct:.0f}%" if self.config.get("show_progress", True) else ""
        except Exception:
            time_str = "--:--"
            fg_col = self._clock_text_color()
            pct_str = ""

        self.time_label.configure(text=time_str, fg=fg_col)
        sub_txt = f"{mascot_prefix}{lbl.upper()}  ·  {tgt_str[:5]}{pct_str}"
        self.sub_label.configure(text=sub_txt, fg=theme.palette()["text3"])
        self._check_and_resize(time_str, sub_txt)

    def _render_stopwatch_mode(self, mascot_prefix):
        cur_total = (time.monotonic() - self.stopwatch_start_time) if self.stopwatch_running else self.stopwatch_elapsed
        time_str = self._format_stopwatch_str(cur_total)
        pal = theme.palette()
        st_txt = "ĐANG CHẠY" if self.stopwatch_running else ("TẠM DỪNG" if self.stopwatch_elapsed > 0 else "SẴN SÀNG")
        fg_col = pal["text"] if self.stopwatch_running else (pal["warn"] if self.stopwatch_elapsed > 0 else pal["text3"])

        self.time_label.configure(text=time_str, fg=fg_col)
        laps_cnt = len(self.stopwatch_laps)
        sub_txt = f"{mascot_prefix}BẤM GIỜ  ·  {st_txt}" + (f"  ·  {laps_cnt} VÒNG" if laps_cnt else "")
        self.sub_label.configure(text=sub_txt, fg=pal["text3"])
        self._check_and_resize(time_str, sub_txt)

    def _render_pomodoro_mode(self, mascot_prefix):
        # Tick đã chạy ở update_loop._tick_timer_and_pomodoro — chỉ render UI
        rem = max(0, int(math.ceil(self.pomo_remaining)))
        m = rem // 60
        s = rem % 60
        time_str = f"{m:02d}:{s:02d}"

        pal = theme.palette()
        if self.pomo_stage == "work":
            st_text, role = "TẬP TRUNG", "danger"
        elif self.pomo_stage == "break":
            st_text, role = "NGHỈ NGẮN", "success"
        else:
            st_text, role = "NGHỈ DÀI", "accent"
        # Đang chạy: màu đậm của giai đoạn; tạm dừng: nhạt bớt
        fg_col = pal[role] if self.pomo_running else theme.blend(pal[role], pal["surface"], 0.55)

        self.time_label.configure(text=time_str, fg=fg_col)
        state_txt = "" if self.pomo_running else "  ·  TẠM DỪNG"
        sub_txt = f"{mascot_prefix}POMODORO #{self.pomo_cycle_count + 1}  ·  {st_text}{state_txt}"
        self.sub_label.configure(text=sub_txt, fg=pal["text3"])

        if getattr(self, "_last_pomo_btn_running", None) != self.pomo_running:
            self._update_pomo_ctrl_ui()

        self._check_and_resize(time_str, sub_txt)

    def _check_and_resize(self, time_str, sub_txt):
        quote_txt = self.current_quote if self.config.get("show_quote", True) else ""
        s_d_txt = self.salary_daily_label.cget("text") if not self.config.get("mini_mode", False) else ""
        s_m_txt = self.salary_month_label.cget("text") if not self.config.get("mini_mode", False) else ""
        ot_txt = self.ot_btn.cget("text") if (not self.config.get("mini_mode", False) and self.ot_btn.winfo_manager()) else ""
        task_txt = self.task_label.cget("text") if not self.config.get("mini_mode", False) else ""
        sys_txt = self.sys_info_label.cget("text") if (not self.config.get("mini_mode", False) and self.config.get("show_sys_monitor", False)) else ""
        weather_txt = self.weather_label.cget("text") if not self.config.get("mini_mode", False) else ""
        snd_txt = self.sound_status_label.cget("text") if not self.config.get("mini_mode", False) else ""

        if (len(time_str) != len(self._last_rendered_text) or
            sub_txt != self._last_sublabel_text or
            quote_txt != self._last_quote_rendered or
            len(s_d_txt) != len(getattr(self, "_last_sd_rendered", "")) or
            len(s_m_txt) != len(getattr(self, "_last_sm_rendered", "")) or
            ot_txt != getattr(self, "_last_ot_rendered", "") or
            task_txt != getattr(self, "_last_task_rendered", "") or
            len(sys_txt) != len(getattr(self, "_last_sys_rendered", "")) or
            weather_txt != getattr(self, "_last_weather_rendered", "") or
            snd_txt != getattr(self, "_last_snd_rendered", "")):
            self._last_rendered_text = time_str
            self._last_sublabel_text = sub_txt
            self._last_quote_rendered = quote_txt
            self._last_sd_rendered = s_d_txt
            self._last_sm_rendered = s_m_txt
            self._last_ot_rendered = ot_txt
            self._last_task_rendered = task_txt
            self._last_sys_rendered = sys_txt
            self._last_weather_rendered = weather_txt
            self._last_snd_rendered = snd_txt
            self.adjust_size_and_position(initial=False)

    def adjust_size_and_position(self, initial=False):
        self.root.update_idletasks()
        req_w = self.frame.winfo_reqwidth() + 12
        req_h = self.frame.winfo_reqheight() + 4
        screen_w = self.root.winfo_screenwidth()

        if initial:
            if self.config.get("x") is None:
                x = (screen_w - req_w) // 2
                y = self.config.get("y", 10)
            else:
                x = self.config["x"]
                y = self.config["y"]
            self.root.geometry(f"{req_w}x{req_h}+{x}+{y}")
            # Config cũ có thể lưu tọa độ màn hình đã tháo → kéo vào desktop ảo
            self.root.after(100, self._clamp_on_screen)
        else:
            cur_w = self.root.winfo_width()
            cur_h = self.root.winfo_height()
            x = self.root.winfo_x()
            y = self.root.winfo_y()
            # CHỈ gọi geometry khi kích thước thực sự thay đổi để tránh Windows DWM composite lại liên tục gây giật giật!
            if cur_w != req_w or cur_h != req_h:
                self.root.geometry(f"{req_w}x{req_h}+{x}+{y}")

    def set_text_color(self, color_hex):
        """Màu số giờ cố định. color_hex rỗng / None = dùng màu chữ của giao diện Sáng / Tối."""
        self.config["clock_text_color"] = color_hex or ""
        if color_hex:
            self.config["dynamic_time_color"] = False
        self.time_label.configure(fg=self._clock_text_color())
        self.save_config()

    def pick_custom_color(self):
        col = None
        try:
            col = colorchooser.askcolor(color=self._clock_text_color(), title="Chọn màu chữ")[1]
        finally:
            # askcolor trên Windows hay làm cửa sổ overrideredirect biến mất sau khi đóng
            self.root.after(50, self.ensure_window_visible)
        if col:
            self.set_text_color(col)

    def set_opacity(self, opacity_float):
        self.config["opacity"] = opacity_float
        self._set_window_alpha(opacity_float)  # qua hàm chung để không phá trạng thái tàng hình khi đang xem video
        self.save_config()

    def set_font_size(self, size_int):
        self.config["font_size"] = size_int
        self.time_label.configure(font=self._time_font())
        self.adjust_size_and_position(initial=False)
        self.save_config()

    def toggle_lock(self):
        self.config["locked"] = not self.config["locked"]
        self.save_config()

    def open_startup_settings(self):
        """Bản Microsoft Store: hướng dẫn rồi mở Cài đặt Windows > Ứng dụng > Khởi động."""
        self._safe_messagebox("showinfo", STORE_TEXTS["autostart_title"], STORE_TEXTS["autostart_body"])
        if not open_startup_settings():
            self._safe_messagebox("showwarning", STORE_TEXTS["autostart_title"], STORE_TEXTS["autostart_open_failed"])

    def toggle_windows_autostart(self):
        """Bật/tắt khởi động cùng Windows từ context menu — có feedback khi fail."""
        if is_msix_packaged():
            self.open_startup_settings()
            return
        want = not is_start_with_windows()
        ok = set_start_with_windows(want)
        actual = is_start_with_windows()
        if not ok or actual != want:
            self._safe_messagebox(
                "showerror",
                "Khởi động cùng Windows",
                "Không cập nhật được autostart.\nPath app có thể đã đổi hoặc không ghi được Registry.",
            )
        else:
            self._safe_messagebox(
                "showinfo",
                "Khởi động cùng Windows",
                "Đã bật tự khởi động cùng Windows!" if want else "Đã tắt tự khởi động cùng Windows!",
            )

    def _on_window_mapped(self):
        """Sau deiconify: ẩn taskbar rồi gắn lại click-through (nếu có) cho đúng hit-test."""
        try:
            hide_from_taskbar(self.root)
        except Exception:
            pass
        if getattr(self, "_pending_click_through", False) or self.config.get("click_through", False):
            self.apply_click_through(True)
            self._pending_click_through = False
        self.apply_capture_privacy()

    def _on_f8_hotkey(self):
        """Hotkey F8 toàn cục — có debounce để không đảo trạng thái 2 lần liên tiếp."""
        now_ts = time.time()
        if now_ts - getattr(self, "_click_through_toggle_ts", 0) < 0.25:
            return
        self.toggle_click_through()

    def toggle_click_through(self):
        self._click_through_toggle_ts = time.time()
        new_val = not self.config.get("click_through", False)
        self.config["click_through"] = new_val

        # Loại trừ tương hỗ: Nếu bật Xuyên chuột thì bắt buộc tắt Tự làm mờ
        if new_val and self.config.get("auto_hide", False):
            self.config["auto_hide"] = False
            self._set_window_alpha(self.config.get("opacity", 0.90))

        ok = self.apply_click_through(new_val)
        # Nếu Win32 không áp được style, rollback config để UI/menu không nói dối
        if not ok:
            self.config["click_through"] = not new_val
            try:
                self.apply_click_through(not new_val)
            except Exception:
                pass
        elif new_val:
            # Đợi hotkey thread đăng ký xong rồi mới cảnh báo (tránh race lúc mới start)
            self.root.after(400, self._warn_if_f8_unavailable)

        self.save_config()

    def _warn_if_f8_unavailable(self):
        """Cảnh báo một lần nếu đang xuyên chuột mà F8 bị app khác chiếm — tránh kẹt không tắt được."""
        if not self.config.get("click_through", False):
            return
        if getattr(self.hotkey_mgr, "f8_registered", False):
            return
        if getattr(self, "_warned_f8_missing", False):
            return
        self._warned_f8_missing = True
        self._safe_messagebox(
            "showwarning",
            "Xuyên chuột",
            "Đã bật xuyên chuột nhưng phím F8 đang bị app khác chiếm.\n"
            "Muốn tắt lại: sửa \"click_through\": false trong file cấu hình rồi mở lại app.",
        )

    def apply_click_through(self, enable):
        try:
            hwnd = self.root.winfo_id()
            ok = set_click_through(hwnd, enable)
            # Giữ alpha (LAYERED); không retry SetWindowPos liên tục — dễ đơ mascot
            self._set_window_alpha(self._full_opacity())
            try:
                self.update_mascot_sprite(force=True)
            except Exception:
                pass
            return bool(ok) or (bool(enable) == is_click_through_active(hwnd))
        except Exception:
            return False

    def reset_to_top_center(self):
        self.root.update_idletasks()
        w = self.frame.winfo_reqwidth() + 12
        h = self.frame.winfo_reqheight() + 4
        sw = self.root.winfo_screenwidth()
        self.config["x"] = (sw - w) // 2
        self.config["y"] = 10
        self.root.geometry(f"{w}x{h}+{self.config['x']}+{self.config['y']}")
        self.save_config()

    def reset_to_top_right(self):
        self.root.update_idletasks()
        w = self.frame.winfo_reqwidth() + 12
        h = self.frame.winfo_reqheight() + 4
        sw = self.root.winfo_screenwidth()
        self.config["x"] = sw - w - 20
        self.config["y"] = 10
        self.root.geometry(f"{w}x{h}+{self.config['x']}+{self.config['y']}")
        self.save_config()

    def reset_to_top_left(self):
        self.root.update_idletasks()
        w = self.frame.winfo_reqwidth() + 12
        h = self.frame.winfo_reqheight() + 4
        self.config["x"] = 20
        self.config["y"] = 10
        self.root.geometry(f"{w}x{h}+{self.config['x']}+{self.config['y']}")
        self.save_config()

    def reset_to_bottom_center(self):
        self.root.update_idletasks()
        w = self.frame.winfo_reqwidth() + 12
        h = self.frame.winfo_reqheight() + 4
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()
        self.config["x"] = (sw - w) // 2
        self.config["y"] = sh - h - 50
        self.root.geometry(f"{w}x{h}+{self.config['x']}+{self.config['y']}")
        self.save_config()

    def quit_app(self):
        self._is_closing = True
        try:
            self._close_mascot_bubble()
        except Exception:
            pass
        # 1. Ẩn cửa sổ ngay tức thì để không bị đơ trên màn hình
        try:
            self.root.withdraw()
        except Exception:
            pass

        # 2. Lưu lại cấu hình và tọa độ trước khi hủy
        try:
            self.save_config()
        except Exception:
            pass

        # 3. Tắt âm thanh nền, chuông và trình phát YouTube
        try:
            self.youtube.shutdown()
        except Exception:
            pass
        try:
            self.focus_sound_mgr.stop()
            sound_mgr.stop_alarm()
        except Exception:
            pass

        # 4. Hủy đăng ký Global Hotkey Win32
        try:
            self.hotkey_mgr.stop()
        except Exception:
            pass

        # 4b. Ghi số liệu "Lương của tôi đi đâu?" & sổ giờ đến / về
        for tracker in (self.usage, self.journal):
            try:
                tracker.flush()
            except Exception:
                pass

        # 5. Hủy cửa sổ Tkinter
        try:
            self.root.destroy()
        except Exception:
            pass

        # 6. Thoát ngay lập tức (tránh Python runtime bị giật lag khi dọn dẹp các daemon thread)
        os._exit(0)
