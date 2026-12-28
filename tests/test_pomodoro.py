"""
Kiểm thử Pomodoro (app/services/pomodoro.py):
- Bấm "Bỏ qua" / "Đặt lại" lúc dialog hết phiên còn mở không cộng số vòng 2 lần, không chạy lại giai đoạn
- Số phút trong config sửa tay (0, âm, chuỗi, quá lớn) vẫn ra thời lượng hợp lệ
- Đổi thời lượng khi chưa bấm chạy thì đồng hồ nhận ngay thời lượng mới
"""
import unittest

from app.services.pomodoro import Pomodoro
from tests.helpers import FakeClock


def _make_pomodoro(**config):
    cfg = {"pomo_work_min": 25, "pomo_break_min": 5, "pomo_long_break_min": 15, "pomo_cycles": 4}
    cfg.update(config)
    return Pomodoro(cfg, clock=FakeClock())


class PomodoroStageTests(unittest.TestCase):
    def _finish_stage(self, pomo):
        """Chạy hết giai đoạn hiện tại. Trả mã lượt để tắt hộp thoại (giống Alerts giữ lại lúc mở hộp thoại)."""
        pomo.running = True
        pomo.remaining = 0
        self.assertTrue(pomo.tick())
        return pomo.generation

    def test_complete_work_moves_to_break_and_waits_for_dialog(self):
        pomo = _make_pomodoro()
        generation = self._finish_stage(pomo)
        self.assertEqual((pomo.stage, pomo.cycle_count, pomo.running), ("break", 1, False))
        self.assertEqual(pomo.remaining, 5 * 60)
        self.assertFalse(pomo.tick())          # hộp thoại còn mở: không báo hết phiên thêm lần nữa
        pomo.resume_after_alert(generation)
        self.assertTrue(pomo.running)

    def test_waiting_for_dialog_is_not_deducted(self):
        pomo = _make_pomodoro()
        generation = self._finish_stage(pomo)
        pomo._clock.advance(90)                # người dùng đi vắng 90 giây mới tắt hộp thoại
        pomo.resume_after_alert(generation)
        pomo._clock.advance(1)
        pomo.tick()
        self.assertEqual(pomo.remaining, 5 * 60 - 1)

    def test_skip_while_dialog_open_counts_cycle_once(self):
        pomo = _make_pomodoro()
        generation = self._finish_stage(pomo)
        pomo.skip()                            # bỏ qua giờ nghỉ → vào làm luôn
        self.assertEqual((pomo.stage, pomo.cycle_count), ("work", 1))
        pomo.remaining = 600                   # đã làm được một lúc
        pomo.resume_after_alert(generation)    # tắt dialog cũ: không được đổi giai đoạn / nạp lại thời lượng
        self.assertEqual((pomo.stage, pomo.cycle_count, pomo.remaining), ("work", 1, 600))

    def test_paused_stage_is_not_started_by_old_dialog(self):
        pomo = _make_pomodoro()
        generation = self._finish_stage(pomo)
        pomo.skip()
        pomo.toggle()                          # người dùng tự tạm dừng phiên mới
        pomo.resume_after_alert(generation)
        self.assertFalse(pomo.running)

    def test_reset_while_dialog_open_then_dismiss_starts_break(self):
        pomo = _make_pomodoro()
        generation = self._finish_stage(pomo)
        pomo.reset()
        pomo.resume_after_alert(generation)
        self.assertEqual((pomo.stage, pomo.cycle_count, pomo.running), ("break", 1, True))

    def test_long_break_after_configured_cycles(self):
        pomo = _make_pomodoro(pomo_cycles=2)
        self._finish_stage(pomo)          # vòng 1 → nghỉ ngắn
        self._finish_stage(pomo)          # hết nghỉ → làm
        self._finish_stage(pomo)          # vòng 2 → nghỉ dài
        self.assertEqual((pomo.stage, pomo.cycle_count), ("long_break", 2))
        self.assertEqual(pomo.remaining, 15 * 60)

    def test_stage_seconds_clamps_bad_config(self):
        cases = {0: 60, -5: 60, 999: 120 * 60, "50": 50 * 60, "abc": 25 * 60, None: 25 * 60, 30.7: 30 * 60}
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(_make_pomodoro(pomo_work_min=raw).stage_seconds("work"), expected)
        self.assertEqual(_make_pomodoro(pomo_break_min=500).stage_seconds("break"), 60 * 60)

    def test_new_duration_applies_only_to_untouched_stage(self):
        pomo = _make_pomodoro()
        old = pomo.stage_seconds()
        pomo.config["pomo_work_min"] = 50
        pomo.apply_durations(old)
        self.assertEqual(pomo.remaining, 50 * 60)

        pomo.remaining = 1234.5           # đang tạm dừng giữa phiên → giữ nguyên
        old = pomo.stage_seconds()
        pomo.config["pomo_work_min"] = 40
        pomo.apply_durations(old)
        self.assertEqual(pomo.remaining, 1234.5)


if __name__ == "__main__":
    unittest.main()
