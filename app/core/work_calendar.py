"""
Work Calendar — lịch đi làm dùng cho bộ đếm tiền lương.

- Lịch cố định theo thứ trong tuần: config["salary"]["work_weekdays"] (0 = T2 ... 6 = CN).
- Đánh dấu từng ngày: config["salary"]["day_overrides"] = {"YYYY-MM-DD": "off" | "work"}
    "off"  → ngày đáng lẽ đi làm nhưng nghỉ (không tính lương)
    "work" → ngày đáng lẽ nghỉ nhưng đi làm (vd: làm thêm thứ 7) → cộng 1 ngày công
  Chỉ lưu những ngày KHÁC lịch cố định, nên file config luôn gọn.
- Ngày lễ rơi vào ngày đi làm cố định: nghỉ hưởng lương, không đổi Đi làm / Nghỉ được.
- Thời gian tăng ca từng ngày LƯU THEO PHÚT (số nguyên): config["salary"]["day_ot_minutes"] = {"YYYY-MM-DD": số phút}
    ngày đi làm theo lịch → số phút tăng ca SAU ca        × hệ số ngày thường (1.5)
    ngày làm thêm (vd: CN) → số phút đi làm cả ngày đó    × hệ số ngày nghỉ (2) — để trống = số giờ làm mỗi ngày
    ngày lễ                → số phút đi làm trong ngày lễ × hệ số ngày lễ (3), vẫn hưởng nguyên lương lễ
  (config bản thử trước lưu "day_ot_hours" theo giờ → đọc vẫn được, ghi lại sẽ đổi sang phút)
- Tiền thưởng theo ngày: config["salary"]["day_bonuses"] (cùng dạng với day_penalties bên dưới)
    cộng vào thu nhập của ngày đó & cả kỳ, CÓ tính vào thu nhập chịu thuế TNCN
- Trừ tiền (bị phạt / khấu trừ) theo ngày: config["salary"]["day_penalties"] = {"YYYY-MM-DD": {"amount": số tiền, "note": lý do}}
    trừ thẳng vào tiền nhận được của ngày đó & cả kỳ (không làm giảm thu nhập tính thuế)
- Ngày đi làm thiếu giờ (về sớm, nghỉ nửa buổi...): config["salary"]["day_work_hours"] = {"YYYY-MM-DD": số giờ}
    chỉ lưu khi ít hơn số giờ làm mỗi ngày → lương ngày đó = số giờ đã làm × đơn giá giờ

Lương ngày = Lương tháng ÷ số ngày đi làm cố định của tháng (hoặc kỳ lương) đó
→ đi làm đủ lịch thì cuối tháng / cuối kỳ luôn ra đúng 100% lương.
Đơn giá giờ = Lương ngày ÷ số giờ làm mỗi ngày; tiền tăng ca = số phút × (đơn giá giờ ÷ 60) × hệ số.
"""
import calendar
import math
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


