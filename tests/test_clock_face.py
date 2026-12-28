"""Kiểm thử mặt đồng hồ, giờ làm trong ngày, nhịp vòng lặp chính và quy đổi tỉ lệ màn hình."""
import unittest
from datetime import datetime
from unittest import mock

from app.core import work_schedule as ws
from app.services.alarm_scheduler import AlarmScheduler
from app.services.countdown_timer import CountdownTimer
from app.services.pomodoro import Pomodoro
from app.services.stopwatch import Stopwatch
from app.ui import dpi
from app.ui.clock_face import ClockFace, countdown_text
from app.ui.main_window import FAST_TICK_MS, IDLE_TICK_MS, POLL_TICK_MS, next_tick_ms
from tests.helpers import FakeClock, make_config

TUESDAY = datetime(2026, 12, 8, 15, 4, 9, 120000)
SUNDAY = datetime(2026, 12, 13, 9, 0)


class WorkScheduleTests(unittest.TestCase):
    def test_departure_by_weekday(self):
        config = make_config()
        self.assertEqual(ws.departure_info(config, TUESDAY), ("17:45:00", "Thứ 3"))
        self.assertEqual(ws.departure_info(config, datetime(2026, 12, 12)), ("16:00:00", "Thứ 7"))
        self.assertEqual(ws.departure_info({}, TUESDAY)[0], "17:45:00")

    def test_progress_is_clamped(self):
        config = make_config()
        self.assertEqual(ws.workday_progress(config, TUESDAY.replace(hour=6)), 0)
        self.assertEqual(ws.workday_progress(config, TUESDAY.replace(hour=22)), 100)
        config["work_departure"]["start_time"] = "99:99"
        self.assertEqual(ws.workday_progress(config, TUESDAY), 0)

    def test_quote_context(self):
        cases = {datetime(2026, 12, 11, 15): "friday", datetime(2026, 12, 12, 9): "saturday",
                 TUESDAY.replace(hour=9): "morning", TUESDAY.replace(hour=12): "lunch",
                 TUESDAY: "afternoon", TUESDAY.replace(hour=17): "leaving_soon", TUESDAY.replace(hour=2): "night"}
        for now, tag in cases.items():
            with self.subTest(now=now):
                self.assertEqual(ws.quote_context(now), tag)


class ClockFaceTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.config = {**make_config(), "alarms": []}
        self.timer = CountdownTimer(300, 300, clock=self.clock)
        self.watch = Stopwatch(self.clock)
        self.pomo = Pomodoro(self.config, self.clock)
        self.face = ClockFace(self.config, self.timer, self.watch, self.pomo, AlarmScheduler(self.config))

    def test_clock_formats(self):
        for options, text in (({}, "15:04:09"), ({"show_seconds": False}, "15:04"), ({"show_ms": True}, "15:04:09.12"),
                              ({"time_format_12h": True}, TUESDAY.strftime("%I:%M:%S %p"))):
            with self.subTest(options=options), mock.patch.dict(self.config, options):
                self.assertEqual(self.face.render("clock", TUESDAY).time, text)

    def test_clock_shows_next_alarm(self):
        self.config["alarms"].append({"time": "16:00", "enabled": True})
        self.assertIn("BÁO THỨC 16:00", self.face.render("clock", TUESDAY).sub)

    def test_countdown_to_departure(self):
        face = self.face.render("target_time", TUESDAY.replace(microsecond=0))
        self.assertEqual(face.time, "02:40:51")
        self.assertTrue(face.sub.startswith("TAN LÀM (THỨ 3)  ·  17:45  ·  "))
        self.assertEqual(self.face.render("target_time", TUESDAY.replace(hour=20)).time, "00:00:00")

    def test_day_off_has_no_fake_countdown(self):
        self.assertEqual(self.face.render("target_time", SUNDAY).time, "NGHỈ")

    def test_broken_custom_target(self):
        self.config.update(target_time_is_work=False, target_time_str="99:99", target_time_label="Họp")
        self.assertEqual(self.face.render("target_time", TUESDAY).time, "--:--")

    def test_timer_stopwatch_pomodoro(self):
        self.assertEqual(self.face.render("timer", TUESDAY)[0::2], ("05:00", "ĐẾM NGƯỢC 5 PHÚT  ·  SẴN SÀNG"))
        self.assertEqual(self.face.render("stopwatch", TUESDAY).time, "00:00.00")
        self.assertEqual(self.face.render("pomodoro", TUESDAY)[0::2], ("25:00", "POMODORO #1  ·  TẬP TRUNG  ·  TẠM DỪNG"))

    def test_unknown_mode_falls_back_to_clock(self):
        self.assertEqual(self.face.render("???", TUESDAY).time, "15:04:09")

    def test_countdown_rounds_up(self):
        self.assertEqual([countdown_text(s) for s in (0, 0.2, 59.5, 3600)], ["00:00", "00:01", "01:00", "01:00:00"])


class NextTickTests(unittest.TestCase):
    def test_fast_only_when_needed(self):
        self.assertEqual(next_tick_ms(True, False, [900]), FAST_TICK_MS)
        self.assertGreaterEqual(next_tick_ms(False, False, [900]), IDLE_TICK_MS)
        self.assertLess(next_tick_ms(False, True, [900]), POLL_TICK_MS + 50)

    def test_wakes_right_after_next_change(self):
        self.assertTrue(120 < next_tick_ms(False, False, [900, 120]) <= 130)
        self.assertGreater(next_tick_ms(False, False, [0]), 0)       # không bao giờ quay vòng 0 ms


class DpiTests(unittest.TestCase):
    def setUp(self):
        state = mock.patch.dict(dpi._state, {"scale": 1.0, "hooked": True})     # hooked: không gắn vào tkinter thật
        state.start()
        self.addCleanup(state.stop)

    def test_px(self):
        self.assertEqual([dpi.px(v) for v in (0, 1, 7, -3)], [0, 1, 7, -3])
        dpi.set_scale(1.5)
        self.assertEqual([dpi.px(v) for v in (0, 1, 10, -10)], [0, 2, 15, -15])
        self.assertEqual(dpi.unpx(dpi.px(480)), 480)

    def test_scale_is_clamped(self):
        for raw, expected in ((0.5, 1.0), (9, 4.0)):
            dpi.set_scale(raw)
            self.assertEqual(dpi.scale(), expected)

    def test_spacing_values(self):
        dpi.set_scale(2)
        self.assertEqual(dpi._scale_spacing((4, (1, 2))), (8, (2, 4)))
        self.assertEqual(dpi._scale_spacing("3m"), "3m")


if __name__ == "__main__":
    unittest.main()
