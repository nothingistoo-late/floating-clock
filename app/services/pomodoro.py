"""
Pomodoro: máy trạng thái Tập trung → Nghỉ ngắn / Nghỉ dài → Tập trung; không đụng giao diện.

Hết một giai đoạn thì chuyển sang giai đoạn kế NGAY nhưng chưa chạy, chờ người dùng tắt hộp thoại
(resume_after_alert). Nhờ vậy bấm "Bỏ qua" / "Đặt lại" lúc hộp thoại còn mở sẽ tác động lên giai đoạn mới:
không cộng số vòng 2 lần, không chạy lại giai đoạn từ đầu.
"""
import time

from app.constants import POMO_DURATION_LIMITS


class Pomodoro:
    def __init__(self, config, clock=time.monotonic):
        self.config = config
        self._clock = clock
        self.running = False
        self.stage = "work"
        self.remaining = self.stage_seconds("work")
        self.cycle_count = 0
        # Tăng mỗi lần chuyển giai đoạn: hộp thoại hết phiên cũ không được bật chạy giai đoạn người dùng đã tự đổi
        self.generation = 0
        self._last_tick = clock()

    def stage_seconds(self, stage=None):
        """
        Thời lượng (giây) của giai đoạn `stage` (mặc định: giai đoạn hiện tại).
        Đọc phòng thủ: config sửa tay thành chuỗi / số âm / số quá lớn vẫn ra số phút hợp lệ.
        """
        key, default, max_min = POMO_DURATION_LIMITS.get(stage or self.stage, POMO_DURATION_LIMITS["work"])
        try:
            minutes = int(float(self.config.get(key, default)))
        except (TypeError, ValueError, OverflowError):
            minutes = default
        return max(1, min(max_min, minutes)) * 60

    def cycles(self):
        """Sau bao nhiêu phiên tập trung thì nghỉ dài."""
        try:
            return max(1, int(self.config.get("pomo_cycles", 4) or 4))
        except (TypeError, ValueError):
            return 4

    def apply_durations(self, old_stage_sec):
        """
        Vừa đổi thời lượng ở Bảng điều khiển: giai đoạn chưa bấm chạy lần nào (còn nguyên thời lượng cũ)
        nhận ngay thời lượng mới, không bắt người dùng phải bấm "Đặt lại" mới thấy.
        Phiên đang chạy / đang tạm dừng giữa chừng thì giữ nguyên.
        """
        if not self.running and abs(self.remaining - old_stage_sec) < 0.001:
            self.remaining = self.stage_seconds()

    def toggle(self):
        # Không cho chạy với 0 giây (tick kế tiếp sẽ báo hết phiên thêm lần nữa và cộng sai số vòng)
        if not self.running and self.remaining <= 0:
            return
        self.running = not self.running
        self._last_tick = self._clock()

    def reset(self):
        self.running = False
        self.remaining = self.stage_seconds()

    def enter(self, stage, run=True):
        """Chuyển sang giai đoạn `stage` với đủ thời lượng (run=False: chờ người dùng bấm chạy)."""
        self.stage = stage
        self.remaining = self.stage_seconds(stage)
        self.running = run
        self.generation += 1
        # Đặt lại mốc tick: nếu không, thời gian chờ bấm hộp thoại / lúc tạm dừng bị trừ oan vào phiên mới
        self._last_tick = self._clock()

    def _advance(self, run):
        """Kết thúc giai đoạn hiện tại → sang giai đoạn kế."""
        if self.stage == "work":
            self.cycle_count += 1
            self.enter("long_break" if self.cycle_count % self.cycles() == 0 else "break", run)
        else:
            self.enter("work", run)

    def skip(self):
        """Bỏ qua giai đoạn hiện tại, chạy luôn giai đoạn kế."""
        self._advance(run=True)

    def tick(self):
        """Trừ thời gian đã trôi qua. Trả True đúng 1 lần khi vừa hết giai đoạn (đã chuyển sang giai đoạn kế)."""
        if not self.running:
            return False
        now = self._clock()
        self.remaining -= now - self._last_tick
        self._last_tick = now
        if self.remaining > 0:
            return False
        self._advance(run=False)
        return True

    def resume_after_alert(self, generation):
        """
        Tắt hộp thoại hết phiên → chạy giai đoạn kế tiếp. Bỏ qua nếu trong lúc hộp thoại mở người dùng
        đã tự chuyển giai đoạn (Bỏ qua, Bắt đầu phiên mới) hoặc đã bấm chạy.
        """
        if generation == self.generation and not self.running:
            self.running = True
            self._last_tick = self._clock()
