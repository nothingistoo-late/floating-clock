"""Kiểm thử Lịch đi làm & ước tính lương cả kỳ (app/core/work_calendar.py)."""
import unittest
from datetime import date, timedelta

from app.core.work_calendar import (
    STATUS_HOLIDAY,
    STATUS_OFF,
    STATUS_WORK,
    add_ot_minutes,
    adjacent_period,
    describe_weekdays,
    estimate_period_pay,
    fmt_minutes,
    fmt_short_money,
    get_day_status,
    get_ot_multiplier,
    get_salary_period,
    get_stored_ot_minutes,
    get_work_weekdays,
    ot_units,
    reset_month,
    set_day_bonus,
    set_day_penalty,
    set_day_status,
    set_day_work_hours,
    set_ot_minutes,
    summarize_days,
    toggle_day,
)
from tests.helpers import DAILY, HOURLY, MINUTE, MONTHLY, freeze_today, make_config

DEC_START, DEC_END = date(2026, 12, 1), date(2026, 12, 31)


class WeekdaysTest(unittest.TestCase):
    def test_explicit_weekdays_are_cleaned(self):
        cfg = make_config(work_weekdays=[4, "0", 9, "x", 0])
        self.assertEqual(get_work_weekdays(cfg), [0, 4])

    def test_legacy_work_days(self):
        self.assertEqual(get_work_weekdays({"salary": {"work_days": 26}}), [0, 1, 2, 3, 4, 5])
        self.assertEqual(get_work_weekdays({"salary": {"work_days": 22}}), [0, 1, 2, 3, 4])

    def test_describe_weekdays(self):
        self.assertEqual(describe_weekdays([0, 1, 2, 3, 4]), "T2–T6")
        self.assertEqual(describe_weekdays([0, 2, 4]), "T2, T4, T6")
        self.assertEqual(describe_weekdays([]), "Chưa chọn")


class DayStatusTest(unittest.TestCase):
    def setUp(self):
        freeze_today(self)
        self.cfg = make_config()

    def test_default_statuses(self):
        self.assertEqual(get_day_status(date(2026, 12, 7), self.cfg), STATUS_WORK)     # T2
        self.assertEqual(get_day_status(date(2026, 12, 6), self.cfg), STATUS_OFF)      # CN
        self.assertEqual(get_day_status(date(2026, 9, 2), self.cfg), STATUS_HOLIDAY)   # Quốc khánh (T4)
        self.assertEqual(get_day_status(date(2026, 12, 25), self.cfg), STATUS_WORK)    # Noel vẫn đi làm

    def test_holiday_on_weekend_is_just_off(self):
        # 1/1/2028 là thứ 7 → không phải ngày làm theo lịch nên không tính "nghỉ lễ hưởng lương"
        self.assertEqual(get_day_status(date(2028, 1, 1), self.cfg), STATUS_OFF)

    def test_toggle_and_override_cleanup(self):
        day = date(2026, 12, 9)
        self.assertEqual(toggle_day(self.cfg, day), STATUS_OFF)
        self.assertEqual(self.cfg["salary"]["day_overrides"], {"2026-12-09": "off"})
        self.assertEqual(toggle_day(self.cfg, day), STATUS_WORK)
        # Quay về đúng lịch cố định → không lưu thừa
        self.assertEqual(self.cfg["salary"]["day_overrides"], {})

    def test_holiday_cannot_be_toggled(self):
        self.assertEqual(toggle_day(self.cfg, date(2026, 9, 2)), STATUS_HOLIDAY)
        self.assertEqual(self.cfg["salary"].get("day_overrides", {}), {})

    def test_old_overrides_are_pruned(self):
        set_day_status(self.cfg, date(2020, 1, 6), STATUS_OFF)   # quá 400 ngày trước "hôm nay"
        set_day_status(self.cfg, date(2026, 12, 9), STATUS_OFF)
        self.assertEqual(self.cfg["salary"]["day_overrides"], {"2026-12-09": "off"})


