"""
Giờ làm trong ngày: giờ tan làm hôm nay, % ngày làm đã qua, ngữ cảnh chọn câu động viên.
Chỉ đọc config["work_departure"], không đụng giao diện.
"""
from datetime import datetime

VN_DAYS = ("Thứ 2", "Thứ 3", "Thứ 4", "Thứ 5", "Thứ 6", "Thứ 7", "Chủ Nhật")
NEAR_DEPARTURE_MIN = 30      # còn từ ngần này phút trở xuống thì coi là sắp tan làm


def normalize_time_str(time_str, default="00:00:00"):
    """Đảm bảo chuỗi giờ luôn chuẩn định dạng HH:MM:SS kể cả khi người dùng nhập HH:MM"""
    if not time_str:
        return default
    parts = str(time_str).strip().split(":")
    if len(parts) == 2:
        parts.append("00")
    if len(parts) != 3:
        return default
    return ":".join(p.zfill(2) for p in parts)


def at_time(now, time_str, default="00:00:00"):
    """Mốc giờ `time_str` của ngày `now`. Giờ sai định dạng (vd "25:99") → ValueError."""
    return datetime.strptime(f"{now:%Y-%m-%d} {normalize_time_str(time_str, default)}", "%Y-%m-%d %H:%M:%S")


def departure_info(config, now):
    """(giờ tan làm hôm nay "HH:MM:SS", tên thứ)."""
    work_cfg = config.get("work_departure", {})
    if now.weekday() == 5:
        dep_time = work_cfg.get("sat_time", "16:00")
    else:
        dep_time = work_cfg.get("mon_fri_time", "17:45")
    return dep_time + ":00", VN_DAYS[now.weekday()]


def departure_datetime(config, now):
    return at_time(now, departure_info(config, now)[0], "17:45:00")


def workday_progress(config, now):
    """% ngày làm đã qua (0..100)."""
    try:
        start = at_time(now, config.get("work_departure", {}).get("start_time", "08:30"), "08:30:00")
        end = departure_datetime(config, now)
    except ValueError:
        return 0.0
    total = (end - start).total_seconds()
    if total <= 0:
        return 0.0
    return max(0.0, min(100.0, (now - start).total_seconds() / total * 100.0))


def is_near_departure(config, now):
    """Trong vòng 30 phút trước giờ tan làm."""
    try:
        left_min = (departure_datetime(config, now) - now).total_seconds() / 60.0
    except ValueError:
        return False
    return 0 <= left_min <= NEAR_DEPARTURE_MIN


def quote_context(now):
    """Ngữ cảnh để chọn câu động viên (khóa của MOTIVATIONAL_QUOTES)."""
    if now.weekday() == 4 and now.hour >= 14:
        return "friday"
    if now.weekday() == 5:
        return "saturday"
    for start, end, tag in ((16, 18, "leaving_soon"), (11, 13, "lunch"), (6, 11, "morning"), (13, 16, "afternoon")):
        if start <= now.hour < end:
            return tag
    return "night"
