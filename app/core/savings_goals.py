"""
Savings Goals — "Heo đất mục tiêu": đặt mục tiêu (iPhone 25 triệu, đi Đà Lạt 5 triệu...) rồi xem
heo đầy dần theo lương chạy từng giây.

Cách tính: mỗi mục tiêu có "tỷ lệ bỏ heo" (vd 20% lương). Số tiền trong heo =
    số tiền có sẵn + tỷ lệ × (lương THỰC NHẬN từ lúc đặt mục tiêu tới giờ)
Lương lấy từ Lịch đi làm (ngày công, tăng ca, thưởng, bị trừ) — tính theo từng kỳ lương
cho đúng lương ngày của kỳ đó, cộng thêm số đang chạy realtime của hôm nay. Thực nhận = lương
× tỷ lệ (gross − BHXH − thuế TNCN) / gross ước tính cho cả kỳ (khoản nào tắt trong cài đặt thì không trừ).

- Các mục tiêu cùng trích từ 1 khoản lương → tổng % của các mục tiêu đang chạy không quá 100%.
- Sửa % hoặc số tiền trong heo → "chốt sổ": số đang có thành tiền có sẵn, tính lại từ lúc sửa
  (đổi % không làm thay đổi số đã tích được trước đó).

Module thuần logic (không Tk) — dễ test.
"""
import time
import uuid
from datetime import date, timedelta

from app.core.logger import log_exception_throttled
from app.core.salary_calculator import estimate_period_net
from app.core.work_calendar import (
    finite_number, get_salary_period, get_work_hours, summarize_days,
)

MAX_GOALS_FREE = 1
MAX_GOALS_PRO = 5
MAX_NAME_LEN = 40
MAX_PRICE = 100_000_000_000     # 100 tỷ — chặn số vô lý
DEFAULT_PCT = 20                # mặc định bỏ heo 20% lương
MAX_TOTAL_PCT = 100             # tổng % của các mục tiêu đang chạy


def _as_date(value, default=None):
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return default


def _clamp_int(value, lo, hi, default):
    try:
        v = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, v))


def clean_goal(raw):
    """Chuẩn hóa 1 mục tiêu đọc từ config; hỏng → None."""
    if not isinstance(raw, dict):
        return None
    name = " ".join(str(raw.get("name", "")).split())[:MAX_NAME_LEN]
    price = _clamp_int(raw.get("price"), 0, MAX_PRICE, 0)
    start = _as_date(raw.get("start"))
    if not name or price <= 0 or start is None:
        return None
    done = _as_date(raw.get("done"))
    return {
        "id": str(raw.get("id") or uuid.uuid4().hex[:8])[:16],
        "name": name,
        "price": price,
        "pct": _clamp_int(raw.get("pct"), 1, 100, DEFAULT_PCT),
        "saved": _clamp_int(raw.get("saved"), 0, MAX_PRICE, 0),
        "start": start.isoformat(),
        # Lương hôm nay đã chạy được bao nhiêu lúc đặt mục tiêu → không tính phần trước khi đặt
        "offset": max(0.0, finite_number(raw.get("offset", 0), 0.0)),
        "done": done.isoformat() if done else "",
    }


def goals_settings(config):
    return config.setdefault("goals", {"items": [], "show_on_clock": True})


def get_goals(config):
    items = goals_settings(config).get("items")
    if not isinstance(items, list):
        return []
    out = []
    for raw in items:
        g = clean_goal(raw)
        if g is not None:
            out.append(g)
    return out


def save_goals(config, goals):
    goals_settings(config)["items"] = [g for g in (clean_goal(x) for x in goals) if g is not None]


def new_goal(name, price, pct=DEFAULT_PCT, saved=0, today=None, offset=0.0):
    """Tạo mục tiêu mới (đã chuẩn hóa). Tên trống / giá <= 0 → ValueError."""
    g = clean_goal({
        "id": uuid.uuid4().hex[:8], "name": name, "price": price, "pct": pct, "saved": saved,
        "start": (today or date.today()).isoformat(), "offset": offset,
    })
    if g is None:
        raise ValueError("Mục tiêu cần có tên và số tiền lớn hơn 0")
    return g


def max_goals(is_pro):
    return MAX_GOALS_PRO if is_pro else MAX_GOALS_FREE


def running_goals(goals, is_pro):
    """Mục tiêu đang chạy: chưa đầy heo và nằm trong giới hạn của bản đang dùng (theo thứ tự)."""
    return [g for g in goals if not g["done"]][:max_goals(is_pro)]


