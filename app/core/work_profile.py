"""
Work Profile — "Hồ sơ công sở": thống kê đi làm dài hạn + bộ sưu tập huy hiệu.

Nguồn số liệu (đều nằm trên máy):
- Lịch đi làm (ngày công, nghỉ, lễ, tăng ca, thưởng) — config["salary"].
- Sổ giờ đến / về (WorkJournal).
- Số giờ dùng app (UsageStore — chỉ có khi đã bật "Lương của tôi đi đâu?").
- Heo đất mục tiêu (đã hoàn thành mục tiêu nào chưa).

Huy hiệu đã mở được lưu ở config["profile"]["badges"] = {mã: "YYYY-MM-DD"} — mở rồi là giữ luôn,
kể cả khi dữ liệu cũ đã bị dọn.

Sổ giờ đến / về được đọc theo Lịch đi làm HIỆN TẠI (CalendarJournalView): ngày sửa thành nghỉ sau đó thì
không tính, ngày làm thiếu giờ thì giờ tan làm lùi sớm tương ứng. Tăng ca tính giống bảng lương
(ngày làm thêm chưa nhập phút = cả ngày làm).

Module thuần logic (không Tk) — dễ test.
"""
from datetime import date, timedelta

from app.core.app_usage import SLACK_CATS
from app.core.savings_goals import earned_breakdown, get_goals
from app.core.work_calendar import (
    STATUS_WORK, adjacent_period, get_bonus_map, get_day_ot_minutes, get_day_status, get_ot_minutes_map,
    get_salary_period, get_short_work_hours, get_work_minutes, get_work_weekdays, summarize_days,
)
from app.core.work_journal import is_early_arrival, journal_summary, on_time_streaks, shift_hm

HISTORY_DAYS = 400

# (mã, tên, cách mở) — thứ tự hiển thị trên tường huy hiệu
BADGES = [
    ("early_bird", "Chim sớm", "Đến trước giờ làm ≥ 15 phút trong 10 ngày"),
    ("on_time_5", "Tan làm đúng giờ", "5 ngày làm liền về đúng giờ (sớm ≤ 10 phút, trễ ≤ 20 phút, không tăng ca)"),
    ("on_time_20", "Huyền thoại tan ca", "20 ngày làm liền về đúng giờ (sớm ≤ 10 phút, trễ ≤ 20 phút, không tăng ca)"),
    ("ot_10h", "Chiến thần OT", "Tăng ca ≥ 10 giờ trong 1 tháng (tính cả ngày làm thêm cuối tuần / lễ)"),
    ("night_owl", "Cú đêm văn phòng", "Ở lại tăng ca ≥ 3 giờ sau giờ tan làm của 1 ngày làm thường"),
    ("weekend", "Chiến binh cuối tuần", "Đi làm vào ngày nghỉ"),
    ("full_attendance", "Chuyên cần", "Trọn 1 kỳ lương không nghỉ ngày nào"),
    ("bonus", "Được thưởng nóng", "Ghi nhận 1 khoản tiền thưởng"),
    ("focus", "Tập trung tuyệt đối", "1 ngày dùng máy ≥ 4 giờ trong giờ làm mà lướt web < 10 phút "
                                     "(cần bật \"Lương của tôi đi đâu?\")"),
    ("slacker", "Chúa tể lướt web", "1 ngày lướt web ≥ 2 giờ trong giờ làm (cần bật \"Lương của tôi đi đâu?\")"),
    ("goal_done", "Heo đầy bụng", "Hoàn thành 1 mục tiêu Heo đất"),
    ("loyal_30", "Bạn thân đồng hồ", "Có mặt 30 ngày làm"),
]
BADGE_IDS = [b[0] for b in BADGES]
BADGE_NAMES = {b[0]: b[1] for b in BADGES}


def profile_settings(config):
    return config.setdefault("profile", {"badges": {}})


