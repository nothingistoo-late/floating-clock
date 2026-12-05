"""
Salary calculation and Payday Countdown Engine
Hỗ trợ tăng ca (OT session), BHXH NLĐ ước lượng, thuế TNCN ước lượng, gross/net trên đồng hồ.
"""
import calendar
import math
from datetime import datetime, timedelta
from app.core.holidays import find_holiday
from app.core.work_calendar import (
    STATUS_HOLIDAY,
    STATUS_OFF,
    STATUS_WORK,
    add_ot_minutes,
    fmt_minutes,
    fmt_short_money,
    get_day_ot_minutes,
    get_day_status,
    get_ot_multiplier,
    get_salary_period,
    get_day_bonus,
    get_day_penalty,
    get_short_work_hours,
    get_stored_ot_minutes,
    get_work_weekdays,
    estimate_period_pay,
    ot_units,
    summarize_days,
)
from app.core.tax_calculator import compute_income_tax, get_tax_settings
from app.messages import SALARY_TEXTS


def get_payday_countdown_info(now, payday_day=5):
    """
    Tính số ngày đếm ngược đến ngày nhận lương tiếp theo.
    Xử lý an toàn cho mọi ngày trong tháng (28, 29, 30, 31) không bị crash ValueError.
    """
    year = now.year
    month = now.month
    try:
        max_days_current = calendar.monthrange(year, month)[1]
        target_day = min(max(1, int(payday_day)), max_days_current)
        target_payday = datetime(year, month, target_day, 9, 0, 0)

        # Cùng ngày nhận lương → còn 0 ngày (tránh ceil buổi sáng ra 1)
        if now.date() == target_payday.date():
            return 0, target_payday.strftime("%d/%m/%Y")

        if now > target_payday:
            if month == 12:
                next_year = year + 1
                next_month = 1
            else:
                next_year = year
                next_month = month + 1
            max_days_next = calendar.monthrange(next_year, next_month)[1]
            target_day_next = min(max(1, int(payday_day)), max_days_next)
            target_payday = datetime(next_year, next_month, target_day_next, 9, 0, 0)

        diff_days = (target_payday.date() - now.date()).days
        return max(0, int(diff_days)), target_payday.strftime("%d/%m/%Y")
    except Exception:
        return 0, ""


def is_holiday_date(now, config):
    """
    Hôm nay có phải ngày NGHỈ LỄ (hưởng lương) không — hỗ trợ lễ Âm lịch & kỳ nghỉ nhiều ngày.
    Dịp lễ có day_off=False (vd: Noel) chỉ để đếm ngược, không tính là ngày nghỉ.
    """
    try:
        return find_holiday(now, config.get("holidays") or [], day_off_only=True)
    except Exception:
        return False, ""


def is_scheduled_workday(now, config):
    """
    Hôm nay có ca làm không (dùng cho báo tan làm, màu động, đếm ngược tan làm).
    - Bật tính lương: theo Lịch đi làm (thứ cố định + ngày đánh dấu nghỉ / làm thêm, trừ ngày lễ).
    - Tắt tính lương: giữ hành vi cũ — Chủ nhật & ngày lễ nghỉ, thứ 7 vẫn có ca theo sat_time.
    """
    if config.get("salary", {}).get("enabled", False):
        return get_day_status(now, config) == STATUS_WORK
    if now.weekday() == 6:
        return False
    if is_holiday_date(now, config)[0]:
        return False
    return True


def resolve_ot_multiplier(now, config):
    """
    Chọn hệ số OT theo ngày: lễ > ngày nghỉ hằng tuần (ngoài Lịch đi làm, vd: CN / T7 nghỉ) > ngày thường.
    Trả (multiplier, kind_label).
    """
    try:
        return get_ot_multiplier(now, config)
    except Exception:
        return float(config.get("salary", {}).get("ot_multiplier_weekday", 1.5)), "Ngày thường"


def _normalize_ot_time_str(raw):
    """Chuẩn hóa 'HH:MM' / 'HH:MM:SS' → 'HH:MM:SS' hoặc None (sai định dạng / ngoài khoảng 00:00–23:59)."""
    if not raw:
        return None
    s = str(raw).strip()
    parts = s.split(":")
    try:
        if len(parts) == 2:
            h, m, sec = int(parts[0]), int(parts[1]), 0
        elif len(parts) == 3:
            h, m, sec = int(parts[0]), int(parts[1]), int(parts[2])
        else:
            return None
    except Exception:
        return None
    if not (0 <= h <= 23 and 0 <= m <= 59 and 0 <= sec <= 59):
        return None
    return f"{h:02d}:{m:02d}:{sec:02d}"


