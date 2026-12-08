"""Kiểm thử bộ đếm lương realtime, tăng ca, BHXH, thuế (app/core/salary_calculator.py)."""
import unittest
from datetime import date, datetime

from app.core.salary_calculator import (
    _normalize_ot_time_str,
    calculate_salary_info,
    clear_ot_session,
    estimate_period_net,
    get_bhxh_settings,
    get_payday_countdown_info,
    is_scheduled_workday,
    reset_ot_session_if_needed,
    set_ot_start,
)
from app.core.work_calendar import STATUS_OFF, get_stored_ot_minutes, set_day_status
from tests.helpers import DAILY, HOURLY, MINUTE, MONTHLY, departure, freeze_today, make_config


def info(now, cfg):
    return calculate_salary_info(now, cfg, departure)


class PaydayCountdownTest(unittest.TestCase):
    def test_on_payday_is_zero(self):
        self.assertEqual(get_payday_countdown_info(datetime(2026, 12, 5, 8, 0), 5), (0, "05/12/2026"))
        self.assertEqual(get_payday_countdown_info(datetime(2026, 12, 5, 20, 0), 5), (0, "05/12/2026"))

    def test_after_payday_rolls_over_year(self):
        self.assertEqual(get_payday_countdown_info(datetime(2026, 12, 6, 8, 0), 5), (30, "05/01/2027"))

    def test_payday_31_is_clamped_in_february(self):
        self.assertEqual(get_payday_countdown_info(datetime(2026, 2, 1, 8, 0), 31), (27, "28/02/2026"))
        self.assertEqual(get_payday_countdown_info(datetime(2026, 1, 31, 10, 0), 31), (0, "31/01/2026"))


class BhxhTest(unittest.TestCase):
    def test_default_uses_monthly(self):
        self.assertEqual(get_bhxh_settings(make_config(monthly=15_000_000)), (True, 15_000_000, 10.5, 1_575_000))

    def test_round_to_nearest_thousand(self):
        self.assertEqual(get_bhxh_settings(make_config(bhxh_base=5_740_000))[3], 603_000)   # 602.700
        self.assertEqual(get_bhxh_settings(make_config(bhxh_base=6_024_000, bhxh_rate_pct=10))[3], 602_000)

    def test_disabled(self):
        self.assertEqual(get_bhxh_settings(make_config(deduct_bhxh=False))[3], 0)


class OtSessionHelpersTest(unittest.TestCase):
    def setUp(self):
        freeze_today(self)

    def test_normalize_time(self):
        self.assertEqual(_normalize_ot_time_str("8:5"), "08:05:00")
        self.assertEqual(_normalize_ot_time_str("18:30:15"), "18:30:15")
        for bad in ("", None, "24:00", "12:60", "abc", "1:2:3:4"):
            self.assertIsNone(_normalize_ot_time_str(bad), msg=repr(bad))

    def test_set_ot_start_rejects_bad_time(self):
        with self.assertRaises(ValueError):
            set_ot_start(make_config(), "25:00")

    def test_session_resets_on_new_day(self):
        cfg = make_config()
        set_ot_start(cfg, "18:00", datetime(2026, 12, 9, 18, 0))
        self.assertFalse(reset_ot_session_if_needed(cfg, datetime(2026, 12, 9, 23, 0)))
        self.assertTrue(reset_ot_session_if_needed(cfg, datetime(2026, 12, 10, 0, 1)))
        self.assertIsNone(cfg["salary"]["ot_start"])

    def test_clear_session_records_minutes(self):
        cfg = make_config()
        set_ot_start(cfg, "18:00", datetime(2026, 12, 9, 18, 0))
        clear_ot_session(cfg, 90)
        self.assertEqual(get_stored_ot_minutes(date(2026, 12, 9), cfg), 90)
        self.assertIsNone(cfg["salary"]["ot_start"])