class OtHelpersTest(unittest.TestCase):
    def setUp(self):
        freeze_today(self)
        self.cfg = make_config()

    def test_multipliers(self):
        self.assertEqual(get_ot_multiplier(date(2026, 12, 7), self.cfg), (1.5, "Ngày thường"))
        self.assertEqual(get_ot_multiplier(date(2026, 12, 6), self.cfg), (2.0, "Chủ nhật"))
        self.assertEqual(get_ot_multiplier(date(2026, 12, 5), self.cfg), (2.0, "Ngày nghỉ"))
        self.assertEqual(get_ot_multiplier(date(2026, 9, 2), self.cfg)[0], 3.0)

    def test_ot_units_round_down(self):
        self.assertEqual(ot_units(75, 1.5, self.cfg), 112.0)   # 112,5 → 112
        self.assertEqual(ot_units(90, 1.5, self.cfg), 135.0)
        self.cfg["salary"]["ot_round_down_minutes"] = False
        self.assertEqual(ot_units(75, 1.5, self.cfg), 112.5)

    def test_set_ot_minutes_caps_and_clears(self):
        day = date(2026, 12, 7)
        set_ot_minutes(self.cfg, day, 2000)
        self.assertEqual(get_stored_ot_minutes(day, self.cfg), 24 * 60)
        set_ot_minutes(self.cfg, day, "")
        self.assertIsNone(get_stored_ot_minutes(day, self.cfg))

    def test_legacy_ot_hours_are_read_as_minutes(self):
        self.cfg["salary"]["day_ot_hours"] = {"2026-12-07": 1.5}
        self.assertEqual(get_stored_ot_minutes(date(2026, 12, 7), self.cfg), 90)

    def test_add_ot_minutes_on_extra_day_adds_on_top_of_full_day(self):
        sunday = date(2026, 12, 6)
        set_day_status(self.cfg, sunday, STATUS_WORK)
        add_ot_minutes(self.cfg, sunday, 60)
        self.assertEqual(get_stored_ot_minutes(sunday, self.cfg), 480 + 60)

    def test_format_helpers(self):
        self.assertEqual(fmt_minutes(90), "1h30")
        self.assertEqual(fmt_minutes(120), "2h")
        self.assertEqual(fmt_minutes(45), "45p")
        self.assertEqual(fmt_minutes(90, long=True), "1 giờ 30 phút")
        self.assertEqual(fmt_short_money(50_000), "50k")
        self.assertEqual(fmt_short_money(1_500_000), "1,5tr")
        self.assertEqual(fmt_short_money(2_000_000), "2tr")


class SalaryPeriodTest(unittest.TestCase):
    def test_calendar_month(self):
        self.assertEqual(get_salary_period(date(2026, 2, 10), make_config()),
                         (date(2026, 2, 1), date(2026, 2, 28), "Tháng 2"))

    def test_payday_cycle(self):
        cfg = make_config(calc_cycle="payday_cycle")
        self.assertEqual(get_salary_period(date(2026, 12, 8), cfg),
                         (date(2026, 12, 5), date(2027, 1, 4), "Kỳ 05/12"))
        self.assertEqual(get_salary_period(date(2026, 12, 4), cfg)[:2], (date(2026, 11, 5), date(2026, 12, 4)))

    def test_payday_31_periods_are_contiguous(self):
        # Ngày lương 31 bị kẹp theo tháng ngắn — các kỳ phải nối tiếp nhau, không hở, không chồng
        cfg = make_config(calc_cycle="payday_cycle")
        cfg["payday_day"] = 31
        start, end, _ = get_salary_period(date(2026, 1, 15), cfg)
        for _ in range(24):
            self.assertLessEqual(start, end)
            nxt_start, nxt_end, _ = adjacent_period(start, end, cfg, 1)
            self.assertEqual(nxt_start, end + timedelta(days=1))
            self.assertEqual(adjacent_period(nxt_start, nxt_end, cfg, -1)[:2], (start, end))
            start, end = nxt_start, nxt_end


