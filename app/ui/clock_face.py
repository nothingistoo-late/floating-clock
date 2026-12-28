"""
Mặt đồng hồ: với mỗi chế độ, tính ra (chữ số giờ, màu, dòng phụ) tại thời điểm `now`.
Không đụng tới widget nào nên kiểm thử được độc lập; việc vẽ nằm ở app/ui/clock_view.py.
"""
import math
import time
from collections import namedtuple

from app.core.salary_calculator import is_holiday_date, is_scheduled_workday
from app.core.work_schedule import at_time, departure_datetime, departure_info, workday_progress
from app.services.stopwatch import format_elapsed
from app.ui import theme

Face = namedtuple("Face", "time color sub")

TIMER_WARNING_SEC = 10      # đếm ngược còn từ ngần này giây trở xuống thì số giờ nháy màu cảnh báo
TIMER_STATES = {"running": "ĐANG CHẠY", "paused": "TẠM DỪNG"}
POMO_STAGES = {"work": ("TẬP TRUNG", "danger"), "break": ("NGHỈ NGẮN", "success"), "long_break": ("NGHỈ DÀI", "accent")}


def countdown_text(seconds):
    """Số giây còn lại → "MM:SS", từ 1 giờ trở lên → "HH:MM:SS" (làm tròn lên để 0 chỉ hiện khi hết hẳn)."""
    left = max(0, math.ceil(seconds))
    h, m, s = left // 3600, left % 3600 // 60, left % 60
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def static_color(config):
    """Màu số giờ khi không dùng màu động: màu người dùng tự chọn, không thì màu chữ của giao diện."""
    return config.get("clock_text_color") or theme.palette()["text"]


def color_by_remaining(config, seconds):
    """Màu động theo thời gian còn lại: ngưỡng > 6h / > 3h / >= 2h / >= 1h."""
    if not config.get("dynamic_time_color", True):
        return static_color(config)
    hours = max(0.0, seconds / 3600.0)
    for i, (limit, color) in enumerate(theme.time_colors()):
        if hours > limit or (i >= 2 and hours == limit):
            return color
    return theme.palette()["text"]


class ClockFace:
    def __init__(self, config, timer, stopwatch, pomodoro, alarms):
        self.config = config
        self.timer = timer
        self.stopwatch = stopwatch
        self.pomodoro = pomodoro
        self.alarms = alarms
        self._modes = {
            "clock": self._clock, "target_time": self._target_time, "timer": self._timer,
            "stopwatch": self._stopwatch, "pomodoro": self._pomodoro,
        }
        self._clock_color = (None, None)     # (khóa, màu): chỉ tính lại mỗi giây 1 lần

    def render(self, mode, now):
        return self._modes.get(mode, self._clock)(now)

    # ---------------- Đồng hồ ----------------
    def _clock(self, now):
        cfg = self.config
        seconds = ":%S" if cfg.get("show_seconds", True) else ""
        text = now.strftime(f"%I:%M{seconds} %p" if cfg.get("time_format_12h", False) else f"%H:%M{seconds}")
        if cfg.get("show_ms", False):
            text += f".{now.microsecond // 10000:02d}"
        alarm = self.alarms.next_upcoming(now)
        sub = f"ĐỒNG HỒ  ·  BÁO THỨC {alarm['time']}" if alarm else "ĐỒNG HỒ"
        return Face(text, self._departure_color(now), sub)

    def _departure_color(self, now):
        key = (now.replace(microsecond=0), theme.is_dark(), self.config.get("dynamic_time_color", True),
               self.config.get("clock_text_color"))
        if key != self._clock_color[0]:
            color = static_color(self.config)
            # Màu động chỉ có nghĩa vào ngày có ca làm (Chủ nhật / ngày lễ dùng màu chữ cố định)
            if key[2] and is_scheduled_workday(now, self.config):
                try:
                    color = color_by_remaining(self.config, (departure_datetime(self.config, now) - now).total_seconds())
                except ValueError:
                    pass     # giờ tan làm trong config bị sửa sai định dạng
            self._clock_color = (key, color)
        return self._clock_color[1]

    # ---------------- Đếm ngược tới mốc giờ / tan làm ----------------
    def _target_time(self, now):
        cfg = self.config
        if cfg.get("target_time_is_work", True):
            target, day = departure_info(cfg, now)
            label = f"Tan làm ({day})"
            # Chủ nhật / ngày lễ / thứ 7 nghỉ: không có ca → không đếm ngược tới giờ tan làm "ảo"
            if not is_scheduled_workday(now, cfg):
                holiday, name = is_holiday_date(now, cfg)
                return Face("NGHỈ", theme.palette()["success"], f"HÔM NAY NGHỈ  ·  {(name if holiday else day).upper()}")
        else:
            target = cfg.get("target_time_str", "17:45:00")
            label = cfg.get("target_time_label", "Tan làm")

        progress = ""
        try:
            left = (at_time(now, target, "17:45:00") - now).total_seconds()
        except ValueError:
            text, color = "--:--", static_color(cfg)
        else:
            if left <= 0:
                text, color, progress = "00:00:00", theme.palette()["success"], "  ·  100%"
            else:
                text, color = countdown_text(left), color_by_remaining(cfg, left)
                if cfg.get("show_progress", True):
                    progress = f"  ·  {workday_progress(cfg, now):.0f}%"
        return Face(text, color, f"{label.upper()}  ·  {str(target)[:5]}{progress}")

    # ---------------- Đếm ngược / bấm giờ / Pomodoro ----------------
    def _timer(self, _now):
        p, timer = theme.palette(), self.timer
        if timer.running and timer.remaining <= TIMER_WARNING_SEC:
            color = p["danger"] if int(time.monotonic() * 2) % 2 == 0 else p["warn"]
        elif timer.running:
            color = color_by_remaining(self.config, timer.remaining)
        else:
            color = p["warn" if timer.state == "paused" else "text3"]
        state = TIMER_STATES.get(timer.state, "SẴN SÀNG")
        return Face(countdown_text(timer.remaining), color, f"ĐẾM NGƯỢC {timer.duration // 60} PHÚT  ·  {state}")

    def _stopwatch(self, _now):
        watch = self.stopwatch
        if watch.running:
            state, role = "ĐANG CHẠY", "text"
        elif watch.elapsed > 0:
            state, role = "TẠM DỪNG", "warn"
        else:
            state, role = "SẴN SÀNG", "text3"
        laps = f"  ·  {len(watch.laps)} VÒNG" if watch.laps else ""
        return Face(format_elapsed(watch.elapsed), theme.palette()[role], f"BẤM GIỜ  ·  {state}{laps}")

    def _pomodoro(self, _now):
        p, pomo = theme.palette(), self.pomodoro
        left = max(0, math.ceil(pomo.remaining))
        name, role = POMO_STAGES.get(pomo.stage, POMO_STAGES["long_break"])
        # Đang chạy: màu đậm của giai đoạn; tạm dừng: nhạt bớt
        color = p[role] if pomo.running else theme.blend(p[role], p["surface"], 0.55)
        paused = "" if pomo.running else "  ·  TẠM DỪNG"
        return Face(f"{left // 60:02d}:{left % 60:02d}", color,
                    f"POMODORO #{pomo.cycle_count + 1}  ·  {name}{paused}")
