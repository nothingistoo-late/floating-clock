"""
Work Calendar — lịch đi làm dùng cho bộ đếm tiền lương.

- Lịch cố định theo thứ trong tuần: config["salary"]["work_weekdays"] (0 = T2 ... 6 = CN).
- Đánh dấu từng ngày: config["salary"]["day_overrides"] = {"YYYY-MM-DD": "off" | "work"}
    "off"  → ngày đáng lẽ đi làm nhưng nghỉ (không tính lương)
    "work" → ngày đáng lẽ nghỉ nhưng đi làm (vd: làm thêm thứ 7) → cộng 1 ngày công
  Chỉ lưu những ngày KHÁC lịch cố định, nên file config luôn gọn.
- Ngày lễ rơi vào ngày đi làm cố định: nghỉ hưởng lương, không đánh dấu được.

Lương ngày = Lương tháng ÷ số ngày đi làm cố định của tháng (hoặc kỳ lương) đó
→ đi làm đủ lịch thì cuối tháng / cuối kỳ luôn ra đúng 100% lương.
"""
import calendar
from datetime import date, datetime, timedelta

from app.core.holidays import find_holiday

WEEKDAY_LABELS = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"]

STATUS_WORK = "work"         # đi làm
STATUS_OFF = "off"           # nghỉ (không lương)
STATUS_HOLIDAY = "holiday"   # nghỉ lễ hưởng lương

# Giữ đánh dấu trong khoảng này (ngày) quanh hôm nay — dọn bớt ngày quá cũ cho config gọn
_OVERRIDE_KEEP_DAYS = 400


def _as_date(day):
    return day.date() if isinstance(day, datetime) else day


def get_work_weekdays(config):
    """
    Các thứ đi làm cố định (list số 0..6, 0 = Thứ 2).
    Config cũ chưa có work_weekdays → suy ra từ work_days (> 22 công = có làm thứ 7).
    """
    sal = config.get("salary", {}) or {}
    raw = sal.get("work_weekdays")
    if isinstance(raw, list):
        days = set()
        for d in raw:
            try:
                d = int(d)
            except (TypeError, ValueError):
                continue
            if 0 <= d <= 6:
                days.add(d)
        return sorted(days)
    try:
        work_days = int(sal.get("work_days", 22))
    except (TypeError, ValueError):
        work_days = 22
    return [0, 1, 2, 3, 4, 5] if work_days > 22 else [0, 1, 2, 3, 4]


def set_work_weekdays(config, weekdays):
    """
    Đổi lịch cố định hằng tuần.
    GIỮ NGUYÊN các đánh dấu từng ngày: đánh dấu trùng lịch mới thì vô hại, còn nếu xóa đi
    thì lỡ tick rồi bỏ tick 1 thứ (vd: CN) là mất luôn các ngày "làm thêm" đã đánh dấu trước đó.
    """
    sal = config.setdefault("salary", {})
    sal["work_weekdays"] = sorted({int(d) for d in weekdays if 0 <= int(d) <= 6})


def describe_weekdays(weekdays):
    """[0,1,2,3,4] → 'T2–T6'; [0,2,4] → 'T2, T4, T6'; [] → 'Chưa chọn'."""
    days = sorted(weekdays)
    if not days:
        return "Chưa chọn"
    if len(days) >= 3 and days == list(range(days[0], days[-1] + 1)):
        return f"{WEEKDAY_LABELS[days[0]]}–{WEEKDAY_LABELS[days[-1]]}"
    return ", ".join(WEEKDAY_LABELS[d] for d in days)


def get_day_overrides(config):
    ov = (config.get("salary", {}) or {}).get("day_overrides")
    return ov if isinstance(ov, dict) else {}


def get_day_status(day, config, weekdays=None):
    """Trạng thái 1 ngày: STATUS_WORK / STATUS_OFF / STATUS_HOLIDAY."""
    day = _as_date(day)
    if weekdays is None:
        weekdays = get_work_weekdays(config)
    planned = day.weekday() in weekdays
    if planned and find_holiday(day, config.get("holidays") or [])[0]:
        return STATUS_HOLIDAY
    override = get_day_overrides(config).get(day.isoformat())
    if override in (STATUS_WORK, STATUS_OFF):
        return override
    return STATUS_WORK if planned else STATUS_OFF


def is_paid_status(status):
    """Ngày được tính lương: đi làm hoặc nghỉ lễ hưởng lương."""
    return status in (STATUS_WORK, STATUS_HOLIDAY)


def _prune_overrides(overrides, today=None):
    today = today or date.today()
    keep = {}
    for key, val in overrides.items():
        try:
            d = date.fromisoformat(key)
        except (TypeError, ValueError):
            continue
        if abs((d - today).days) <= _OVERRIDE_KEEP_DAYS and val in (STATUS_WORK, STATUS_OFF):
            keep[key] = val
    return keep


