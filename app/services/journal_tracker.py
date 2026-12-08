"""
Journal Tracker — cứ ~30 giây xem người dùng có đang dùng máy không (chuột / phím trong 2 phút gần đây)
để ghi giờ đến / về vào sổ (WorkJournal) cho "Hồ sơ công sở".

- Chỉ đọc thời điểm bấm phím / rê chuột cuối (GetLastInputInfo) — không đọc app hay nội dung gì.
- Gọi tick() từ vòng lặp chính (luồng Tk); ghi file 5 phút 1 lần và lúc thoát app.
"""
import os
import time

from app.config import DATA_DIR
from app.core import win32_activity
from app.core.work_journal import WorkJournal

JOURNAL_FILE = os.path.join(DATA_DIR, "work_journal.json")


class JournalTracker:
    SAMPLE_SEC = 30
    ACTIVE_IDLE_SEC = 120     # có bấm phím / rê chuột trong 2 phút gần đây = đang dùng máy
    FLUSH_SEC = 300

    def __init__(self, config, journal=None, idle_probe=None, clock=time.monotonic):
        self.config = config
        self.journal = journal or WorkJournal(JOURNAL_FILE)
        self._idle_probe = idle_probe or win32_activity.get_idle_seconds
        self._clock = clock
        self._last_sample = None
        self._last_flush = clock()

    @property
    def settings(self):
        return self.config.setdefault("work_journal", {"enabled": True})

    @property
    def enabled(self):
        return bool(self.settings.get("enabled", True))

    def set_enabled(self, value):
        self.settings["enabled"] = bool(value)
        self._last_sample = None
        if not value:
            self.flush()

    def tick(self, now, schedule):
        """
        schedule: hàm trả về (giờ vào làm "HH:MM", giờ tan làm "HH:MM", hôm nay có phải ngày làm) —
        chỉ gọi khi tới lượt lấy mẫu (gọn cho vòng lặp mỗi 0.1 giây).
        """
        if not self.enabled:
            return
        mono = self._clock()
        if self._last_sample is not None and mono - self._last_sample < self.SAMPLE_SEC:
            return
        self._last_sample = mono
        try:
            idle = self._idle_probe()
        except Exception:
            idle = None
        if idle is not None and idle < self.ACTIVE_IDLE_SEC:
            start, dep, workday = schedule()
            self.journal.record(now, start, dep, workday)
        if self.journal.dirty and mono - self._last_flush >= self.FLUSH_SEC:
            self.flush()

    def flush(self):
        self._last_flush = self._clock()
        if self.journal.dirty:
            self.journal.save()

    def clear_all(self):
        self.journal.clear()
        self.journal.save()