def reset_ot_session_if_needed(config, now):
    """
    Sang ngày mới → xóa ot_start. Trả True nếu đã sửa config (caller nên save).
    """
    sal = config.setdefault("salary", {})
    today = now.strftime("%Y-%m-%d")
    ot_date = sal.get("ot_date", "") or ""
    if ot_date and ot_date != today:
        sal["ot_start"] = None
        sal["ot_date"] = ""
        return True
    return False


def set_ot_start(config, start_time_str, now=None):
    """Lưu phiên OT hôm nay. start_time_str: HH:MM hoặc HH:MM:SS."""
    now = now or datetime.now()
    norm = _normalize_ot_time_str(start_time_str)
    if not norm:
        raise ValueError("Giờ bắt đầu tăng ca không hợp lệ (HH:MM, từ 00:00 đến 23:59)")
    sal = config.setdefault("salary", {})
    sal["ot_start"] = norm
    sal["ot_date"] = now.strftime("%Y-%m-%d")
    return norm


def clear_ot_session(config, record_minutes=0):
    """
    Dừng phiên tăng ca.
    record_minutes: số phút tăng ca (nguyên) của phiên vừa dừng → cộng vào Lịch đi làm của ngày đó,
    để qua ngày mới tiền tăng ca vẫn được giữ trong lũy kế kỳ lương.
    """
    sal = config.setdefault("salary", {})
    ot_date = sal.get("ot_date", "") or ""
    try:
        minutes = int(record_minutes or 0)
    except (TypeError, ValueError):
        minutes = 0
    if ot_date and minutes > 0:
        try:
            add_ot_minutes(config, datetime.strptime(ot_date, "%Y-%m-%d").date(), minutes)
        except Exception:
            pass
    sal["ot_start"] = None
    sal["ot_date"] = ""


def get_bhxh_settings(config):
    """
    BHXH người lao động: (có trừ không, mức lương đóng, tỷ lệ %, số tiền đóng cả tháng).
    Bật "bhxh_round_thousand" (mặc định): số tiền đóng làm tròn tới nghìn gần nhất.
    """
    sal = config.get("salary", {}) or {}
    deduct = bool(sal.get("deduct_bhxh", True))
    try:
        base = float(sal.get("bhxh_base") or 0)
    except (TypeError, ValueError):
        base = 0.0
    if base <= 0:
        try:
            base = float(sal.get("monthly", 15000000) or 0)
        except (TypeError, ValueError):
            base = 0.0
    try:
        rate = float(sal.get("bhxh_rate_pct", 10.5))
    except (TypeError, ValueError):
        rate = 10.5
    amount = base * rate / 100.0 if deduct else 0.0
    if amount and sal.get("bhxh_round_thousand", True):
        # Làm tròn tới nghìn gần nhất như bảng lương (602.700 → 603.000, 602.400 → 602.000)
        amount = math.floor(amount / 1000.0 + 0.5) * 1000.0
    return deduct, base, rate, amount


def estimate_period_net(start, end, config, extra_gross=0.0, extra_exempt=0.0):
    """
    Ước tính cả kỳ lương theo Lịch đi làm: gross → trừ BHXH → trừ thuế TNCN → trừ tiền phạt → thực nhận.
    (Tiền phạt / khấu trừ không làm giảm thu nhập tính thuế.)
    extra_gross / extra_exempt: tiền tăng ca đang đếm trên đồng hồ (chưa ghi vào lịch) và phần miễn thuế của nó.
    """
    pay = estimate_period_pay(start, end, config)
    gross = pay["gross"] + float(extra_gross or 0)
    _deduct, _base, _rate, bhxh = get_bhxh_settings(config)
    tax = compute_income_tax(gross, pay["tax_exempt"] + float(extra_exempt or 0), bhxh, config)
    penalty = pay["penalty"]
    return {"pay": pay, "gross": gross, "bhxh": bhxh, "tax": tax, "penalty": penalty,
            "net": gross - bhxh - tax["tax"] - penalty}