class RealtimeSalaryTest(unittest.TestCase):
    """Tháng 12/2026: 23 ngày công, 1 triệu / ngày, ca 08:30–17:45 nghỉ trưa 12:00–13:15 (= 8 giờ)."""

    def setUp(self):
        freeze_today(self)
        self.cfg = make_config()

    def test_disabled_returns_empty(self):
        self.cfg["salary"]["enabled"] = False
        self.assertEqual(info(datetime(2026, 12, 9, 10, 0), self.cfg), {})

    def test_before_work(self):
        res = info(datetime(2026, 12, 9, 7, 0), self.cfg)
        self.assertEqual(res["daily_gross"], 0)
        self.assertAlmostEqual(res["month_gross"], 6 * DAILY)   # 1,2,3,4,7,8/12 đã qua

    def test_morning_progress(self):
        # 08:30 → 10:15 = 1,75 giờ
        res = info(datetime(2026, 12, 9, 10, 15), self.cfg)
        self.assertAlmostEqual(res["daily_gross"], 1.75 * HOURLY)
        self.assertAlmostEqual(res["month_gross"], 6 * DAILY + 1.75 * HOURLY)

    def test_lunch_break_freezes_at_morning_amount(self):
        res = info(datetime(2026, 12, 9, 12, 30), self.cfg)
        self.assertAlmostEqual(res["daily_gross"], 3.5 * HOURLY)

    def test_afternoon_skips_lunch(self):
        # Sáng 3,5 giờ + chiều 13:15 → 15:15 = 2 giờ
        res = info(datetime(2026, 12, 9, 15, 15), self.cfg)
        self.assertAlmostEqual(res["daily_gross"], 5.5 * HOURLY)

    def test_after_work_is_full_day(self):
        res = info(datetime(2026, 12, 9, 18, 0), self.cfg)
        self.assertAlmostEqual(res["daily_gross"], DAILY)
        self.assertTrue(res["show_ot_button"])

    def test_last_day_of_month_reaches_exactly_monthly(self):
        res = info(datetime(2026, 12, 31, 18, 0), self.cfg)
        self.assertAlmostEqual(res["month_gross"], MONTHLY)

    def test_sunday_earns_nothing(self):
        res = info(datetime(2026, 12, 13, 10, 0), self.cfg)
        self.assertTrue(res["is_weekend"])
        self.assertEqual(res["daily_gross"], 0)
        self.assertFalse(is_scheduled_workday(datetime(2026, 12, 13, 10, 0), self.cfg))

    def test_marked_day_off_earns_nothing(self):
        set_day_status(self.cfg, date(2026, 12, 9), STATUS_OFF)
        res = info(datetime(2026, 12, 9, 18, 0), self.cfg)
        self.assertEqual(res["daily_gross"], 0)

    def test_paid_holiday(self):
        res = info(datetime(2026, 9, 2, 10, 0), self.cfg)
        self.assertAlmostEqual(res["daily_gross"], res["daily_rate"])
        self.assertTrue(res["is_holiday"])

    def test_ot_session_after_work(self):
        set_ot_start(self.cfg, "18:00", datetime(2026, 12, 9, 18, 0))
        res = info(datetime(2026, 12, 9, 19, 30), self.cfg)
        self.assertTrue(res["ot_active"])
        self.assertEqual(res["ot_minutes"], 90)
        self.assertAlmostEqual(res["ot_earned"], 135 * MINUTE)
        self.assertAlmostEqual(res["daily_gross"], DAILY + 135 * MINUTE)

    def test_ot_start_inside_shift_is_clipped_to_end_of_shift(self):
        # Nhập OT từ 13:00 nhưng ca kết thúc 17:45 → chỉ tính từ 17:45, tránh trả 2 lần
        set_ot_start(self.cfg, "13:00", datetime(2026, 12, 9, 13, 0))
        res = info(datetime(2026, 12, 9, 18, 15), self.cfg)
        self.assertEqual(res["ot_minutes"], 30)
        self.assertEqual(res["ot_start_display"], "17:45")
        self.assertAlmostEqual(res["ot_earned"], 45 * MINUTE)

    def test_ot_rounding_uses_whole_day(self):
        # Đã ghi 75 phút (112 quy đổi) + phiên đang đếm 1 phút → cả ngày 76 × 1,5 = 114 → phiên = 2
        self.cfg["salary"]["day_ot_minutes"] = {"2026-12-09": 75}
        set_ot_start(self.cfg, "20:00", datetime(2026, 12, 9, 20, 0))
        res = info(datetime(2026, 12, 9, 20, 1), self.cfg)
        self.assertAlmostEqual(res["today_logged_ot_pay"], 112 * MINUTE)
        self.assertAlmostEqual(res["ot_earned"], 2 * MINUTE)

    def test_hidden_mode_masks_text(self):
        self.cfg["salary"]["hidden"] = True
        res = info(datetime(2026, 12, 9, 10, 0), self.cfg)
        # Chế độ riêng tư: chỉ hiện "•••••• đ", không lộ chữ số nào
        self.assertFalse(any(ch.isdigit() for ch in res["daily_str"]), msg=res["daily_str"])
        self.assertFalse(any(ch.isdigit() for ch in res["month_str"].split("•")[-1]), msg=res["month_str"])

    def test_net_is_gross_minus_bhxh(self):
        self.cfg["salary"]["clock_display"] = "net"
        res = info(datetime(2026, 12, 31, 18, 0), self.cfg)
        self.assertAlmostEqual(res["bhxh_month"], 2_415_000)   # 23tr × 10,5%
        self.assertAlmostEqual(res["month_net"], MONTHLY - 2_415_000)
        self.assertAlmostEqual(res["month_earned"], res["month_net"])


class TaxProjectionTest(unittest.TestCase):
    def setUp(self):
        freeze_today(self)
        self.cfg = make_config(monthly=40_000_000)
        self.cfg["salary"]["tax"] = {"enabled": True, "dependents": 0}

    def test_full_period_net(self):
        # 40tr − BHXH 4,2tr − giảm trừ 15,5tr = 20,3tr → 0,5tr + 10,3tr × 10% = 1,53tr
        res = estimate_period_net(date(2026, 12, 1), date(2026, 12, 31), self.cfg)
        self.assertAlmostEqual(res["tax"]["tax"], 1_530_000)
        self.assertAlmostEqual(res["net"], 40_000_000 - 4_200_000 - 1_530_000)

    def test_tax_is_spread_from_the_first_day(self):
        # Thuế tính trên cả kỳ dự kiến → ngày đầu kỳ đã có thuế (không bị = 0 như khi tính trên số đã kiếm)
        res = info(datetime(2026, 12, 1, 12, 30), self.cfg)
        self.assertAlmostEqual(res["tax_period_full"], 1_530_000)
        self.assertGreater(res["tax_month"], 0)
        self.assertLess(res["tax_month"], 1_530_000)

    def test_full_month_tax_matches_period(self):
        res = info(datetime(2026, 12, 31, 18, 0), self.cfg)
        self.assertAlmostEqual(res["tax_month"], 1_530_000)


if __name__ == "__main__":
    unittest.main()