def unlocked_badges(config):
    """{mã: ngày mở} — chỉ giữ mã hợp lệ."""
    raw = profile_settings(config).get("badges")
    if not isinstance(raw, dict):
        return {}
    return {k: str(v)[:10] for k, v in raw.items() if k in BADGE_NAMES}


def period_bounds(kind, today, journal=None):
    """'month' (tháng này) / 'year' (năm nay) / 'all' (toàn bộ dữ liệu còn giữ) → (start, end)."""
    if kind == "year":
        return today.replace(month=1, day=1), today
    if kind == "all":
        start = today - timedelta(days=HISTORY_DAYS)
        if journal is not None and journal.days:
            start = max(start, date.fromisoformat(min(journal.days)))
        return start, today
    return today.replace(day=1), today


class CalendarJournalView:
    """
    Sổ giờ đến / về nhìn theo Lịch đi làm HIỆN TẠI (khi đang bật tính lương):
    - "ngày làm" lấy theo lịch bây giờ chứ không theo lúc ghi → sửa 1 ngày thành nghỉ / làm thêm sau đó vẫn đúng;
    - ngày làm thiếu giờ (vd 7 / 8 tiếng) → giờ tan làm lùi sớm tương ứng, về sớm hôm đó không bị tính "về sớm".
    Có cùng items() / days như WorkJournal để dùng chung các hàm phân tích.
    """

    def __init__(self, journal, config):
        self.journal = journal
        self.config = config

    @property
    def days(self):
        return self.journal.days

    def items(self, start=None, end=None):
        raw = self.journal.items(start, end)
        if not (self.config.get("salary", {}) or {}).get("enabled", False):
            return raw
        weekdays = get_work_weekdays(self.config)
        work_min = get_work_minutes(self.config)
        out = []
        for d, rec in raw:
            rec = dict(rec)
            rec["work"] = get_day_status(d, self.config, weekdays) == STATUS_WORK
            short = get_short_work_hours(d, self.config) if rec["work"] else None
            if short is not None:
                rec["dep"] = shift_hm(rec.get("dep"), -(work_min - short * 60))
            out.append((d, rec))
        return out


def _journal_view(journal, config):
    return CalendarJournalView(journal, config) if journal is not None else None


def ot_days(config, start, end):
    """
    [(ngày, phút tăng ca, có phải ngày làm thường)] trong [start, end] — tính giống bảng lương:
    ngày làm thêm ngoài lịch chưa nhập phút = cả ngày làm; ngày đã đánh dấu nghỉ = 0.
    """
    weekdays = get_work_weekdays(config)
    out = []
    cur = start
    while cur <= end:
        status = get_day_status(cur, config, weekdays)
        mins = get_day_ot_minutes(cur, config, weekdays, status)
        if mins > 0:
            out.append((cur, mins, status == STATUS_WORK and cur.weekday() in weekdays))
        cur += timedelta(days=1)
    return out


def _usage_days(usage_store):
    """[(ngày, tổng giây, giây lướt)] từ UsageStore."""
    if usage_store is None:
        return []
    cats = usage_store.cats
    out = []
    for key, labels in usage_store.days.items():
        try:
            d = date.fromisoformat(key)
        except (TypeError, ValueError):
            continue
        total = sum(labels.values())
        slack = sum(sec for lb, sec in labels.items() if cats.get(lb) in SLACK_CATS)
        out.append((d, total, slack))
    return out


def collect_stats(start, end, config, journal=None, usage_store=None, today_earned=0.0, today=None):
    """
    Số liệu cho thẻ Hồ sơ trong [start, end] (end thường là hôm nay).
    today_earned: lương đang chạy của hôm nay (realtime) — các ngày trước lấy từ Lịch đi làm.
    """
    today = today or date.today()
    end = min(end, today)
    days = summarize_days(start, end, config)
    money = earned_breakdown(start, min(end, today - timedelta(days=1)), config)
    earned = money["total"] + (today_earned if start <= today <= end else 0.0)
    ot_map = get_ot_minutes_map(config)
    view = _journal_view(journal, config)
    jr = journal_summary(view, ot_map, start, end) if view is not None else None
    streak, best = on_time_streaks(view, ot_map, today) if view is not None else (0, 0)
    usage = [u for u in _usage_days(usage_store) if start <= u[0] <= end]
    return {
        "worked": days["worked"], "off": days["off"], "holiday": days["holiday"], "extra": days["extra"],
        "ot_minutes": days["ot_minutes"], "ot_money": money["ot"], "bonus": days["bonus"],
        "earned": earned,
        "journal": jr, "streak": streak, "best_streak": best,
        "usage_total": sum(u[1] for u in usage), "usage_slack": sum(u[2] for u in usage),
    }