def pct_in_use(goals, is_pro, exclude_id=None):
    """Tổng % lương các mục tiêu đang chạy đã trích (bỏ qua mục tiêu exclude_id — đang sửa)."""
    return sum(g["pct"] for g in running_goals(goals, is_pro) if g["id"] != exclude_id)


def pct_left(goals, is_pro, exclude_id=None):
    """Còn trích thêm được bao nhiêu % lương."""
    return max(0, MAX_TOTAL_PCT - pct_in_use(goals, is_pro, exclude_id))


def update_goal(goal, name, price, pct, current_amount, in_heo=None, extra=0, today=None, offset=0.0):
    """
    Sửa 1 mục tiêu → mục tiêu mới (đã chuẩn hóa). Tên trống / giá <= 0 → ValueError.
    current_amount: số đang có trong heo lúc sửa (tính theo cách cũ).
    in_heo: số người dùng sửa lại cho "đang có trong heo" (None / bằng số cũ làm tròn → giữ nguyên).
    extra: tiền bỏ heo thêm (thưởng Tết...).
    Đổi % / số trong heo / bỏ thêm → chốt sổ: saved = số mới, tính lại từ hôm nay (offset = lương thực
    nhận hôm nay đã chạy tới lúc sửa).
    """
    pct = _clamp_int(pct, 1, 100, goal["pct"])
    extra = max(0, _clamp_int(extra, 0, MAX_PRICE, 0))
    base = max(0.0, finite_number(current_amount, 0.0))
    typed = None if in_heo is None else _clamp_int(in_heo, 0, MAX_PRICE, None)
    amount_changed = typed is not None and typed != int(round(base))
    out = dict(goal, name=name, price=price)
    if pct != goal["pct"] or amount_changed or extra > 0:
        out.update(pct=pct, saved=(typed if amount_changed else base) + extra,
                   start=(today or date.today()).isoformat(), offset=offset)
    g = clean_goal(out)
    if g is None:
        raise ValueError("Mục tiêu cần có tên và số tiền lớn hơn 0")
    return g


# ---------------- Lương kiếm được ----------------
def take_home_ratio(period_start, period_end, config):
    """
    Tỷ lệ thực nhận của 1 kỳ lương = (gross − BHXH − thuế TNCN) / gross, ước tính cho CẢ kỳ
    (thuế lũy tiến tính trên cả kỳ mới đúng). BHXH / thuế đang tắt trong cài đặt → không trừ.
    """
    try:
        est = estimate_period_net(period_start, period_end, config)
    except Exception:
        log_exception_throttled(source="TakeHomeRatio")
        return 1.0
    gross = finite_number(est.get("gross", 0), 0.0)
    if gross <= 0:
        return 1.0
    kept = gross - finite_number(est.get("bhxh", 0), 0.0) - finite_number(est["tax"].get("tax", 0), 0.0)
    return max(0.0, min(1.0, kept / gross))


def earned_breakdown(start, end, config, with_net=False):
    """
    Lương kiếm được trong [start, end] theo Lịch đi làm, chưa trừ BHXH / thuế.
    Tách theo từng kỳ lương: lương ngày = lương tháng ÷ số ngày đi làm theo lịch của CẢ kỳ đó
    (giống cách tính trên đồng hồ).
    with_net=True: tính thêm "net" = (lương + tăng ca + thưởng) × tỷ lệ thực nhận của kỳ − bị trừ.
    :return: dict(base, ot, ot_minutes, bonus, penalty, total[, net])
    """
    res = {"base": 0.0, "ot": 0.0, "ot_minutes": 0, "bonus": 0.0, "penalty": 0.0, "total": 0.0, "net": 0.0}
    start, end = _as_date(start), _as_date(end)
    if start is None or end is None or end < start:
        return res
    sal = config.get("salary", {}) or {}
    monthly = finite_number(sal.get("monthly", 0) or 0, 0.0)
    work_hours = get_work_hours(config)
    cur = start
    while cur <= end:
        p_start, p_end, _label = get_salary_period(cur, config)
        chunk_end = min(p_end, end)
        standard = max(1, summarize_days(p_start, p_end, config)["standard"])
        s = summarize_days(cur, chunk_end, config)
        daily = monthly / standard
        hourly = daily / work_hours if work_hours > 0 else 0.0
        base = max(0.0, daily * s["paid"] - hourly * s["short_hours"])
        ot = hourly / 60.0 * s["ot_units"]
        res["base"] += base
        res["ot"] += ot
        res["ot_minutes"] += s["ot_minutes"]
        res["bonus"] += s["bonus"]
        res["penalty"] += s["penalty"]
        if with_net:
            res["net"] += (base + ot + s["bonus"]) * take_home_ratio(p_start, p_end, config) - s["penalty"]
        cur = chunk_end + timedelta(days=1)
    res["total"] = max(0.0, res["base"] + res["ot"] + res["bonus"] - res["penalty"])
    res["net"] = max(0.0, res["net"])
    return res