def _fmt_vnd(amount):
    return f"{int(amount):,} đ".replace(",", ".")


def calculate_salary_info(now, config, get_today_departure_func):
    """
    Tính toán chi tiết tiền lương realtime (theo ngày & lũy kế tháng / chu kỳ nhận lương).
    Gồm OT (nếu đã bấm bắt đầu tăng ca) và BHXH ước lượng.
    """
    sal_cfg = config.get("salary", {})
    if not sal_cfg.get("enabled", False):
        return {}

    # Reset OT sang ngày mới (in-memory; caller có thể save nếu cần)
    reset_ot_session_if_needed(config, now)
    sal_cfg = config.get("salary", {})

    monthly = float(sal_cfg.get("monthly", 15000000))
    work_hours = max(1.0, float(sal_cfg.get("work_hours", 8.0)))

    # Kỳ lương (tháng dương / chu kỳ ngày lương) & thống kê ngày theo Lịch đi làm
    period_start, period_end, cycle_label = get_salary_period(now, config)
    period_sum = summarize_days(period_start, period_end, config)
    # Lương ngày = lương tháng ÷ số ngày đi làm theo lịch cố định của kỳ này
    # → đi làm đủ lịch thì cuối kỳ luôn đúng 100%, nghỉ ngày nào trừ đúng ngày đó
    standard_days = max(1, period_sum["standard"])

    daily_rate = monthly / standard_days
    hourly_rate = daily_rate / work_hours if work_hours > 0 else 0.0
    # Tăng ca tính theo PHÚT nguyên: tiền = số phút × đơn giá phút × hệ số
    minute_rate = hourly_rate / 60.0

    work_cfg = config.get("work_departure", {
        "start_time": "08:30",
        "mon_fri_time": "17:45",
        "sat_time": "16:00",
        "lunch_start": "12:00",
        "lunch_end": "13:15"
    })
    today_str = now.strftime("%Y-%m-%d")
    st_str = work_cfg.get("start_time", "08:30") + ":00"
    dep_time, _ = get_today_departure_func(now)
    ls_str = work_cfg.get("lunch_start", "12:00") + ":00"
    le_str = work_cfg.get("lunch_end", "13:15") + ":00"

    daily_earned = 0.0
    worked_hours = 0.0
    today_scheduled_hours = work_hours
    is_lunch = False
    try:
        dt_start = datetime.strptime(f"{today_str} {st_str}", "%Y-%m-%d %H:%M:%S")
    except Exception:
        dt_start = datetime.strptime(f"{today_str} 08:30:00", "%Y-%m-%d %H:%M:%S")
    try:
        # dep_time có thể đã có giây
        dep_norm = dep_time if len(str(dep_time).split(":")) >= 3 else f"{dep_time}:00"
        dt_end = datetime.strptime(f"{today_str} {dep_norm}", "%Y-%m-%d %H:%M:%S")
    except Exception:
        dt_end = datetime.strptime(f"{today_str} 17:45:00", "%Y-%m-%d %H:%M:%S")

    try:
        dt_lunch_start = datetime.strptime(f"{today_str} {ls_str}", "%Y-%m-%d %H:%M:%S")
        dt_lunch_end = datetime.strptime(f"{today_str} {le_str}", "%Y-%m-%d %H:%M:%S")

        if dt_start < dt_lunch_start < dt_lunch_end < dt_end:
            today_scheduled_sec = (dt_lunch_start - dt_start).total_seconds() + (dt_end - dt_lunch_end).total_seconds()
        elif dt_start < dt_lunch_start <= dt_end <= dt_lunch_end:
            today_scheduled_sec = (dt_lunch_start - dt_start).total_seconds()
        else:
            today_scheduled_sec = max(0.0, (dt_end - dt_start).total_seconds())

        if today_scheduled_sec <= 0:
            today_scheduled_sec = work_hours * 3600.0

        today_scheduled_hours = max(0.5, today_scheduled_sec / 3600.0)
        today_hourly_rate = daily_rate / today_scheduled_hours if today_scheduled_hours > 0 else hourly_rate

        if now <= dt_start:
            daily_earned = 0.0
            worked_hours = 0.0
        elif now >= dt_end:
            worked_hours = today_scheduled_hours
            daily_earned = daily_rate
        else:
            if dt_start < dt_lunch_start < dt_lunch_end < dt_end:
                if now < dt_lunch_start:
                    worked_sec = (now - dt_start).total_seconds()
                elif dt_lunch_start <= now < dt_lunch_end:
                    is_lunch = True
                    worked_sec = (dt_lunch_start - dt_start).total_seconds()
                else:
                    morning_sec = (dt_lunch_start - dt_start).total_seconds()
                    afternoon_sec = (now - dt_lunch_end).total_seconds()
                    worked_sec = morning_sec + afternoon_sec
            else:
                total_window_sec = (dt_end - dt_start).total_seconds()
                ratio = (now - dt_start).total_seconds() / max(1.0, total_window_sec)
                worked_sec = ratio * today_scheduled_sec

            worked_sec = max(0.0, min(today_scheduled_sec, worked_sec))
            worked_hours = worked_sec / 3600.0
            daily_earned = min(daily_rate, worked_hours * today_hourly_rate)
    except Exception:
        daily_earned = 0.0
        worked_hours = 0.0
        today_scheduled_hours = work_hours
        today_hourly_rate = hourly_rate

    # Lũy kế kỳ lương tới hôm qua: số ngày được tính lương (đi làm + nghỉ lễ), đã trừ ngày đánh dấu nghỉ
    # + tiền tăng ca / ngày làm thêm đã nhập trong Lịch đi làm (giờ × hệ số) − giờ làm thiếu
    yesterday = now.date() - timedelta(days=1)
    if yesterday >= period_start:
        past_sum = summarize_days(period_start, yesterday, config)
        past_work_days = past_sum["paid"]
        past_ot_pay = past_sum["ot_units"] * minute_rate
        past_short_pay = past_sum["short_hours"] * hourly_rate
        past_penalty = past_sum["penalty"]
        past_bonus = past_sum["bonus"]
    else:
        past_work_days = 0
        past_ot_pay = 0.0
        past_short_pay = 0.0
        past_penalty = 0.0
        past_bonus = 0.0

    # Trạng thái hôm nay theo Lịch đi làm
    weekdays = get_work_weekdays(config)
    today_status = get_day_status(now, config, weekdays)
    today_planned = now.weekday() in weekdays
    # Hôm nay là ngày làm thêm ngoài lịch (vd: CN) → cả ngày tính theo giờ × hệ số ngày nghỉ
    is_extra_day = today_status == STATUS_WORK and not today_planned
    # "is_weekend" = hôm nay nghỉ không lương (cuối tuần, hoặc ngày đã đánh dấu nghỉ)
    is_weekend = today_status == STATUS_OFF
    is_holiday, _holiday_name = is_holiday_date(now, config)
    # Ngày lễ trùng ngày làm: nghỉ nhưng vẫn hưởng nguyên lương ngày
    is_paid_holiday = today_status == STATUS_HOLIDAY
    if is_weekend:
        daily_earned = 0.0
        worked_hours = 0.0
    elif is_paid_holiday:
        daily_earned = daily_rate
        worked_hours = 0.0
        is_lunch = False

    # Hôm nay đi làm thiếu giờ (về sớm / nghỉ nửa buổi): chỉ đếm tới số giờ đã nhập
    today_short_hours = None
    if today_status == STATUS_WORK and today_planned:
        today_short_hours = get_short_work_hours(now, config)
        if today_short_hours is not None:
            cap = today_short_hours * hourly_rate
            daily_earned = cap if now >= dt_end else min(daily_earned, cap)

    day_mult, day_kind = resolve_ot_multiplier(now, config)
    extra_day_minutes = 0
    if is_extra_day:
        # Ngày làm thêm: đếm theo phút đã làm trong ca, tối đa số phút đã nhập cho ngày đó
        extra_day_minutes = get_day_ot_minutes(now, config, weekdays, today_status)
        worked_min = int(worked_hours * 60)
        paid_minutes = extra_day_minutes if now >= dt_end else min(worked_min, extra_day_minutes)
        daily_earned = ot_units(paid_minutes, day_mult, config) * minute_rate

    # Số phút tăng ca đã nhập sẵn cho hôm nay trong Lịch đi làm (ngày đi làm theo lịch / ngày lễ)
    today_logged_ot_minutes = 0
    if not is_extra_day and today_status != STATUS_OFF:
        today_logged_ot_minutes = get_stored_ot_minutes(now, config) or 0
    today_logged_ot_pay = ot_units(today_logged_ot_minutes, day_mult, config) * minute_rate

    # --- Tăng ca (OT session) ---
    ot_start_raw = sal_cfg.get("ot_start")
    ot_date = sal_cfg.get("ot_date", "") or ""
    ot_active = False
    ot_earned = 0.0
    ot_hours = 0.0
    ot_minutes = 0
    ot_start_display = ""
    ot_mult, ot_kind = day_mult, day_kind

    if ot_date == today_str and ot_start_raw:
        norm_ot = _normalize_ot_time_str(ot_start_raw)
        if norm_ot:
            try:
                dt_ot = datetime.strptime(f"{today_str} {norm_ot}", "%Y-%m-%d %H:%M:%S")
                # Ngày làm bình thường: OT chỉ tính từ sau giờ tan ca, tránh trả 2 lần
                # cho khoảng giờ đã nằm trong lương ca (vd: nhập OT từ 13:00 khi ca kết thúc 17:45)
                if not is_weekend and not is_holiday and dt_ot < dt_end:
                    dt_ot = dt_end
                ot_sec = max(0.0, (now - dt_ot).total_seconds())
                # Tính theo phút nguyên: đủ phút nào cộng tiền phút đó (khớp với số phút lưu khi dừng)
                ot_minutes = int(ot_sec // 60)
                ot_hours = ot_minutes / 60.0
                # Làm tròn phút quy đổi theo CẢ NGÀY (phút đã ghi + phút đang đếm), phần của phiên = tổng − đã ghi
                day_units = ot_units(today_logged_ot_minutes + ot_minutes, ot_mult, config)
                logged_units = ot_units(today_logged_ot_minutes, ot_mult, config)
                ot_earned = max(0.0, day_units - logged_units) * minute_rate
                ot_active = True
                ot_start_display = dt_ot.strftime("%H:%M")
            except Exception:
                pass

    # Nút OT: ngày làm → sau giờ tan ca; cuối tuần / ngày lễ → cả ngày (đi làm là tính OT)
    show_ot_button = bool(sal_cfg.get("enabled", False)) and (
        now >= dt_end or is_weekend or is_holiday
    )

    # Tiền thưởng đã ghi trong Lịch đi làm: cộng vào thu nhập hôm nay & cả kỳ (có tính thuế TNCN)
    today_bonus, today_bonus_note, _today_bonus_tax_free = get_day_bonus(now, config)
    month_bonus = past_bonus + today_bonus
    daily_gross = daily_earned + today_logged_ot_pay + ot_earned + today_bonus
    # Kỳ lương: ngày công đã qua + tăng ca đã qua + gross hôm nay
    month_base = max(0.0, past_work_days * daily_rate - past_short_pay) + past_ot_pay + past_bonus
    month_gross = month_base + daily_gross

    # --- BHXH NLĐ ước lượng ---
    deduct_bhxh, bhxh_base, bhxh_rate_pct, bhxh_month_full = get_bhxh_settings(config)

    progress = 0.0
    if monthly > 0:
        # Tiến độ trừ BHXH theo lương làm ra (không tính thưởng — BHXH đóng trên mức lương cố định)
        progress = max(0.0, min(1.0, (month_gross - month_bonus) / monthly))
    bhxh_month = bhxh_month_full * progress if deduct_bhxh else 0.0
    # Phần BHXH quy cho hôm nay theo tỷ lệ gross ngày / gross tháng
    if deduct_bhxh and month_gross > 0:
        bhxh_daily = bhxh_month * (daily_gross / month_gross)
    else:
        bhxh_daily = 0.0

    # --- Thuế TNCN ước lượng ---
    # Thuế lũy tiến tính trên CẢ KỲ (dự kiến đi làm đủ theo Lịch đi làm + tăng ca đã ghi + phiên đang đếm),
    # rồi trừ dần theo tiến độ lương như BHXH. Tính trên số đã kiếm tới hôm nay thì đầu kỳ thuế luôn = 0 → sai.
    tax_settings = get_tax_settings(config)
    tax_enabled = tax_settings["enabled"]
    tax_period = {"tax": 0.0, "taxable": 0.0, "deduction": 0.0, "exempt": 0.0, "parts": []}
    projected_gross = month_gross
    tax_month = tax_daily = 0.0
    if tax_enabled:
        session_exempt = max(0.0, ot_earned - ot_minutes * minute_rate) if ot_active else 0.0
        proj = estimate_period_net(period_start, period_end, config, ot_earned, session_exempt)
        projected_gross = max(proj["gross"], month_gross)
        tax_period = compute_income_tax(projected_gross, proj["tax"]["exempt"], bhxh_month_full, config, tax_settings)
        if projected_gross > 0:
            tax_month = tax_period["tax"] * min(1.0, month_gross / projected_gross)
        if month_gross > 0:
            tax_daily = tax_month * (daily_gross / month_gross)

    # Net = gross − BHXH − thuế (khoản nào tắt thì = 0)
    # Tiền bị trừ (phạt / khấu trừ) đã ghi trong Lịch đi làm: hôm nay & cả kỳ tới hôm nay
    # — trừ thẳng vào số tiền nhận được, không ảnh hưởng BHXH / thuế
    today_penalty, today_penalty_note = get_day_penalty(now, config)
    month_penalty = past_penalty + today_penalty

    daily_net = daily_gross - bhxh_daily - tax_daily - today_penalty
    month_net = month_gross - bhxh_month - tax_month - month_penalty

    clock_display = sal_cfg.get("clock_display", "gross")
    if clock_display not in ("gross", "net"):
        clock_display = "gross"

    daily_show = daily_net if clock_display == "net" else daily_gross - today_penalty
    month_show = month_net if clock_display == "net" else month_gross - month_penalty
    pct_month = (month_show / monthly) * 100.0 if monthly > 0 else 0.0

    is_hidden = sal_cfg.get("hidden", False)
    if ot_active and ot_earned > 0:
        ot_tag = f"  ·  tăng ca ×{ot_mult:g}"
    elif is_extra_day:
        ot_tag = f"  ·  làm thêm ×{day_mult:g}"
    elif today_logged_ot_minutes > 0:
        ot_tag = f"  ·  tăng ca {fmt_minutes(today_logged_ot_minutes)} ×{day_mult:g}"
    else:
        ot_tag = ""
    if today_short_hours is not None:
        ot_tag = f"  ·  làm {today_short_hours:g}h" + ot_tag
    if today_penalty > 0:
        ot_tag += f"  ·  bị trừ {fmt_short_money(today_penalty)}"
    if today_bonus > 0:
        ot_tag += f"  ·  thưởng {fmt_short_money(today_bonus)}"

    if is_hidden:
        daily_str = SALARY_TEXTS["hidden_daily"]
        month_str = SALARY_TEXTS["hidden_month"].format(cycle_label=cycle_label)
    elif is_weekend and not ot_active:
        daily_str = SALARY_TEXTS["weekend"]
        month_str = f"{cycle_label}  {_fmt_vnd(month_show)}  ·  {pct_month:.1f}%"
    elif is_paid_holiday and not ot_active:
        daily_str = SALARY_TEXTS["holiday"].format(daily=_fmt_vnd(daily_show))
        month_str = f"{cycle_label}  {_fmt_vnd(month_show)}  ·  {pct_month:.1f}%"
    elif (is_weekend or is_holiday) and ot_active:
        # Ngày nghỉ đi làm: toàn bộ là tăng ca, không có tiến độ ca thường
        daily_str = f"Hôm nay  {_fmt_vnd(daily_show)}{ot_tag}  ·  tăng ca {fmt_minutes(ot_minutes)}"
        month_str = f"{cycle_label}  {_fmt_vnd(month_show)}  ·  {pct_month:.1f}%"
    elif now < dt_start and not ot_active:
        daily_str = SALARY_TEXTS["before_work"].format(start_time=st_str[:5])
        month_str = f"{cycle_label}  {_fmt_vnd(month_show)}  ·  {pct_month:.1f}%"
    elif is_lunch and not ot_active:
        pct_day = (worked_hours / today_scheduled_hours) * 100.0 if today_scheduled_hours > 0 else 0.0
        lunch_txt = SALARY_TEXTS["lunch_break"]
        daily_str = f"Hôm nay  {_fmt_vnd(daily_show)}  ·  {pct_day:.0f}%  ·  {lunch_txt}"
        month_str = f"{cycle_label}  {_fmt_vnd(month_show)}  ·  {pct_month:.1f}%"
    elif now >= dt_end:
        pct_day = 100.0 if not is_weekend else 0.0
        after_txt = SALARY_TEXTS["after_work"]
        if ot_active:
            daily_str = f"Hôm nay  {_fmt_vnd(daily_show)}{ot_tag}  ·  tăng ca {fmt_minutes(ot_minutes)}"
        else:
            daily_str = f"Hôm nay  {_fmt_vnd(daily_show)}{ot_tag}  ·  {after_txt}"
        month_str = f"{cycle_label}  {_fmt_vnd(month_show)}  ·  {pct_month:.1f}%"
    else:
        pct_day = (worked_hours / today_scheduled_hours) * 100.0 if today_scheduled_hours > 0 else 0.0
        daily_str = f"Hôm nay  {_fmt_vnd(daily_show)}  ·  {pct_day:.0f}%{ot_tag}"
        month_str = f"{cycle_label}  {_fmt_vnd(month_show)}  ·  {pct_month:.1f}%"

    return {
        "daily_earned": daily_earned,
        "daily_gross": daily_gross,
        "daily_net": daily_net,
        "month_earned": month_show,  # tương thích code cũ
        "month_gross": month_gross,
        "month_net": month_net,
        "daily_str": daily_str,
        "month_str": month_str,
        "worked_hours": worked_hours,
        "today_scheduled_hours": today_scheduled_hours,
        "show_daily": sal_cfg.get("show_daily", True),
        "show_monthly": sal_cfg.get("show_monthly", True),
        "hidden": is_hidden,
        "hourly_rate": hourly_rate,
        "daily_rate": daily_rate,
        "monthly": monthly,
        "past_work_days": past_work_days,
        # Lịch đi làm của cả kỳ (để hiện "ngày công: đã qua / chuẩn" và số ngày nghỉ bị trừ)
        "standard_days": period_sum["standard"],
        "period_paid_days": period_sum["paid"],
        "period_off_days": period_sum["off"],
        "period_extra_days": period_sum["extra"],
        "period_ot_minutes": period_sum["ot_minutes"],
        "past_ot_pay": past_ot_pay,
        "is_extra_day": is_extra_day,
        "extra_day_minutes": extra_day_minutes,
        "today_logged_ot_minutes": today_logged_ot_minutes,
        "today_logged_ot_pay": today_logged_ot_pay,
        "today_short_hours": today_short_hours,
        "period_short_hours": period_sum["short_hours"],
        "period_start": period_start,
        "period_end": period_end,
        "today_status": today_status,
        "cycle_label": cycle_label,
        "clock_display": clock_display,
        "deduct_bhxh": deduct_bhxh,
        "bhxh_base": bhxh_base,
        "bhxh_rate_pct": bhxh_rate_pct,
        "bhxh_daily": bhxh_daily,
        "bhxh_month": bhxh_month,
        "bhxh_month_full": bhxh_month_full,
        "tax_enabled": tax_enabled,
        "tax_daily": tax_daily,
        "tax_month": tax_month,
        "tax_period_full": tax_period["tax"],
        "tax_taxable": tax_period["taxable"],
        "tax_deduction": tax_period["deduction"],
        "tax_exempt": tax_period["exempt"],
        "tax_parts": tax_period["parts"],
        "tax_dependents": tax_settings["dependents"],
        "projected_gross": projected_gross,
        "penalty_today": today_penalty,
        "penalty_today_note": today_penalty_note,
        "penalty_month": month_penalty,
        "bonus_today": today_bonus,
        "bonus_today_note": today_bonus_note,
        "bonus_month": month_bonus,
        "ot_active": ot_active,
        "ot_earned": ot_earned,
        "ot_hours": ot_hours,
        "ot_minutes": ot_minutes,
        "minute_rate": minute_rate,
        "ot_start_display": ot_start_display,
        "ot_multiplier_used": ot_mult,
        "ot_kind": ot_kind,
        "show_ot_button": show_ot_button,
        "dt_end_display": dt_end.strftime("%H:%M"),
        "is_weekend": is_weekend,
        "is_holiday": is_holiday,
        "after_work": now >= dt_end,
    }
