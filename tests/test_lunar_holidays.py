"""Kiểm thử Âm lịch (app/core/lunar_calendar.py) và ngày lễ (app/core/holidays.py)."""
import copy
import unittest
from datetime import date, timedelta

from app.core.holidays import find_holiday, holiday_span, migrate_legacy_holidays, next_occurrence
from app.core.lunar_calendar import lunar_to_solar, solar_to_lunar
from app.messages import HOLIDAYS_DATA


class LunarCalendarTest(unittest.TestCase):
    def test_known_tet_dates(self):
        # Mùng 1 Tết các năm (đối chiếu lịch Việt Nam đã công bố)
        known = {
            2023: (22, 1, 2023),
            2024: (10, 2, 2024),
            2025: (29, 1, 2025),
            2026: (17, 2, 2026),
            2027: (6, 2, 2027),
        }
        for year, solar in known.items():
            with self.subTest(year=year):
                self.assertEqual(lunar_to_solar(1, 1, year), solar)
                self.assertEqual(solar_to_lunar(*solar), (1, 1, year, False))

    def test_gio_to_hung_vuong_2026(self):
        self.assertEqual(lunar_to_solar(10, 3, 2026), (26, 4, 2026))

    def test_leap_months(self):
        # 2023 nhuận tháng 2, 2025 nhuận tháng 6
        self.assertEqual(lunar_to_solar(1, 2, 2023, True), (22, 3, 2023))
        self.assertEqual(lunar_to_solar(1, 6, 2025, True), (25, 7, 2025))
        self.assertEqual(solar_to_lunar(25, 7, 2025), (1, 6, 2025, True))

    def test_leap_month_that_does_not_exist(self):
        self.assertIsNone(lunar_to_solar(1, 5, 2025, True))   # 2025 không nhuận tháng 5
        self.assertIsNone(lunar_to_solar(1, 1, 2026, True))   # 2026 không có tháng nhuận

    def test_roundtrip_every_day(self):
        # Mọi ngày Dương 2020 → 2030 đổi sang Âm rồi đổi lại phải ra đúng ngày cũ
        day = date(2020, 1, 1)
        while day <= date(2030, 12, 31):
            ld, lm, ly, leap = solar_to_lunar(day.day, day.month, day.year)
            self.assertEqual(lunar_to_solar(ld, lm, ly, leap), (day.day, day.month, day.year), msg=str(day))
            day += timedelta(days=1)


class HolidayTest(unittest.TestCase):
    def setUp(self):
        self.holidays = copy.deepcopy(HOLIDAYS_DATA)

    def test_tet_2026_span(self):
        tet = next(h for h in self.holidays if h["name"] == "Tết Nguyên Đán")
        anchor, start, end = holiday_span(tet, 2026)
        self.assertEqual(anchor, date(2026, 2, 17))
        self.assertEqual((start, end), (date(2026, 2, 16), date(2026, 2, 20)))

    def test_find_holiday_inside_and_outside_tet(self):
        self.assertEqual(find_holiday(date(2026, 2, 15), self.holidays), (False, ""))
        self.assertEqual(find_holiday(date(2026, 2, 16), self.holidays), (True, "Tết Nguyên Đán"))
        self.assertEqual(find_holiday(date(2026, 2, 20), self.holidays), (True, "Tết Nguyên Đán"))
        self.assertEqual(find_holiday(date(2026, 2, 21), self.holidays), (False, ""))

    def test_multi_day_solar_holiday(self):
        self.assertTrue(find_holiday(date(2026, 4, 30), self.holidays)[0])
        self.assertTrue(find_holiday(date(2026, 5, 1), self.holidays)[0])
        self.assertFalse(find_holiday(date(2026, 5, 2), self.holidays)[0])

    def test_christmas_is_countdown_only(self):
        self.assertFalse(find_holiday(date(2026, 12, 25), self.holidays, day_off_only=True)[0])
        self.assertEqual(find_holiday(date(2026, 12, 25), self.holidays, day_off_only=False), (True, "Giáng sinh"))

    def test_accepts_datetime(self):
        from datetime import datetime
        self.assertTrue(find_holiday(datetime(2026, 9, 2, 10, 0), self.holidays)[0])

    def test_lunar_30_falls_back_to_29_in_short_month(self):
        # Tháng Chạp năm Ất Tỵ (2025) thiếu → "30 Tết" thực ra là 29 tháng Chạp = 16/02/2026
        h = {"name": "Giao thừa", "month": 12, "day": 30, "lunar": True}
        anchor, _start, _end = holiday_span(h, 2025)
        self.assertEqual(anchor, date(2026, 2, 16))

    def test_feb_29_in_non_leap_year(self):
        h = {"name": "29/2", "month": 2, "day": 29}
        self.assertIsNone(holiday_span(h, 2026))
        self.assertIsNotNone(holiday_span(h, 2028))

    def test_next_occurrence_rolls_to_next_year(self):
        tet = next(h for h in self.holidays if h["name"] == "Tết Nguyên Đán")
        anchor, start, end = next_occurrence(tet, date(2026, 12, 8))
        self.assertEqual(anchor, date(2027, 2, 6))
        # Đang trong kỳ nghỉ → vẫn trả kỳ hiện tại (chưa kết thúc)
        self.assertEqual(next_occurrence(tet, date(2026, 2, 18))[0], date(2026, 2, 17))

    def test_bad_entries_are_ignored(self):
        self.assertEqual(find_holiday(date(2026, 1, 1), ["rác", None, {"month": "x"}]), (True, "Ngày lễ"))
        self.assertEqual(find_holiday(date(2026, 3, 3), ["rác", None]), (False, ""))


class MigrateLegacyHolidaysTest(unittest.TestCase):
    def test_stale_2026_tet_is_replaced_by_lunar_default(self):
        legacy = [{"name": "🧧 Tết Nguyên Đán (Âm Lịch)", "month": 2, "day": 17}]
        result, changed = migrate_legacy_holidays(legacy, HOLIDAYS_DATA)
        self.assertTrue(changed)
        self.assertEqual(result[0]["name"], "Tết Nguyên Đán")
        self.assertTrue(result[0]["lunar"])

    def test_user_customised_schedule_is_kept(self):
        legacy = [{"name": "🧧 Tết Nguyên Đán (Âm Lịch)", "month": 1, "day": 1, "lunar": True, "offset": -3, "days": 9}]
        result, changed = migrate_legacy_holidays(legacy, HOLIDAYS_DATA)
        self.assertTrue(changed)
        self.assertEqual(result[0]["name"], "Tết Nguyên Đán")
        self.assertEqual((result[0]["offset"], result[0]["days"]), (-3, 9))

    def test_custom_emoji_name_is_stripped_and_clean_list_unchanged(self):
        result, changed = migrate_legacy_holidays([{"name": "🎂 Sinh nhật", "month": 6, "day": 1}], HOLIDAYS_DATA)
        self.assertTrue(changed)
        self.assertEqual(result[0]["name"], "Sinh nhật")
        _result, changed = migrate_legacy_holidays(copy.deepcopy(HOLIDAYS_DATA), HOLIDAYS_DATA)
        self.assertFalse(changed)


if __name__ == "__main__":
    unittest.main()
