"""
Usage Tracker — "Lương của tôi đi đâu?": cứ ~5 giây xem cửa sổ đang dùng là gì, cộng giờ vào nhãn tương ứng.

- Chỉ đếm khi: người dùng đã BẬT, đang trong giờ được trả lương (hoặc đang tăng ca), và có dùng máy
  (rời chuột / phím quá idle_min phút thì thôi — trừ xem video / họp).
- Gọi tick() từ vòng lặp chính của app (luồng Tk) — mỗi lần chỉ vài lệnh Win32 rất nhẹ.
- Ghi file usage_stats.json mỗi phút và lúc thoát app.
- Nhắc "lướt quá đà": lướt liên tục quá slack_alert_min phút → để sẵn 1 lời nhắc, app lấy bằng pop_slack_alert().
"""
import os
import time

from app.config import DATA_DIR
from app.core import win32_activity
from app.core.app_usage import IDLE_EXEMPT_LABELS, SELF_EXE, SlackStreak, UsageStore, classify

USAGE_FILE = os.path.join(DATA_DIR, "usage_stats.json")


class UsageTracker:
    SAMPLE_SEC = 5          # bao lâu lấy mẫu 1 lần
    MAX_GAP_SEC = 15        # lâu hơn mức này giữa 2 lần (máy ngủ, app bị treo) → chỉ tính 1 nhịp
    FLUSH_SEC = 60          # bao lâu ghi file 1 lần
    VIDEO_IDLE_SEC = 30 * 60
    SLACK_ALERT_MIN_DEFAULT = 15

    def __init__(self, config, store=None, probe=None, idle_probe=None, clock=time.monotonic,
                 describe=None, self_activity=None):
        self.config = config
        self.store = store or UsageStore(USAGE_FILE)
        self._probe = probe or win32_activity.get_foreground_app
        # Đặt tên cho app lạ theo mô tả trong file .exe — chỉ khi đọc cửa sổ thật (test tự truyền probe)
        self._describe = describe or (win32_activity.describe_exe if probe is None else None)
        self._idle_probe = idle_probe or win32_activity.get_idle_seconds
        # Cửa sổ đang dùng là chính đồng hồ → hỏi app đang làm gì (vd video YouTube trên đồng hồ đang phát)
        # → (nhãn, nhóm) hoặc None (không tính)
        self._self_activity = self_activity
        self._clock = clock
        self._last_sample = None
        self._last_flush = clock()
        self.current = None   # (nhãn, nhóm) lần lấy mẫu gần nhất — để hộp thoại hiện "Đang dùng: ..."
        self.slack = SlackStreak()
        self._slack_alert = None   # (nhãn, giây lướt liên tục) chờ app hiện bong bóng nhắc

    # ---------------- Cài đặt ----------------
    @property
    def settings(self):
        return self.config.setdefault("usage_tracking", {"enabled": False, "idle_min": 3})

    @property
    def enabled(self):
        return bool(self.settings.get("enabled", False))

    def set_enabled(self, value):
        self.settings["enabled"] = bool(value)
        self._last_sample = None
        self.slack.reset()
        if not value:
            self.current = None
            self._slack_alert = None
            self.flush()

    @property
    def slack_alert_enabled(self):
        return bool(self.settings.get("slack_alert", True))

    def set_slack_alert(self, value):
        self.settings["slack_alert"] = bool(value)
        self.slack.reset()
        self._slack_alert = None

    def slack_alert_minutes(self):
        try:
            return int(max(5, min(120, float(self.settings.get("slack_alert_min", self.SLACK_ALERT_MIN_DEFAULT)))))
        except (TypeError, ValueError):
            return self.SLACK_ALERT_MIN_DEFAULT

    def pop_slack_alert(self):
        """Lấy (nhãn, giây lướt liên tục) nếu vừa vượt mốc nhắc — lấy xong là xóa."""
        alert, self._slack_alert = self._slack_alert, None
        return alert

    def _idle_limit(self):
        try:
            return max(1.0, min(60.0, float(self.settings.get("idle_min", 3)))) * 60
        except (TypeError, ValueError):
            return 180.0

    # ---------------- Vòng lặp ----------------
    def tick(self, now, is_paid_time):
        """
        Gọi thường xuyên (vd: mỗi vòng update_loop). Tự giãn ra SAMPLE_SEC giây mới lấy mẫu 1 lần.
        :param now: datetime hiện tại (để biết cộng vào ngày nào)
        :param is_paid_time: lúc này có đang được trả lương không (xem app_usage.is_paid_moment) —
                             bool, hoặc hàm () → bool (chỉ gọi khi tới lượt lấy mẫu, đỡ tốn công)
        """
        mono = self._clock()
        if not self.enabled:
            return
        if self._last_sample is not None and mono - self._last_sample < self.SAMPLE_SEC:
            return
        elapsed = self.SAMPLE_SEC if self._last_sample is None else mono - self._last_sample
        if elapsed > self.MAX_GAP_SEC:
            elapsed = self.SAMPLE_SEC
        self._last_sample = mono

        if callable(is_paid_time):
            is_paid_time = is_paid_time()
        if is_paid_time:
            self._sample(now, elapsed)
        else:
            self.current = None
            self.slack.reset()
        if self.store.dirty and mono - self._last_flush >= self.FLUSH_SEC:
            self.flush()

    def _sample(self, now, elapsed):
        exe, title = self._probe()
        if exe == SELF_EXE:
            result = self._self_activity() if self._self_activity is not None else None
        else:
            result = classify(exe, title, self._describe)
        if result is None:          # màn hình khóa...
            self.current = None
            self.slack.reset()
            return
        label, cat = result
        idle = self._idle_probe()
        limit = self.VIDEO_IDLE_SEC if label in IDLE_EXEMPT_LABELS else self._idle_limit()
        if idle >= limit:
            self.current = None
            self.slack.reset()
            return
        self.current = result
        self.store.add(now.date(), label, cat, elapsed)
        if self.slack_alert_enabled:
            alert = self.slack.feed(label, cat, elapsed, self.slack_alert_minutes() * 60)
            if alert:
                self._slack_alert = alert

    def flush(self):
        self._last_flush = self._clock()
        if self.store.dirty:
            self.store.save()

    def clear_all(self):
        self.store.clear()
        self.slack.reset()
        self.flush()