def set_day_status(config, day, status):
    """Đánh dấu 1 ngày là đi làm / nghỉ. Trùng lịch cố định thì xóa đánh dấu (không lưu thừa)."""
    day = _as_date(day)
    sal = config.setdefault("salary", {})
    overrides = dict(get_day_overrides(config))
    key = day.isoformat()
    default = STATUS_WORK if day.weekday() in get_work_weekdays(config) else STATUS_OFF
    if status == default:
        overrides.pop(key, None)
    else:
        overrides[key] = status
    sal["day_overrides"] = _prune_overrides(overrides)


def toggle_day(config, day):
    """Bấm vào 1 ngày trên lịch: đi làm ⇄ nghỉ. Ngày lễ không đổi được. Trả trạng thái mới."""
    status = get_day_status(day, config)
    if status == STATUS_HOLIDAY:
        return status
    new_status = STATUS_OFF if status == STATUS_WORK else STATUS_WORK
    set_day_status(config, day, new_status)
    return new_status


def reset_range(config, start, end):
    """Xóa mọi đánh dấu trong khoảng [start, end] → quay về lịch cố định."""
    start, end = _as_date(start), _as_date(end)
    sal = config.setdefault("salary", {})
    keep = {}
    for key, val in get_day_overrides(config).items():
        try:
            d = date.fromisoformat(key)
        except (TypeError, ValueError):
            continue
        if not (start <= d <= end):
            keep[key] = val
    sal["day_overrides"] = keep


def reset_month(config, year, month):
    """Xóa mọi đánh dấu trong tháng → quay về lịch cố định."""
    last = calendar.monthrange(year, month)[1]
    reset_range(config, date(year, month, 1), date(year, month, last))


def adjacent_period(period_start, period_end, config, step):
    """Kỳ lương liền trước (step=-1) / liền sau (step=1) của kỳ [period_start, period_end]."""
    if step < 0:
        return get_salary_period(_as_date(period_start) - timedelta(days=1), config)
    return get_salary_period(_as_date(period_end) + timedelta(days=1), config)


def get_salary_period(day, config):
    """
    Kỳ tính lương chứa ngày `day`.
    :return: (ngày_bắt_đầu, ngày_kết_thúc, nhãn)
    - calendar_month: từ mùng 1 đến cuối tháng
    - payday_cycle: từ ngày nhận lương kỳ trước đến hết ngày trước kỳ lương kế tiếp
      (ngày lương được kẹp theo số ngày của tháng, vd: lương ngày 31 → tháng 2 là 28/29)
    """
    day = _as_date(day)
    sal = config.get("salary", {}) or {}
    if sal.get("calc_cycle", "calendar_month") != "payday_cycle":
        last = calendar.monthrange(day.year, day.month)[1]
        return day.replace(day=1), day.replace(day=last), f"Tháng {day.month}"

    try:
        payday = max(1, int(config.get("payday_day", 5)))
    except (TypeError, ValueError):
        payday = 5

    def _payday_of(y, m):
        return date(y, m, min(payday, calendar.monthrange(y, m)[1]))

    def _shift_month(y, m, delta):
        idx = y * 12 + (m - 1) + delta
        return idx // 12, idx % 12 + 1

    this_payday = _payday_of(day.year, day.month)
    if day >= this_payday:
        start = this_payday
        ny, nm = _shift_month(day.year, day.month, 1)
    else:
        py, pm = _shift_month(day.year, day.month, -1)
        start = _payday_of(py, pm)
        ny, nm = day.year, day.month
    end = _payday_of(ny, nm) - timedelta(days=1)
    return start, end, f"Kỳ {start.strftime('%d/%m')}"


def summarize_days(start, end, config):
    """
    Thống kê ngày trong khoảng [start, end].
    :return: dict
        standard: số ngày đi làm theo lịch cố định (kể cả lễ rơi vào ngày làm) — mẫu số chia lương
        paid:     số ngày được tính lương thực tế (đi làm + nghỉ lễ)
        worked:   số ngày đi làm
        holiday:  số ngày nghỉ lễ hưởng lương
        off:      số ngày nghỉ trong lịch đi làm (bị trừ lương)
        extra:    số ngày làm thêm ngoài lịch
    """
    start, end = _as_date(start), _as_date(end)
    weekdays = get_work_weekdays(config)
    res = {"standard": 0, "paid": 0, "worked": 0, "holiday": 0, "off": 0, "extra": 0}
    cur = start
    while cur <= end:
        planned = cur.weekday() in weekdays
        status = get_day_status(cur, config, weekdays)
        if planned:
            res["standard"] += 1
        if status == STATUS_WORK:
            res["worked"] += 1
            if not planned:
                res["extra"] += 1
        elif status == STATUS_HOLIDAY:
            res["holiday"] += 1
        elif planned:
            res["off"] += 1
        if is_paid_status(status):
            res["paid"] += 1
        cur += timedelta(days=1)
    return res