def earned_between(start, end, config):
    """Tổng lương kiếm được trong [start, end] (lương ngày công − giờ thiếu + tăng ca + thưởng − bị trừ)."""
    return earned_breakdown(start, end, config)["total"]


def today_earned(salary_info, ratio=1.0):
    """Lương hôm nay đang chạy (từ calculate_salary_info): gross × tỷ lệ thực nhận − tiền bị trừ hôm nay."""
    info = salary_info or {}
    gross = finite_number(info.get("daily_gross", 0), 0.0) * finite_number(ratio, 1.0)
    return max(0.0, gross - finite_number(info.get("penalty_today", 0), 0.0))


def goal_amount(goal, earned_since_start):
    """Số tiền đang có trong heo (chưa kẹp theo giá)."""
    return goal["saved"] + goal["pct"] / 100.0 * max(0.0, earned_since_start)


def goal_fraction(goal, earned_since_start):
    if goal["price"] <= 0:
        return 0.0
    return max(0.0, min(1.0, goal_amount(goal, earned_since_start) / goal["price"]))


def eta_workdays(goal, earned_since_start, daily_rate):
    """Còn khoảng bao nhiêu ngày làm nữa thì đầy heo (theo lương ngày hiện tại). Không tính được → None."""
    remain = goal["price"] - goal_amount(goal, earned_since_start)
    if remain <= 0:
        return 0
    per_day = goal["pct"] / 100.0 * finite_number(daily_rate, 0.0)
    if per_day <= 0:
        return None
    return int(-(-remain // per_day))   # làm tròn lên


class GoalProgress:
    """
    Tính tiến độ các mục tiêu (theo lương THỰC NHẬN), có cache phần lương các ngày đã qua và tỷ lệ
    thực nhận (đổi mỗi ngày / mỗi 60 giây để bắt kịp khi người dùng sửa Lịch đi làm / cài đặt thuế)
    — hôm nay thì lấy số realtime.
    """
    CACHE_SEC = 60

    def __init__(self, config, clock=time.monotonic):
        self.config = config
        self._clock = clock
        self._cache = {}     # (start, today) → (lúc tính, số tiền)

    def invalidate(self):
        self._cache.clear()

    def _cached(self, key, compute):
        hit = self._cache.get(key)
        now = self._clock()
        if hit is not None and now - hit[0] < self.CACHE_SEC:
            return hit[1]
        value = compute()
        if len(self._cache) > 32:
            self._cache.clear()
        self._cache[key] = (now, value)
        return value

    def _past_earned(self, start, today):
        return self._cached(("past", start, today), lambda: earned_breakdown(
            start, today - timedelta(days=1), self.config, with_net=True)["net"])

    def ratio(self, today):
        """Tỷ lệ thực nhận của kỳ lương chứa hôm nay."""
        def compute():
            p_start, p_end, _label = get_salary_period(today, self.config)
            return take_home_ratio(p_start, p_end, self.config)
        return self._cached(("ratio", today), compute)

    def today_take_home(self, today, salary_info):
        """Lương thực nhận hôm nay đã chạy tới giờ — dùng làm offset khi đặt / sửa mục tiêu."""
        return today_earned(salary_info, self.ratio(today))

    def earned_since(self, goal, today, salary_info):
        """Lương thực nhận từ lúc đặt mục tiêu tới giờ (đã trừ phần của hôm đặt trước giờ đặt)."""
        start = _as_date(goal["start"], today)
        if start > today:
            return 0.0
        total = self._past_earned(start, today) + self.today_take_home(today, salary_info) - goal.get("offset", 0.0)
        return max(0.0, total)

    def progress(self, goal, today, salary_info):
        """→ dict(amount, fraction, earned, eta) cho 1 mục tiêu."""
        earned = self.earned_since(goal, today, salary_info)
        daily_rate = finite_number((salary_info or {}).get("daily_rate", 0), 0.0) * self.ratio(today)
        return {
            "amount": min(goal["price"], goal_amount(goal, earned)),
            "fraction": goal_fraction(goal, earned),
            "earned": earned,
            "eta": eta_workdays(goal, earned, daily_rate),
        }
