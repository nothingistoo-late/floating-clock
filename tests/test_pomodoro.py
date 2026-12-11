"""
Kiểm thử logic Pomodoro của cửa sổ chính (app/ui/main_window.py) — không cần dựng cửa sổ Tk:
- Bấm "Bỏ qua" / "Đặt lại" lúc dialog hết phiên còn mở không cộng số vòng 2 lần, không chạy lại giai đoạn
- Số phút trong config sửa tay (0, âm, chuỗi, quá lớn) vẫn ra thời lượng hợp lệ
- Đổi thời lượng khi chưa bấm chạy thì đồng hồ nhận ngay thời lượng mới
"""
import types
import unittest
from unittest import mock

import app.ui.main_window as mw

_POMO_METHODS = (
    "pomo_stage_seconds", "apply_pomodoro_durations", "toggle_pomodoro", "reset_pomodoro", "_pomo_cycles",
    "skip_pomodoro_stage", "_enter_pomo_stage", "start_pomodoro_work", "start_pomodoro_break",
    "_resume_pomodoro_after_alert", "trigger_pomodoro_stage_complete",
)


def _make_clock(**config):
    """Đối tượng giả chỉ mang trạng thái + các hàm Pomodoro thật của cửa sổ chính."""
    cfg = {"pomo_work_min": 25, "pomo_break_min": 5, "pomo_long_break_min": 15, "pomo_cycles": 4}
    cfg.update(config)
    clock = types.SimpleNamespace(config=cfg, root=None, pomo_running=False, pomo_stage="work",
                                  pomo_cycle_count=0, pomo_last_tick=0.0, _pomo_gen=0)
    for name in _POMO_METHODS:
        setattr(clock, name, types.MethodType(getattr(mw.FloatingClock, name), clock))
    clock._update_pomo_ctrl_ui = lambda: None
    clock._dialog_closed_then = lambda *cbs: (lambda: [cb() for cb in cbs])
    clock.pomo_remaining = clock.pomo_stage_seconds("work")
    return clock


class PomodoroStageTests(unittest.TestCase):
    def setUp(self):
        self.dismissers = []

        def fake_dialog(_root, _title, _msg, on_dismiss=None, **_kw):
            self.dismissers.append(on_dismiss)

        for target, attr, value in ((mw, "AlertNotificationDialog", fake_dialog),
                                    (mw.sound_mgr, "play_pomo_break", lambda: None)):
            patcher = mock.patch.object(target, attr, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _finish_stage(self, clock):
        clock.pomo_running = True
        clock.pomo_remaining = 0
        clock.trigger_pomodoro_stage_complete()

    def test_complete_work_moves_to_break_and_waits_for_dialog(self):
        clock = _make_clock()
        self._finish_stage(clock)
        self.assertEqual((clock.pomo_stage, clock.pomo_cycle_count, clock.pomo_running), ("break", 1, False))
        self.assertEqual(clock.pomo_remaining, 5 * 60)
        self.dismissers[0]()
        self.assertTrue(clock.pomo_running)

    def test_skip_while_dialog_open_counts_cycle_once(self):
        clock = _make_clock()
        self._finish_stage(clock)
        clock.skip_pomodoro_stage()   # bỏ qua giờ nghỉ → vào làm luôn
        self.assertEqual((clock.pomo_stage, clock.pomo_cycle_count), ("work", 1))
        clock.pomo_remaining = 600    # đã làm được một lúc
        self.dismissers[0]()          # tắt dialog cũ: không được đổi giai đoạn / nạp lại thời lượng
        self.assertEqual((clock.pomo_stage, clock.pomo_cycle_count, clock.pomo_remaining), ("work", 1, 600))

    def test_reset_while_dialog_open_then_dismiss_starts_break(self):
        clock = _make_clock()
        self._finish_stage(clock)
        clock.reset_pomodoro()
        self.dismissers[0]()
        self.assertEqual((clock.pomo_stage, clock.pomo_cycle_count, clock.pomo_running), ("break", 1, True))

    def test_long_break_after_configured_cycles(self):
        clock = _make_clock(pomo_cycles=2)
        self._finish_stage(clock)          # vòng 1 → nghỉ ngắn
        self._finish_stage(clock)          # hết nghỉ → làm
        self._finish_stage(clock)          # vòng 2 → nghỉ dài
        self.assertEqual((clock.pomo_stage, clock.pomo_cycle_count), ("long_break", 2))
        self.assertEqual(clock.pomo_remaining, 15 * 60)

    def test_stage_seconds_clamps_bad_config(self):
        cases = {0: 60, -5: 60, 999: 120 * 60, "50": 50 * 60, "abc": 25 * 60, None: 25 * 60, 30.7: 30 * 60}
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(_make_clock(pomo_work_min=raw).pomo_stage_seconds("work"), expected)
        self.assertEqual(_make_clock(pomo_break_min=500).pomo_stage_seconds("break"), 60 * 60)

    def test_new_duration_applies_only_to_untouched_stage(self):
        clock = _make_clock()
        old = clock.pomo_stage_seconds()
        clock.config["pomo_work_min"] = 50
        clock.apply_pomodoro_durations(old)
        self.assertEqual(clock.pomo_remaining, 50 * 60)

        clock.pomo_remaining = 1234.5  # đang tạm dừng giữa phiên → giữ nguyên
        old = clock.pomo_stage_seconds()
        clock.config["pomo_work_min"] = 40
        clock.apply_pomodoro_durations(old)
        self.assertEqual(clock.pomo_remaining, 1234.5)


if __name__ == "__main__":
    unittest.main()
