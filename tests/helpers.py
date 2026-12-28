"""
Tiện ích dùng chung cho các bài test: dựng config mẫu & cố định "hôm nay".

Số liệu mẫu chọn cho dễ nhẩm: tháng 12/2026 có đúng 23 ngày đi làm T2–T6
(Giáng sinh 25/12 chỉ đếm ngược, không nghỉ) → lương 23 triệu = 1 triệu / ngày
= 125.000 đ / giờ (8 giờ) ≈ 2.083,33 đ / phút.
"""
import copy
from datetime import date
from unittest import mock

from app.messages import HOLIDAYS_DATA

MONTHLY = 23_000_000
DAILY = 1_000_000
HOURLY = DAILY / 8
MINUTE = HOURLY / 60

# "Hôm nay" cố định cho các hàm ghi config (chúng tự dọn dữ liệu quá 400 ngày quanh hôm nay)
FIXED_TODAY = date(2026, 12, 8)


class _FixedDate(date):
    @classmethod
    def today(cls):
        return cls(FIXED_TODAY.year, FIXED_TODAY.month, FIXED_TODAY.day)


def freeze_today(testcase):
    """Cố định date.today() trong work_calendar cho tới hết bài test (test không hỏng theo năm)."""
    patcher = mock.patch("app.core.work_calendar.date", _FixedDate)
    patcher.start()
    testcase.addCleanup(patcher.stop)


def make_config(**salary_overrides):
    """Config tối thiểu giống mặc định của app, bật tính lương, tắt thuế."""
    salary = {
        "enabled": True,
        "monthly": MONTHLY,
        "work_hours": 8.0,
        "work_weekdays": [0, 1, 2, 3, 4],
        "calc_cycle": "calendar_month",
        "ot_multiplier_weekday": 1.5,
        "ot_multiplier_sunday": 2.0,
        "ot_multiplier_holiday": 3.0,
        "ot_round_down_minutes": True,
        "ot_start": None,
        "ot_date": "",
        "deduct_bhxh": True,
        "bhxh_base": 0,
        "bhxh_rate_pct": 10.5,
        "bhxh_round_thousand": True,
        "tax": {"enabled": False, "dependents": 0},
        "clock_display": "gross",
    }
    salary.update(salary_overrides)
    return {
        "salary": salary,
        "holidays": copy.deepcopy(HOLIDAYS_DATA),
        "payday_day": 5,
        "work_departure": {
            "start_time": "08:30",
            "mon_fri_time": "17:45",
            "sat_time": "16:00",
            "lunch_start": "12:00",
            "lunch_end": "13:15",
        },
    }


def departure(now):
    """Giống MainWindow.get_today_departure_info: T7 tan 16:00, còn lại 17:45."""
    return ("16:00:00" if now.weekday() == 5 else "17:45:00"), ""


class FakeClock:
    """Đồng hồ giả thay cho time.monotonic: tự vặn tới bằng advance(), khỏi phải ngủ chờ trong test."""

    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now

    def advance(self, seconds):
        self.now += seconds
