"""
Holiday Engine — tính ngày lễ theo từng năm (hỗ trợ Âm lịch & kỳ nghỉ nhiều ngày).

Định dạng một dịp lễ trong config["holidays"]:
    {
        "name": "🧧 Tết Nguyên Đán (Âm Lịch)",
        "month": 1, "day": 1,       # ngày mốc (Dương lịch, hoặc Âm lịch nếu lunar=True)
        "lunar": True,              # (tuỳ chọn) ngày/tháng là Âm lịch — mặc định False
        "offset": -1,               # (tuỳ chọn) kỳ nghỉ bắt đầu lệch bao nhiêu ngày so với mốc — mặc định 0
        "days": 5,                  # (tuỳ chọn) số ngày nghỉ liên tiếp — mặc định 1
        "day_off": True             # (tuỳ chọn) có phải ngày nghỉ hưởng lương không — mặc định True
    }

Mục cũ chỉ có name/month/day vẫn hoạt động như trước (1 ngày Dương lịch, có nghỉ).
"""
from datetime import date, timedelta

from app.core.lunar_calendar import lunar_to_solar, solar_to_lunar


def _int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _anchor_date(h, year):
    """Ngày mốc (Dương lịch) của dịp lễ h trong năm `year` (năm Âm lịch nếu lunar=True)."""
    month = _int(h.get("month"), 1)
    day = _int(h.get("day"), 1)
    if h.get("lunar"):
        res = lunar_to_solar(day, month, year)
        # Tháng thiếu không có ngày 30 → lùi về ngày 29 (vd: "30 Tết" của năm tháng Chạp thiếu)
        if res and day == 30 and solar_to_lunar(*res)[:2] != (30, month):
            res = lunar_to_solar(29, month, year)
        if not res:
            return None
        d, m, y = res
        return date(y, m, d)
    try:
        return date(year, month, day)
    except ValueError:
        return None  # vd: 29/2 vào năm không nhuận


def holiday_span(h, year):
    """
    Kỳ nghỉ của dịp lễ h ứng với năm `year`.
    :return: (ngày_mốc, ngày_bắt_đầu, ngày_kết_thúc) hoặc None
    """
    anchor = _anchor_date(h, year)
    if anchor is None:
        return None
    start = anchor + timedelta(days=_int(h.get("offset"), 0))
    days = max(1, _int(h.get("days"), 1))
    return anchor, start, start + timedelta(days=days - 1)


def _spans_around(h, year):
    """Các kỳ nghỉ của h quanh năm `year` (năm trước / năm nay / năm sau)."""
    for y in (year - 1, year, year + 1):
        span = holiday_span(h, y)
        if span:
            yield span


def find_holiday(day, holidays, day_off_only=True):
    """
    Ngày `day` (date/datetime) có rơi vào dịp lễ nào không.
    :param day_off_only: True → chỉ xét dịp lễ được nghỉ (bỏ qua mục day_off=False như Noel)
    :return: (True, tên_lễ) hoặc (False, "")
    """
    if hasattr(day, "date"):
        day = day.date()
    for h in holidays or []:
        if not isinstance(h, dict):
            continue
        if day_off_only and not h.get("day_off", True):
            continue
        for _anchor, start, end in _spans_around(h, day.year):
            if start <= day <= end:
                return True, h.get("name", "Ngày lễ")
    return False, ""


def next_occurrence(h, today):
    """
    Kỳ nghỉ gần nhất chưa kết thúc (end >= today) của dịp lễ h.
    :return: (ngày_mốc, ngày_bắt_đầu, ngày_kết_thúc) hoặc None
    """
    if hasattr(today, "date"):
        today = today.date()
    best = None
    for span in _spans_around(h, today.year):
        if span[2] >= today and (best is None or span[1] < best[1]):
            best = span
    return best


# ---------------- 🔄 MIGRATE CẤU HÌNH CŨ ----------------
# Bản cũ ghi cứng ngày Dương của năm 2026 cho lễ Âm lịch (Tết 17/2, Giỗ Tổ 26/4),
# 30/4 - 1/5 chỉ khai 1 ngày, Noel bị tính là ngày nghỉ hưởng lương.
# Khóa: (tên, tháng, ngày) đúng như mặc định cũ → thay bằng mục mặc định mới cùng tên.
_LEGACY_DEFAULT_KEYS = {
    ("🧧 Tết Nguyên Đán (Âm Lịch)", 2, 17),
    ("👑 Giỗ Tổ Hùng Vương (10/3 Âm)", 4, 26),
    ("🇻🇳 Thống Nhất & Lao Động (30/4 - 1/5)", 4, 30),
    ("🎄 Lễ Giáng Sinh (Noel 25/12)", 12, 25),
}
_NEW_FIELDS = ("lunar", "offset", "days", "day_off")

# Tên lễ mặc định đời cũ (có emoji) → tên mới (giao diện không dùng emoji)
_LEGACY_NAMES = {
    "🎆 Tết Dương Lịch": "Tết Dương lịch",
    "🧧 Tết Nguyên Đán (Âm Lịch)": "Tết Nguyên Đán",
    "👑 Giỗ Tổ Hùng Vương (10/3 Âm)": "Giỗ Tổ Hùng Vương",
    "🇻🇳 Thống Nhất & Lao Động (30/4 - 1/5)": "Thống nhất & Lao động",
    "⭐ Quốc Khánh Việt Nam (2/9)": "Quốc khánh",
    "🎄 Lễ Giáng Sinh (Noel 25/12)": "Giáng sinh",
}
_SCHEDULE_KEYS = (("month", 1), ("day", 1), ("lunar", False), ("offset", 0), ("days", 1), ("day_off", True))


def _schedule(h):
    return tuple(h.get(k, d) for k, d in _SCHEDULE_KEYS)


def migrate_legacy_holidays(holidays, defaults):
    """
    Nâng cấp danh sách lễ đời cũ, giữ nguyên mọi chỉnh sửa của người dùng:
    - Mục mặc định ghi cứng ngày Dương 2026 (Tết 17/2, Giỗ Tổ 26/4...) → bản mặc định mới (Âm lịch, nhiều ngày)
    - Tên mặc định có emoji → tên mới không emoji (lịch nghỉ người dùng đã sửa thì giữ nguyên)
    - Lễ người dùng tự thêm có emoji trong tên → bỏ emoji
    :return: (danh_sách_mới, có_thay_đổi: bool)
    """
    from app.core.text_utils import strip_emoji

    if not isinstance(holidays, list):
        return holidays, False
    by_name = {d.get("name"): d for d in defaults}
    changed = False
    result = []
    for h in holidays:
        if not isinstance(h, dict):
            result.append(h)
            continue
        name = h.get("name")
        if name in _LEGACY_NAMES:
            new_name = _LEGACY_NAMES[name]
            default = by_name.get(new_name)
            stale_2026 = (
                not any(k in h for k in _NEW_FIELDS)
                and (name, _int(h.get("month")), _int(h.get("day"))) in _LEGACY_DEFAULT_KEYS
            )
            if default is not None and (stale_2026 or _schedule(h) == _schedule(default)):
                result.append(dict(default))
            else:
                result.append({**h, "name": new_name})
            changed = True
        elif isinstance(name, str) and strip_emoji(name) != name:
            result.append({**h, "name": strip_emoji(name) or name})
            changed = True
        else:
            result.append(h)
    return result, changed