# ================= Giờ tăng ca từng ngày =================
def finite_number(value, default):
    """Đọc số từ config: hỏng / âm / vô cực / NaN (file config bị sửa tay) → default."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) and v >= 0 else default


def get_work_hours(config):
    """Số giờ làm mỗi ngày (mẫu số đơn giá giờ), kẹp trong 1–24."""
    hours = finite_number((config.get("salary", {}) or {}).get("work_hours", 8.0), 8.0)
    return max(1.0, min(24.0, hours))


def get_work_minutes(config):
    """Số phút làm mỗi ngày (vd 8 giờ → 480)."""
    return int(round(get_work_hours(config) * 60))


def fmt_minutes(minutes, long=False):
    """
    Số phút → chuỗi giờ dễ đọc.
    ngắn: 90 → '1h30', 120 → '2h', 45 → '45p'      dài: '1 giờ 30 phút', '2 giờ', '45 phút'
    """
    m = max(0, int(round(minutes or 0)))
    h, mm = divmod(m, 60)
    if long:
        if h and mm:
            return f"{h} giờ {mm} phút"
        return f"{h} giờ" if h else f"{mm} phút"
    if h and mm:
        return f"{h}h{mm:02d}"
    return f"{h}h" if h else f"{mm}p"


def _hours_map(config, key):
    ov = (config.get("salary", {}) or {}).get(key)
    return ov if isinstance(ov, dict) else {}


def _save_hours_map(config, key, data, as_int=False):
    """Ghi lại bảng {ngày: giờ / phút}, bỏ giá trị hỏng / <= 0 và ngày quá cũ cho config gọn."""
    today = date.today()
    keep = {}
    for k, val in data.items():
        try:
            d = date.fromisoformat(k)
            v = int(round(float(val))) if as_int else float(val)
        except (TypeError, ValueError):
            continue
        if abs((d - today).days) <= _OVERRIDE_KEEP_DAYS and v > 0:
            keep[k] = v
    config.setdefault("salary", {})[key] = keep


def get_ot_minutes_map(config):
    """
    Bảng {ngày: số phút tăng ca}. Gộp cả dữ liệu cũ "day_ot_hours" (giờ, số lẻ) của bản thử trước → đổi ra phút.
    """
    sal = config.get("salary", {}) or {}
    out = {}
    legacy = sal.get("day_ot_hours")
    if isinstance(legacy, dict):
        for k, v in legacy.items():
            try:
                out[k] = int(round(float(v) * 60))
            except (TypeError, ValueError):
                continue
    cur = sal.get("day_ot_minutes")
    if isinstance(cur, dict):
        for k, v in cur.items():
            try:
                out[k] = int(round(float(v)))
            except (TypeError, ValueError):
                continue
    return {k: v for k, v in out.items() if v > 0}


def get_work_hours_map(config):
    return _hours_map(config, "day_work_hours")


def get_short_work_hours(day, config):
    """Ngày đi làm thiếu giờ: số giờ đã làm (< số giờ làm mỗi ngày). Đủ giờ / chưa nhập → None."""
    raw = get_work_hours_map(config).get(_as_date(day).isoformat())
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    return val if 0 < val < get_work_hours(config) else None


def set_day_work_hours(config, day, hours):
    """Lưu số giờ làm của ngày đi làm theo lịch. Rỗng / >= số giờ làm mỗi ngày → xóa (= đủ ngày)."""
    day = _as_date(day)
    data = dict(get_work_hours_map(config))
    try:
        hours = round(float(hours), 2) if hours not in (None, "") else 0.0
    except (TypeError, ValueError):
        hours = 0.0
    if 0 < hours < get_work_hours(config):
        data[day.isoformat()] = hours
    else:
        data.pop(day.isoformat(), None)
    _save_hours_map(config, "day_work_hours", data)


def get_stored_ot_minutes(day, config):
    """Số phút đã nhập cho 1 ngày (None nếu chưa nhập)."""
    val = get_ot_minutes_map(config).get(_as_date(day).isoformat())
    return val if val else None


def set_ot_minutes(config, day, minutes):
    """
    Lưu số phút tăng ca cho 1 ngày (làm tròn về phút nguyên, tối đa 24 giờ).
    Rỗng / <= 0 → xóa (ngày làm thêm quay về mặc định = số giờ làm mỗi ngày).
    """
    day = _as_date(day)
    data = dict(get_ot_minutes_map(config))
    try:
        minutes = int(round(float(minutes))) if minutes not in (None, "") else 0
    except (TypeError, ValueError):
        minutes = 0
    if minutes > 0:
        data[day.isoformat()] = min(minutes, 24 * 60)
    else:
        data.pop(day.isoformat(), None)
    _save_hours_map(config, "day_ot_minutes", data, as_int=True)
    config["salary"].pop("day_ot_hours", None)   # đã gộp sang phút → bỏ bảng giờ cũ


def add_ot_minutes(config, day, minutes):
    """Cộng thêm số phút vào 1 ngày (dùng khi dừng phiên tăng ca đang đếm trên đồng hồ)."""
    try:
        minutes = int(minutes)
    except (TypeError, ValueError):
        return
    if minutes <= 0:
        return
    status = get_day_status(day, config)
    planned = _as_date(day).weekday() in get_work_weekdays(config)
    base = get_stored_ot_minutes(day, config)
    if base is None:
        # Ngày làm thêm chưa nhập = đang tính mặc định cả ngày → cộng phiên tăng ca lên trên
        base = get_work_minutes(config) if (status == STATUS_WORK and not planned) else 0
    set_ot_minutes(config, day, base + minutes)


# ================= Tiền thưởng / tiền bị trừ (phạt) từng ngày =================
# Cùng dạng lưu: {"YYYY-MM-DD": {"amount": số tiền, "note": lý do}}; thưởng có thêm "tax_free": true nếu không tính thuế
PENALTY_KEY = "day_penalties"   # bị trừ (phạt / khấu trừ) → trừ vào tiền nhận, không giảm thu nhập tính thuế
BONUS_KEY = "day_bonuses"       # tiền thưởng → cộng vào thu nhập; tính thuế TNCN trừ khi đánh dấu "tax_free"


def _get_money_map(config, key):
    """Bảng {ngày: {"amount": số tiền, "note": lý do, "tax_free": bool}} (bỏ dòng hỏng / <= 0)."""
    raw = (config.get("salary", {}) or {}).get(key)
    out = {}
    if not isinstance(raw, dict):
        return out
    for k, v in raw.items():
        if isinstance(v, dict):
            amount, note, tax_free = v.get("amount"), v.get("note", ""), bool(v.get("tax_free", False))
        else:
            amount, note, tax_free = v, "", False
        try:
            amount = float(amount)
        except (TypeError, ValueError):
            continue
        if amount > 0:
            out[k] = {"amount": amount, "note": str(note or "").strip(), "tax_free": tax_free}
    return out


def _get_day_money(config, key, day):
    item = _get_money_map(config, key).get(_as_date(day).isoformat())
    return (item["amount"], item["note"]) if item else (0.0, "")


def _set_day_money(config, key, day, amount, note="", tax_free=False):
    """Lưu số tiền + lý do (+ cờ không tính thuế) cho 1 ngày. Số tiền rỗng / <= 0 → xóa."""
    day = _as_date(day)
    data = _get_money_map(config, key)
    try:
        amount = float(amount or 0)
    except (TypeError, ValueError):
        amount = 0.0
    if amount > 0:
        item = {"amount": round(amount), "note": str(note or "").strip()[:120]}
        if tax_free:
            item["tax_free"] = True
        data[day.isoformat()] = item
    else:
        data.pop(day.isoformat(), None)
    today = date.today()
    keep = {}
    for k, v in data.items():
        try:
            if abs((date.fromisoformat(k) - today).days) <= _OVERRIDE_KEEP_DAYS:
                v = dict(v)
                if not v.get("tax_free"):
                    v.pop("tax_free", None)   # chỉ lưu cờ khi bật, config gọn
                keep[k] = v
        except (TypeError, ValueError):
            continue
    config.setdefault("salary", {})[key] = keep


def get_penalty_map(config):
    return _get_money_map(config, PENALTY_KEY)


def get_day_penalty(day, config):
    """Số tiền bị trừ của 1 ngày → (số tiền, lý do); không có → (0, "")."""
    return _get_day_money(config, PENALTY_KEY, day)


def set_day_penalty(config, day, amount, note=""):
    _set_day_money(config, PENALTY_KEY, day, amount, note)


def get_bonus_map(config):
    return _get_money_map(config, BONUS_KEY)


def get_day_bonus(day, config):
    """Tiền thưởng của 1 ngày → (số tiền, lý do, không tính thuế?); không có → (0, "", False)."""
    item = get_bonus_map(config).get(_as_date(day).isoformat())
    return (item["amount"], item["note"], item["tax_free"]) if item else (0.0, "", False)


def set_day_bonus(config, day, amount, note="", tax_free=False):
    _set_day_money(config, BONUS_KEY, day, amount, note, tax_free)


def fmt_short_money(amount):
    """Số tiền gọn cho ô lịch: 50000 → '50k', 1500000 → '1,5tr'."""
    amount = abs(float(amount or 0))
    if amount >= 1_000_000:
        return f"{amount / 1_000_000:.1f}".rstrip("0").rstrip(".").replace(".", ",") + "tr"
    return f"{amount / 1000:.0f}k" if amount >= 1000 else f"{amount:.0f}đ"


def get_ot_multiplier(day, config, weekdays=None):
    """
    Hệ số tăng ca của 1 ngày theo Lịch đi làm: lễ > ngày nghỉ hằng tuần (ngoài lịch, vd: CN) > ngày thường.
    :return: (hệ số, nhãn)
    """
    day = _as_date(day)
    sal = config.get("salary", {}) or {}

    def _f(key, default):
        v = finite_number(sal.get(key, default), default)
        return v if v > 0 else default

    is_hol, hol_name = find_holiday(day, config.get("holidays") or [], day_off_only=True)
    if is_hol:
        return _f("ot_multiplier_holiday", 3.0), f"Ngày lễ ({hol_name})" if hol_name else "Ngày lễ"
    if weekdays is None:
        weekdays = get_work_weekdays(config)
    if day.weekday() not in weekdays:
        return _f("ot_multiplier_sunday", 2.0), "Chủ nhật" if day.weekday() == 6 else "Ngày nghỉ"
    return _f("ot_multiplier_weekday", 1.5), "Ngày thường"


def ot_round_down_enabled(config):
    """Có làm tròn xuống phút quy đổi mỗi ngày không (mặc định có — giống bảng lương chấm công)."""
    return bool((config.get("salary", {}) or {}).get("ot_round_down_minutes", True))


def ot_units(minutes, mult, config):
    """
    Số "phút quy đổi" của 1 ngày = số phút × hệ số.
    Bật làm tròn: bỏ phần lẻ của phút quy đổi trong ngày (vd 75 phút × 1.5 = 112,5 → 112),
    như cách máy chấm công / bảng lương công ty tính. Tiền tăng ca = phút quy đổi × đơn giá phút.
    """
    units = max(0.0, float(minutes or 0)) * float(mult)
    if ot_round_down_enabled(config):
        return float(math.floor(units + 1e-9))
    return units


def get_day_ot_minutes(day, config, weekdays=None, status=None):
    """
    Số phút tính tiền tăng ca thực tế của 1 ngày (0 nếu không có):
    - Ngày làm thêm ngoài lịch: số phút đã nhập, chưa nhập = số giờ làm mỗi ngày.
    - Ngày đi làm theo lịch / ngày lễ: số phút đã nhập.
    - Ngày nghỉ: 0.
    """
    day = _as_date(day)
    if weekdays is None:
        weekdays = get_work_weekdays(config)
    if status is None:
        status = get_day_status(day, config, weekdays)
    if status == STATUS_OFF:
        return 0
    stored = get_stored_ot_minutes(day, config)
    if status == STATUS_WORK and day.weekday() not in weekdays:
        return stored if stored is not None else get_work_minutes(config)
    return stored or 0


def reset_range(config, start, end):
    """Xóa mọi đánh dấu (Đi làm / Nghỉ, giờ làm thiếu, giờ tăng ca, tiền thưởng / bị trừ) trong khoảng [start, end] → quay về lịch cố định."""
    start, end = _as_date(start), _as_date(end)
    sal = config.setdefault("salary", {})

    def _outside(data):
        keep = {}
        for key, val in data.items():
            try:
                d = date.fromisoformat(key)
            except (TypeError, ValueError):
                continue
            if not (start <= d <= end):
                keep[key] = val
        return keep

    sal["day_overrides"] = _outside(get_day_overrides(config))
    sal["day_ot_minutes"] = _outside(get_ot_minutes_map(config))
    sal.pop("day_ot_hours", None)
    sal[PENALTY_KEY] = _outside(get_penalty_map(config))
    sal[BONUS_KEY] = _outside(get_bonus_map(config))
    sal["day_work_hours"] = _outside(get_work_hours_map(config))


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
        paid:     số ngày hưởng lương ngày theo lịch (đi làm theo lịch + nghỉ lễ);
                  ngày làm thêm ngoài lịch KHÔNG nằm ở đây mà tính theo giờ × hệ số (ot_units)
        worked:   số ngày đi làm (kể cả làm thêm)
        holiday:  số ngày nghỉ lễ hưởng lương
        off:      số ngày nghỉ trong lịch đi làm (bị trừ lương)
        extra:    số ngày làm thêm ngoài lịch
        penalty:  tổng tiền bị trừ (phạt / khấu trừ) trong khoảng
        bonus:    tổng tiền thưởng trong khoảng
        bonus_tax_free: phần tiền thưởng được đánh dấu không tính thuế
        short_hours: tổng số giờ làm thiếu ở các ngày đi làm theo lịch → bị trừ short_hours × đơn giá giờ
        ot_minutes: tổng số phút tăng ca + phút làm ngày làm thêm
        ot_hours:   = ot_minutes / 60 (chỉ để hiển thị)
        ot_units:   tổng (số phút × hệ số) → tiền tăng ca = ot_units × đơn giá phút
        ot_exempt_units: tổng (số phút × (hệ số − 1)) → phần tiền tăng ca được MIỄN thuế TNCN
                         (phần trả cao hơn so với giờ làm bình thường)
    """
    start, end = _as_date(start), _as_date(end)
    weekdays = get_work_weekdays(config)
    res = {"standard": 0, "paid": 0, "worked": 0, "holiday": 0, "off": 0, "extra": 0,
           "ot_minutes": 0, "ot_hours": 0.0, "ot_units": 0.0, "ot_exempt_units": 0.0, "short_hours": 0.0,
           "penalty": 0.0, "bonus": 0.0, "bonus_tax_free": 0.0}
    penalties = get_penalty_map(config)
    bonuses = get_bonus_map(config)
    work_hours = get_work_hours(config)
    cur = start
    while cur <= end:
        planned = cur.weekday() in weekdays
        status = get_day_status(cur, config, weekdays)
        if planned:
            res["standard"] += 1
        if status == STATUS_WORK:
            res["worked"] += 1
            if planned:
                res["paid"] += 1
                short = get_short_work_hours(cur, config)
                if short is not None:
                    res["short_hours"] += work_hours - short
            else:
                res["extra"] += 1
        elif status == STATUS_HOLIDAY:
            res["holiday"] += 1
            res["paid"] += 1
        elif planned:
            res["off"] += 1
        pen = penalties.get(cur.isoformat())
        if pen:
            res["penalty"] += pen["amount"]
        bon = bonuses.get(cur.isoformat())
        if bon:
            res["bonus"] += bon["amount"]
            if bon["tax_free"]:
                res["bonus_tax_free"] += bon["amount"]
        mins = get_day_ot_minutes(cur, config, weekdays, status)
        if mins > 0:
            res["ot_minutes"] += mins
            mult = get_ot_multiplier(cur, config, weekdays)[0]
            units = ot_units(mins, mult, config)
            res["ot_units"] += units
            res["ot_exempt_units"] += max(0.0, units - mins)   # phần trả cao hơn giờ thường
        cur += timedelta(days=1)
    res["ot_hours"] = res["ot_minutes"] / 60.0
    return res


