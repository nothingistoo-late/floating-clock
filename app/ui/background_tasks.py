"""
Việc chạy nền mỗi giây, không thuộc riêng dòng nào trên đồng hồ:
đếm giờ dùng app, sổ giờ đến / về, huy hiệu, heo đất mục tiêu, đổi câu động viên, tải lại thời tiết.
Mỗi việc lỗi riêng thì ghi log, không kéo sập các việc còn lại.
"""
import random
import time
from datetime import datetime

from app.core.app_usage import CAT_FUN, fmt_duration, fmt_money, is_paid_moment, money_for
from app.core.logger import log_exception_throttled
from app.core.salary_calculator import is_scheduled_workday
from app.core.savings_goals import GoalProgress, get_goals, goals_settings, save_goals
from app.core.work_profile import BADGE_NAMES, unlock_new_badges
from app.core.work_schedule import departure_info, quote_context
from app.messages import GOALS_TEXTS, PROFILE_TEXTS, USAGE_TEXTS


class BackgroundTasks:
    FIRST_BADGE_CHECK_SEC, BADGE_CHECK_SEC = 20, 600
    GOAL_ROTATE_SEC = 8             # Pro có nhiều mục tiêu → xoay vòng trên đồng hồ
    QUOTE_OFFLINE_SEC = 45          # đổi câu động viên có sẵn; dùng AI thì theo số phút người dùng đặt
    QUOTE_CLICK_GAP_SEC = 1.0       # chống gọi AI dồn dập khi bấm nhanh
    WEATHER_RETRY_SEC = 120         # chưa tải được lần nào (mở máy chưa có mạng) → thử lại sớm

    def __init__(self, app):
        self.app = app
        self.config = app.config
        self.goal_progress = GoalProgress(app.config)
        self._next_badge_check = time.monotonic() + self.FIRST_BADGE_CHECK_SEC
        self._last_quote = self._last_quote_request = time.monotonic()
        self._last_weather = 0.0

    def tick(self, now):
        for name, task in (
            ("UsageTracker", self._tick_usage), ("JournalTracker", self._tick_journal), ("Badges", self._tick_badges),
            ("Goals", self._check_goals_done), ("Quote", self._tick_quote), ("Weather", self._tick_weather),
        ):
            try:
                task(now)
            except Exception:
                log_exception_throttled(source=name)

    # ---------------- Giờ dùng app & sổ giờ đến / về ----------------
    def _workday(self):
        return self.config.get("work_departure", {})

    def _is_paid_moment(self, now):
        """Lúc này có đang trong giờ được trả lương không (giờ làm trừ nghỉ trưa, hoặc đang tăng ca)."""
        work = self._workday()
        return is_paid_moment(now, work.get("start_time", "08:30"), departure_info(self.config, now)[0],
                              work.get("lunch_start", "12:00"), work.get("lunch_end", "13:15"),
                              workday=is_scheduled_workday(now, self.config),
                              ot_active=bool(self.app.view.salary.get("ot_active")))

    def self_activity(self):
        """
        Đang dùng chính đồng hồ: video YouTube trên đồng hồ đang phát → tính là "YouTube"
        (mpv vẽ vào cửa sổ của app nên Windows báo cửa sổ đang dùng là đồng hồ). Còn lại → không tính.
        """
        youtube = self.app.youtube
        if youtube.is_active() and not (youtube.player.status or {}).get("paused"):
            return "YouTube", CAT_FUN
        return None

    def _tick_usage(self, now):
        self.app.usage.tick(now, lambda: self._is_paid_moment(now))
        alert = self.app.usage.pop_slack_alert()
        if alert:
            self._show_slack_alert(*alert)

    def _tick_journal(self, now):
        self.app.journal.tick(now, lambda: (self._workday().get("start_time", "08:30"),
                                            departure_info(self.config, now)[0][:5],
                                            is_scheduled_workday(now, self.config)))

    def _show_slack_alert(self, label, seconds):
        """Mèo nhắc "lướt quá đà": có lương (và không bật Che số tiền) thì nói luôn số tiền đã "bay"."""
        salary = self.config.get("salary", {})
        shown = salary.get("enabled", False) and not salary.get("hidden", False)
        money = money_for(seconds, self.app.view.salary.get("minute_rate")) if shown else None
        text = random.choice(USAGE_TEXTS["slack_alert_money" if money else "slack_alert_time"])
        self.app.mascot.say(text.format(label=label, time=fmt_duration(seconds), money=fmt_money(money or 0)),
                            duration_ms=7000)

    # ---------------- Huy hiệu ----------------
    def _tick_badges(self, _now):
        """Xét huy hiệu mới (Hồ sơ công sở) rồi chúc mừng. Bản miễn phí cũng mở được, xem bộ sưu tập thì cần Pro."""
        if time.monotonic() < self._next_badge_check:
            return
        self._next_badge_check = time.monotonic() + self.BADGE_CHECK_SEC
        new = unlock_new_badges(self.config, self.app.journal.journal, self.app.usage.store)
        if new:
            self.app.save_config()
            key = "badge_toast" if self.app.license.is_pro else "badge_toast_free"
            self.app.mascot.say(PROFILE_TEXTS[key].format(name=BADGE_NAMES[new[-1]]))

    # ---------------- Heo đất mục tiêu ----------------
    def active_goals(self):
        """Mục tiêu chưa đầy heo (bản miễn phí chỉ dùng mục tiêu đầu tiên)."""
        goals = [g for g in get_goals(self.config) if not g["done"]]
        return goals if self.app.license.is_pro else goals[:1]

    def progress_of(self, goal, now=None):
        return self.goal_progress.progress(goal, (now or datetime.now()).date(), self.app.view.salary)

    def goal_on_clock(self):
        """(tên, %) của mục tiêu đang hiện trên đồng hồ, không có → None."""
        if not (self.config.get("salary", {}).get("enabled", False)
                and goals_settings(self.config).get("show_on_clock", True)):
            return None
        goals = self.active_goals()
        if not goals:
            return None
        goal = goals[int(time.time() // self.GOAL_ROTATE_SEC) % len(goals)]
        return goal["name"], int(self.progress_of(goal)["fraction"] * 100)

    def _check_goals_done(self, now):
        """Mục tiêu vừa đủ tiền → ghi ngày đầy heo, chúc mừng, xét huy hiệu "Heo đầy bụng"."""
        if not self.app.view.salary:
            return
        goals = get_goals(self.config)
        full = [g for g in goals if not g["done"] and self.progress_of(g, now)["fraction"] >= 1.0]
        if full:
            for goal in full:
                goal["done"] = now.date().isoformat()
            save_goals(self.config, goals)
            self.app.save_config()
            self.app.mascot.say(GOALS_TEXTS["done_toast"].format(name=full[0]["name"]))
            self._next_badge_check = 0

    # ---------------- Câu động viên & thời tiết ----------------
    def _quote_interval(self):
        ai = self.config.get("ai_quotes", {})
        if ai.get("enabled", True) and str(ai.get("api_key", "")).strip():
            return max(60, int(ai.get("auto_refresh_min", 15) or 15) * 60)
        return self.QUOTE_OFFLINE_SEC

    def _tick_quote(self, _now):
        if time.monotonic() - self._last_quote > self._quote_interval():
            self.next_quote()

    def next_quote(self):
        if time.monotonic() - self._last_quote_request < self.QUOTE_CLICK_GAP_SEC:
            return
        self._last_quote_request = time.monotonic()

        # Tên tham số phải khớp ai_service (gọi callback bằng is_ai=..., error=...)
        def received(quote, is_ai=False, error=None):
            if quote:
                self._last_quote = time.monotonic()
                self.app.current_quote = quote
                self.app.refresh_view()

        self.app.ai_mgr.fetch_ai_quote(quote_context(datetime.now()), callback=received, dispatcher=self.app.run_on_ui)

    def _tick_weather(self, _now):
        weather = self.config.get("weather", {})
        if not weather.get("enabled", True):
            return
        interval = max(5, weather.get("auto_refresh_min", 30)) * 60
        if not self.app.weather_mgr.current_weather_str:
            interval = min(interval, self.WEATHER_RETRY_SEC)
        if not self._last_weather or time.monotonic() - self._last_weather > interval:
            self._last_weather = time.monotonic()
            self.app.weather_mgr.fetch_weather(callback=lambda text, data: self.app.refresh_view(),
                                               dispatcher=self.app.run_on_ui)