class PeriodPayTest(unittest.TestCase):
    """Lương cả kỳ theo Lịch đi làm — tháng 12/2026, 23 ngày công, 1 triệu / ngày."""

    def setUp(self):
        freeze_today(self)
        self.cfg = make_config()

    def test_full_attendance_is_exactly_monthly(self):
        s = summarize_days(DEC_START, DEC_END, self.cfg)
        self.assertEqual((s["standard"], s["paid"], s["off"]), (23, 23, 0))
        pay = estimate_period_pay(DEC_START, DEC_END, self.cfg)
        self.assertAlmostEqual(pay["daily_rate"], DAILY)
        self.assertAlmostEqual(pay["gross"], MONTHLY)

    def test_month_with_holidays_is_still_full(self):
        # Tháng 2/2026 có Tết 16–20/2 (T2–T6) — nghỉ lễ vẫn hưởng lương
        start, end = date(2026, 2, 1), date(2026, 2, 28)
        s = summarize_days(start, end, self.cfg)
        self.assertEqual(s["holiday"], 5)
        self.assertAlmostEqual(estimate_period_pay(start, end, self.cfg)["gross"], MONTHLY)

    def test_day_off_is_deducted(self):
        set_day_status(self.cfg, date(2026, 12, 9), STATUS_OFF)
        pay = estimate_period_pay(DEC_START, DEC_END, self.cfg)
        self.assertEqual(pay["summary"]["off"], 1)
        self.assertAlmostEqual(pay["gross"], MONTHLY - DAILY)

    def test_short_day_deducts_missing_hours(self):
        set_day_work_hours(self.cfg, date(2026, 12, 3), 4)
        pay = estimate_period_pay(DEC_START, DEC_END, self.cfg)
        self.assertAlmostEqual(pay["gross"], MONTHLY - 4 * HOURLY)
        self.assertAlmostEqual(pay["work_days"], 22.5)

    def test_weekday_ot(self):
        set_ot_minutes(self.cfg, date(2026, 12, 7), 75)   # 75 × 1,5 = 112,5 → 112 phút quy đổi
        pay = estimate_period_pay(DEC_START, DEC_END, self.cfg)
        self.assertAlmostEqual(pay["ot"], 112 * MINUTE)
        self.assertAlmostEqual(pay["ot_exempt"], (112 - 75) * MINUTE)
        self.assertAlmostEqual(pay["gross"], MONTHLY + 112 * MINUTE)

    def test_extra_sunday_defaults_to_full_day_times_multiplier(self):
        set_day_status(self.cfg, date(2026, 12, 6), STATUS_WORK)
        pay = estimate_period_pay(DEC_START, DEC_END, self.cfg)
        self.assertEqual(pay["summary"]["extra"], 1)
        self.assertEqual(pay["summary"]["standard"], 23)   # làm thêm không làm thay đổi mẫu số
        self.assertAlmostEqual(pay["ot"], 480 * 2 * MINUTE)   # = 2 triệu

    def test_bonus_and_penalty(self):
        set_day_bonus(self.cfg, date(2026, 12, 10), 1_000_000, "KPI")
        set_day_bonus(self.cfg, date(2026, 12, 11), 500_000, "Ăn trưa", tax_free=True)
        set_day_penalty(self.cfg, date(2026, 12, 4), 200_000, "Đi muộn")
        pay = estimate_period_pay(DEC_START, DEC_END, self.cfg)
        self.assertAlmostEqual(pay["bonus"], 1_500_000)
        self.assertAlmostEqual(pay["tax_exempt"], 500_000)
        self.assertAlmostEqual(pay["gross"], MONTHLY + 1_500_000)     # tiền phạt không giảm gross
        self.assertAlmostEqual(pay["total"], MONTHLY + 1_500_000 - 200_000)

    def test_reset_month_restores_fixed_schedule(self):
        set_day_status(self.cfg, date(2026, 12, 9), STATUS_OFF)
        set_ot_minutes(self.cfg, date(2026, 12, 7), 75)
        set_day_penalty(self.cfg, date(2026, 12, 4), 200_000)
        set_day_status(self.cfg, date(2026, 11, 30), STATUS_OFF)   # tháng khác — phải giữ lại
        reset_month(self.cfg, 2026, 12)
        self.assertAlmostEqual(estimate_period_pay(DEC_START, DEC_END, self.cfg)["total"], MONTHLY)
        self.assertEqual(self.cfg["salary"]["day_overrides"], {"2026-11-30": "off"})

    def test_zero_salary_does_not_crash(self):
        self.cfg["salary"]["monthly"] = 0
        pay = estimate_period_pay(DEC_START, DEC_END, self.cfg)
        self.assertEqual(pay["gross"], 0)


if __name__ == "__main__":
    unittest.main()
