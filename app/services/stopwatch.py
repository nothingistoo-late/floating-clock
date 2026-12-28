"""Bấm giờ (Stopwatch): trạng thái, ghi vòng và định dạng thời gian; không đụng giao diện."""
import time


def format_elapsed(sec):
    """83.456 → "01:23.45"; từ 1 giờ trở lên → "01:02:03.45"."""
    total = int(sec)
    cs = int((sec - total) * 100)
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}.{cs:02d}" if h else f"{m:02d}:{s:02d}.{cs:02d}"


class Stopwatch:
    def __init__(self, clock=time.monotonic):
        self._clock = clock
        self.running = False
        self.laps = []
        self._start = 0.0
        self._elapsed = 0.0
        self._last_lap = 0.0

    @property
    def elapsed(self):
        return self._clock() - self._start if self.running else self._elapsed

    def start(self):
        if not self.running:
            self._start = self._clock() - self._elapsed
            self.running = True

    def pause(self):
        self._elapsed = self.elapsed
        self.running = False

    def toggle(self):
        if self.running:
            self.pause()
        else:
            self.start()

    def reset(self):
        self.running = False
        self._elapsed = self._last_lap = 0.0
        self.laps.clear()

    def lap(self):
        total = self.elapsed
        if total == 0.0:
            return
        lap_time = total - self._last_lap
        self._last_lap = total
        self.laps.append({
            "lap_time": lap_time, "total_time": total,
            "lap_str": format_elapsed(lap_time), "total_str": format_elapsed(total),
        })
