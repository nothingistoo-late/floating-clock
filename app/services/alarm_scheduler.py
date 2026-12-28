"""
Các việc "tới giờ thì nhắc": báo thức, mốc giờ mục tiêu / tan làm, nhắc uống nước.
Chỉ quyết định CÓ nhắc hay không; chuông & hộp thoại do cửa sổ chính lo.
"""
import time
from datetime import datetime, timedelta

from app.core.salary_calculator import is_scheduled_workday
from app.core.work_schedule import at_time, departure_info
from app.messages import ALERT_MESSAGES

SNOOZE_MINUTES = 5
SNOOZE_ID = "__snooze__"


def is_snooze(alarm):
    return bool(alarm.get("is_snooze") or alarm.get("id") == SNOOZE_ID)


class AlarmScheduler:
    # Máy sleep / treo lâu: chỉ bù các báo thức lỡ trong tối đa ngần này phút (tránh réo dồn báo thức cũ)
    CATCHUP_MINUTES = 10

    def __init__(self, config):
        self.config = config
        self._last_minute = None

    def due_minutes(self, now):
        """
        Các mốc "HH:MM" cần xét kể từ lần kiểm tra trước đến phút hiện tại.
        - Mỗi phút chỉ xét đúng 1 lần (không kêu lại trong cùng phút).
        - Bị lỡ phút nào (sleep, treo UI, máy lag) thì bù lại, tối đa CATCHUP_MINUTES phút.
        - Lần đầu chạy app: chỉ xét phút hiện tại (không réo báo thức đã qua trước khi mở app).
        """
        current = now.replace(second=0, microsecond=0)
        last, self._last_minute = self._last_minute, current
        if last == current:
            return []
        if last is None or current < last:
            return [current.strftime("%H:%M")]   # lần đầu, hoặc giờ hệ thống bị chỉnh lùi
        missed = int((current - last).total_seconds() // 60)
        count = min(missed, self.CATCHUP_MINUTES)
        return [(current - timedelta(minutes=i)).strftime("%H:%M") for i in range(count - 1, -1, -1)]

    def pop_due(self, now):
        """
        (danh sách báo thức cần kêu, config có đổi không).
        Báo thức 1 lần thì tắt sau khi kêu; báo lại (snooze) thì gỡ hẳn khỏi danh sách.
        """
        minutes = self.due_minutes(now)
        if not minutes:
            return [], False
        alarms = self.config.get("alarms", [])
        due = [a for a in alarms if a.get("enabled", False) and a.get("time") in minutes]
        changed = False
        for alarm in due:
            if alarm.get("repeat", True):
                continue
            if is_snooze(alarm):
                alarms.remove(alarm)
            else:
                alarm["enabled"] = False
            changed = True
        return due, changed

    def snooze(self, alarm, now=None):
        """Báo lại sau 5 phút. Chỉ giữ 1 mục báo lại (ghi đè thay vì thêm mãi)."""
        # Tên gốc: báo lại nhiều lần vẫn chỉ "(Báo lại 5p) <tên gốc>", không dài dần
        base = alarm.get("snooze_base_label") or alarm.get("label", "Báo thức")
        entry = {
            "id": SNOOZE_ID,
            "time": ((now or datetime.now()) + timedelta(minutes=SNOOZE_MINUTES)).strftime("%H:%M"),
            "label": ALERT_MESSAGES["alarm_snooze_label"].format(label=base),
            "enabled": True, "repeat": False, "is_snooze": True, "snooze_base_label": base,
        }
        alarms = self.config.setdefault("alarms", [])
        existing = next((a for a in alarms if is_snooze(a)), None)
        if existing:
            existing.update(entry)
        else:
            alarms.append(entry)

    def next_upcoming(self, now):
        """Báo thức sắp tới: gần nhất trong hôm nay, hết thì cái sớm nhất của ngày mai."""
        active = [a for a in self.config.get("alarms", []) if a.get("enabled", False) and a.get("time")]
        if not active:
            return None
        current = now.strftime("%H:%M")
        return min(active, key=lambda a: (str(a["time"]) < current, str(a["time"])))


class TargetTimeWatcher:
    """Mốc giờ mục tiêu: giờ tan làm (tự lặp mỗi ngày làm) hoặc 1 mốc tuỳ ý (báo 1 lần rồi tắt)."""

    LATE_SEC = 600      # cho phép bắt kịp tối đa 10 phút sau mốc (máy sleep / lag)

    def __init__(self, config):
        self.config = config
        self._last_work_alert = None

    def check(self, now):
        """Tới mốc → (giờ "HH:MM", nhãn, config có đổi không); chưa tới → None."""
        if not self.config.get("target_time_active", False):
            return None
        # Chỉ tin cờ target_time_is_work, không đoán theo nhãn "Tan làm"
        # (tránh ghi đè mốc tùy chỉnh có nhãn bắt đầu bằng "Tan làm")
        is_work = bool(self.config.get("target_time_is_work", True))
        if is_work:
            # Chủ nhật, ngày lễ, thứ 7 nghỉ (theo Lịch đi làm khi bật lương) → không có ca, không báo tan làm
            if self._last_work_alert == now.date() or not is_scheduled_workday(now, self.config):
                return None
            target, day_name = departure_info(self.config, now)
            label = f"Tan làm ({day_name})"
        else:
            target = self.config.get("target_time_str", "17:45:00")
            label = self.config.get("target_time_label", "Tan làm")
        try:
            diff = (at_time(now, target, "17:45:00") - now).total_seconds()
        except ValueError:
            return None      # giờ trong config bị sửa sai định dạng
        if not -self.LATE_SEC <= diff <= 1:
            return None
        if is_work:
            self._last_work_alert = now.date()
        else:
            self.config["target_time_active"] = False
        return str(target)[:5], label, not is_work


class WaterReminder:
    DEFAULT_MIN = 45

    def __init__(self, config, clock=time.monotonic):
        self.config = config
        self._clock = clock
        self._last = clock()

    def due(self):
        """Tới lượt nhắc uống nước chưa (trả True thì tính lại từ đầu)."""
        cfg = self.config.get("water_reminder", {})
        if not cfg.get("enabled", True):
            return False
        try:
            interval = max(1.0, float(cfg.get("interval_min", self.DEFAULT_MIN))) * 60
        except (TypeError, ValueError):
            interval = self.DEFAULT_MIN * 60
        if self._clock() - self._last < interval:
            return False
        self._last = self._clock()
        return True
