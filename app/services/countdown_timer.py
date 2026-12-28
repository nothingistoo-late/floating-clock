"""
Đếm ngược (Timer): chỉ giữ trạng thái & phép tính, không đụng giao diện.
Dùng đồng hồ monotonic nên không bị nhảy khi Windows đồng bộ lại giờ hệ thống (NTP) hay đổi múi giờ.
"""
import time


class CountdownTimer:
    DEFAULT_SEC = 300

    def __init__(self, duration=DEFAULT_SEC, remaining=DEFAULT_SEC, state="stopped", clock=time.monotonic):
        self._clock = clock
        self.duration = duration
        self.remaining = remaining
        self.state = state            # "running" | "paused" | "stopped"
        self._last_tick = clock()

    @property
    def running(self):
        return self.state == "running"

    def set_duration(self, seconds):
        self.duration = self.remaining = seconds
        self.state = "stopped"

    def start(self):
        # Start khi đã về 0 phải nạp lại thời lượng, nếu không tick kế tiếp lại báo hết giờ
        if self.remaining <= 0:
            self.remaining = max(1, int(self.duration) or self.DEFAULT_SEC)
        self.state = "running"
        self._last_tick = self._clock()

    def pause(self):
        self.state = "paused"

    def reset(self):
        self.state = "stopped"
        self.remaining = self.duration

    def tick(self):
        """Trừ thời gian đã trôi qua. Trả True đúng 1 lần khi vừa hết giờ."""
        if not self.running:
            return False
        now = self._clock()
        self.remaining -= now - self._last_tick
        self._last_tick = now
        if self.remaining > 0:
            return False
        self.remaining = 0
        self.state = "stopped"
        return True
