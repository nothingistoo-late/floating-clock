"""Kiểm thử Đếm ngược và Bấm giờ (app/services/countdown_timer.py, stopwatch.py)."""
import unittest

from app.services.countdown_timer import CountdownTimer
from app.services.stopwatch import Stopwatch, format_elapsed
from tests.helpers import FakeClock


class CountdownTimerTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.timer = CountdownTimer(60, 60, clock=self.clock)

    def test_reports_finish_exactly_once(self):
        self.timer.start()
        self.clock.advance(59)
        self.assertFalse(self.timer.tick())
        self.clock.advance(5)            # máy lag vài giây: không ra số âm
        self.assertTrue(self.timer.tick())
        self.assertEqual((self.timer.remaining, self.timer.state), (0, "stopped"))
        self.assertFalse(self.timer.tick())

    def test_paused_time_is_not_deducted(self):
        self.timer.start()
        self.clock.advance(10)
        self.timer.tick()
        self.timer.pause()
        self.clock.advance(1000)
        self.assertFalse(self.timer.tick())
        self.timer.start()
        self.clock.advance(1)
        self.timer.tick()
        self.assertEqual(self.timer.remaining, 49)

    def test_start_after_finish_reloads_duration(self):
        self.timer.start()
        self.clock.advance(60)
        self.timer.tick()
        self.timer.start()
        self.assertEqual(self.timer.remaining, 60)
        self.assertTrue(self.timer.running)

    def test_zero_duration_falls_back_to_default(self):
        timer = CountdownTimer(0, 0, clock=self.clock)
        timer.start()
        self.assertEqual(timer.remaining, CountdownTimer.DEFAULT_SEC)

    def test_running_state_from_config_continues_from_saved_remaining(self):
        timer = CountdownTimer(300, 42, "running", clock=self.clock)
        self.clock.advance(2)
        timer.tick()
        self.assertEqual(timer.remaining, 40)


class StopwatchTests(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.watch = Stopwatch(clock=self.clock)

    def test_pause_and_resume_accumulates(self):
        self.watch.toggle()
        self.clock.advance(3)
        self.watch.toggle()
        self.clock.advance(100)
        self.assertEqual(self.watch.elapsed, 3)
        self.watch.toggle()
        self.clock.advance(2)
        self.assertEqual(self.watch.elapsed, 5)

    def test_laps_measure_from_previous_lap(self):
        self.watch.start()
        self.clock.advance(3)
        self.watch.lap()
        self.clock.advance(4)
        self.watch.lap()
        self.assertEqual([(x["lap_time"], x["total_time"]) for x in self.watch.laps], [(3, 3), (4, 7)])

    def test_lap_before_start_is_ignored_and_reset_clears(self):
        self.watch.lap()
        self.assertEqual(self.watch.laps, [])
        self.watch.start()
        self.clock.advance(3)
        self.watch.lap()
        self.watch.reset()
        self.assertEqual((self.watch.laps, self.watch.elapsed, self.watch.running), ([], 0.0, False))

    def test_format(self):
        self.assertEqual(format_elapsed(83.456), "01:23.45")
        self.assertEqual(format_elapsed(3723.5), "01:02:03.50")


if __name__ == "__main__":
    unittest.main()