def _month_ot_max(days):
    months = {}
    for d, mins, _regular in days:
        key = d.strftime("%Y-%m")
        months[key] = months.get(key, 0) + mins
    return max(months.values(), default=0)


def evaluate_badges(config, journal=None, usage_store=None, today=None):
    """Tập mã huy hiệu đạt được theo dữ liệu hiện có (chưa tính các huy hiệu đã lưu từ trước)."""
    today = today or date.today()
    got = set()
    ot_map = {k: v for k, v in get_ot_minutes_map(config).items() if k <= today.isoformat()}
    view = _journal_view(journal, config)

    if view is not None:
        items = [(d, rec) for d, rec in view.items(end=today) if rec.get("work")]
        if sum(1 for _d, rec in items if is_early_arrival(rec)) >= 10:
            got.add("early_bird")
        _cur, best = on_time_streaks(view, ot_map, today)
        if best >= 5:
            got.add("on_time_5")
        if best >= 20:
            got.add("on_time_20")
        if len(items) >= 30:
            got.add("loyal_30")

    # Tăng ca theo đúng cách tính lương; "Cú đêm" chỉ xét ngày làm thường (ở lại sau giờ tan làm) —
    # đi làm cả ngày Chủ nhật / lễ đã có huy hiệu "Chiến binh cuối tuần".
    overtime = ot_days(config, today - timedelta(days=HISTORY_DAYS), today)
    if _month_ot_max(overtime) >= 600:
        got.add("ot_10h")
    if any(mins >= 180 for _d, mins, regular in overtime if regular):
        got.add("night_owl")

    history = summarize_days(today - timedelta(days=HISTORY_DAYS), today, config)
    if history["extra"] > 0:
        got.add("weekend")
    if any(k <= today.isoformat() for k in get_bonus_map(config)):
        got.add("bonus")

    # Kỳ lương gần nhất đã kết thúc: không nghỉ ngày nào. Lịch đi làm mặc định coi như đi đủ,
    # nên phải có sổ giờ đến / về cho phần lớn số ngày đó (mới cài app thì chưa tính).
    if view is not None:
        p_start, p_end, _ = get_salary_period(today, config)
        prev_start, prev_end, _ = adjacent_period(p_start, p_end, config, -1)
        prev = summarize_days(prev_start, prev_end, config)
        seen = sum(1 for _d, rec in view.items(prev_start, prev_end) if rec.get("work"))
        if prev["standard"] > 0 and prev["off"] == 0 and prev["worked"] > 0 and seen >= 0.8 * prev["worked"]:
            got.add("full_attendance")

    for d, total, slack in _usage_days(usage_store):
        if d >= today:
            continue   # hôm nay chưa xong
        if total >= 4 * 3600 and slack < 10 * 60:
            got.add("focus")
        if slack >= 2 * 3600:
            got.add("slacker")

    if any(g.get("done") for g in get_goals(config)):
        got.add("goal_done")
    return got


def unlock_new_badges(config, journal=None, usage_store=None, today=None):
    """Lưu các huy hiệu mới đạt vào config. → [mã mới mở] (theo thứ tự BADGES)."""
    today = today or date.today()
    have = unlocked_badges(config)
    new = [b for b in BADGE_IDS if b in evaluate_badges(config, journal, usage_store, today) and b not in have]
    if new:
        for b in new:
            have[b] = today.isoformat()
        profile_settings(config)["badges"] = have
    return new
