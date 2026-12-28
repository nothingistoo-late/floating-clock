"""Kiểm thử báo thức, mốc giờ mục tiêu / tan làm, nhắc uống nước (app/services/alarm_scheduler.py)."""
import unittest
from datetime import datetime, timedelta

from app.services.alarm_scheduler import AlarmScheduler, TargetTimeWatcher, WaterReminder
from tests.helpers import FakeClock, make_config

SEVEN = datetime(2026, 12, 8, 7, 0, 5)       # thứ 3, ngày làm


def _alarm(**kw):
    return {"id": 1, "time": "07:00", "label": "Dậy", "enabled": True, "repeat": True, **kw}


class AlarmTests(unittest.TestCase):
    def _scheduler(self, *alarms):
        return AlarmScheduler({"alarms": list(alarms)})

    def test_rings_once_per_minute(self):
        s = self._scheduler(_alarm())
        self.assertEqual(len(s.pop_due(SEVEN)[0]), 1)
        self.assertEqual(s.pop_due(SEVEN + timedelta(seconds=30)), ([], False))

    def test_no_ring_for_alarm_before_app_start(self):
        s = self._scheduler(_alarm(time="06:55"))
        self.assertEqual(s.pop_due(SEVEN)[0], [])

    def test_catches_up_after_short_sleep_but_not_long_one(self):
        for minutes, rings in ((5, 1), (30, 0)):
            with self.subTest(minutes=minutes):
                s = self._scheduler(_alarm(time="07:01"))
                s.pop_due(SEVEN)
                self.assertEqual(len(s.pop_due(SEVEN + timedelta(minutes=minutes))[0]), rings)

    def test_clock_moved_back_only_checks_current_minute(self):
        s = self._scheduler(_alarm(time="06:30"))
        s.pop_due(SEVEN)
        self.assertEqual(len(s.pop_due(SEVEN.replace(hour=6, minute=30))[0]), 1)

    def test_one_shot_turns_off(self):
        s = self._scheduler(_alarm(repeat=False))
        due, changed = s.pop_due(SEVEN)
        self.assertEqual((len(due), changed), (1, True))
        self.assertFalse(s.config["alarms"][0]["enabled"])

    def test_snooze_keeps_single_entry_with_original_name(self):
        s = self._scheduler(_alarm())
        s.snooze(_alarm(), SEVEN)
        first = s.config["alarms"][1]
        s.snooze(first, SEVEN + timedelta(minutes=5))
        self.assertEqual(len(s.config["alarms"]), 2)
        self.assertEqual(s.config["alarms"][1]["time"], "07:10")
        self.assertEqual(s.config["alarms"][1]["label"].count("Dậy"), 1)
        self.assertEqual(s.config["alarms"][1]["label"].count("Báo lại"), 1)

    def test_snooze_entry_removed_after_ringing(self):
        s = self._scheduler()
        s.snooze(_alarm(), SEVEN - timedelta(minutes=5))
        self.assertEqual(len(s.pop_due(SEVEN)[0]), 1)
        self.assertEqual(s.config["alarms"], [])

    def test_next_upcoming_wraps_to_tomorrow(self):
        s = self._scheduler(_alarm(time="06:00"), _alarm(time="09:00"), _alarm(time="08:00", enabled=False))
        self.assertEqual(s.next_upcoming(SEVEN)["time"], "09:00")
        self.assertEqual(s.next_upcoming(SEVEN.replace(hour=22))["time"], "06:00")
        self.assertIsNone(self._scheduler().next_upcoming(SEVEN))


class TargetTimeTests(unittest.TestCase):
    def setUp(self):
        self.config = make_config()
        self.config.update(target_time_active=True, target_time_is_work=True)
        self.watcher = TargetTimeWatcher(self.config)

    def test_departure_alerts_once_per_workday_and_stays_on(self):
        leave = datetime(2026, 12, 8, 17, 45)
        self.assertIsNone(self.watcher.check(leave - timedelta(minutes=5)))
        time_str, label, changed = self.watcher.check(leave)
        self.assertEqual((time_str, changed), ("17:45", False))
        self.assertIn("Thứ 3", label)
        self.assertIsNone(self.watcher.check(leave + timedelta(seconds=1)))
        self.assertIsNotNone(self.watcher.check(leave + timedelta(days=1)))

    def test_no_alert_on_day_off_or_too_late(self):
        self.assertIsNone(self.watcher.check(datetime(2026, 12, 13, 17, 45)))    # Chủ nhật
        self.assertIsNone(self.watcher.check(datetime(2026, 12, 8, 18, 30)))     # mở app sau giờ về

    def test_custom_target_alerts_once_then_turns_off(self):
        self.config.update(target_time_is_work=False, target_time_str="10:00:00", target_time_label="Tan làm sớm")
        self.assertEqual(self.watcher.check(datetime(2026, 12, 13, 10, 0)), ("10:00", "Tan làm sớm", True))
        self.assertFalse(self.config["target_time_active"])

    def test_broken_time_is_ignored(self):
        self.config.update(target_time_is_work=False, target_time_str="25:99")
        self.assertIsNone(self.watcher.check(SEVEN))


class WaterReminderTests(unittest.TestCase):
    def test_interval(self):
        clock = FakeClock()
        water = WaterReminder({"water_reminder": {"enabled": True, "interval_min": 45}}, clock)
        self.assertFalse(water.due())
        clock.advance(45 * 60)
        self.assertTrue(water.due())
        self.assertFalse(water.due())

    def test_disabled_or_bad_interval(self):
        clock = FakeClock()
        water = WaterReminder({"water_reminder": {"enabled": False}}, clock)
        clock.advance(10 ** 6)
        self.assertFalse(water.due())
        water.config["water_reminder"] = {"enabled": True, "interval_min": "abc"}
        self.assertTrue(water.due())


if __name__ == "__main__":
    unittest.main()