def estimate_period_pay(start, end, config):
    """
    Ước tính lương cả kỳ theo Lịch đi làm.
    :return: dict(base, ot, ot_exempt, bonus, tax_exempt, gross, penalty, total, daily_rate, hourly_rate,
                  minute_rate, work_days, summary)
             tax_exempt = tổng khoản miễn thuế = ot_exempt + thưởng không tính thuế
             bonus     = tổng tiền thưởng trong kỳ
             gross     = lương + tăng ca + thưởng (trước khi trừ tiền phạt) — dùng tính thuế
             penalty   = tổng tiền bị trừ trong kỳ
             total     = gross − penalty (số tiền còn lại, chưa trừ BHXH / thuế)
             ot_exempt = phần tiền tăng ca được miễn thuế TNCN
             work_days = số ngày công quy đổi (trừ phần giờ làm thiếu), vd 25.5 — base/ot/total = 0 nếu chưa nhập lương.
    """
    s = summarize_days(start, end, config)
    monthly = finite_number((config.get("salary", {}) or {}).get("monthly", 0) or 0, 0.0)
    daily = monthly / s["standard"] if s["standard"] > 0 else 0.0
    hourly = daily / get_work_hours(config)
    base = max(0.0, daily * s["paid"] - hourly * s["short_hours"])
    minute_rate = hourly / 60.0
    ot = minute_rate * s["ot_units"]
    work_days = max(0.0, s["paid"] - s["short_hours"] / get_work_hours(config))
    ot_exempt = minute_rate * s["ot_exempt_units"]
    return {"base": base, "ot": ot, "ot_exempt": ot_exempt, "tax_exempt": ot_exempt + s["bonus_tax_free"],
            "bonus": s["bonus"], "gross": base + ot + s["bonus"], "penalty": s["penalty"],
            "total": base + ot + s["bonus"] - s["penalty"], "daily_rate": daily, "hourly_rate": hourly,
            "minute_rate": minute_rate, "work_days": work_days, "summary": s}
