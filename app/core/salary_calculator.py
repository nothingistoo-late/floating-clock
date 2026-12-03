"""
Salary calculation and Payday Countdown Engine
Hỗ trợ tăng ca (OT session), BHXH NLĐ ước lượng, gross/net trên đồng hồ.
"""
import calendar
from datetime import datetime, timedelta
from app.core.holidays import find_holiday
from app.core.work_calendar import (
    STATUS_HOLIDAY,
    STATUS_OFF,
    STATUS_WORK,
    get_day_status,
    get_salary_period,
    summarize_days,
)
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
    Chọn hệ số OT theo ngày: lễ > CN > ngày thường.
    Trả (multiplier, kind_label).
    """
    sal = config.get("salary", {})
    is_hol, hol_name = is_holiday_date(now, config)
    if is_hol:
        return float(sal.get("ot_multiplier_holiday", 3.0)), f"Ngày lễ ({hol_name})" if hol_name else "Ngày lễ"
    if now.weekday() == 6:
        return float(sal.get("ot_multiplier_sunday", 2.0)), "Chủ nhật"
    return float(sal.get("ot_multiplier_weekday", 1.5)), "Ngày thường"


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


def clear_ot_session(config):
    """Dừng phiên tăng ca."""
    sal = config.setdefault("salary", {})
    sal["ot_start"] = None
    sal["ot_date"] = ""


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
    yesterday = now.date() - timedelta(days=1)
    if yesterday >= period_start:
        past_work_days = summarize_days(period_start, yesterday, config)["paid"]
    else:
        past_work_days = 0

    # Trạng thái hôm nay theo Lịch đi làm
    today_status = get_day_status(now, config)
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

    # --- Tăng ca (OT session) ---
    ot_start_raw = sal_cfg.get("ot_start")
    ot_date = sal_cfg.get("ot_date", "") or ""
    ot_active = False
    ot_earned = 0.0
    ot_hours = 0.0
    ot_start_display = ""
    ot_mult, ot_kind = resolve_ot_multiplier(now, config)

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
                ot_hours = ot_sec / 3600.0
                ot_earned = ot_hours * hourly_rate * ot_mult
                ot_active = True
                ot_start_display = dt_ot.strftime("%H:%M")
            except Exception:
                pass

    # Nút OT: ngày làm → sau giờ tan ca; cuối tuần / ngày lễ → cả ngày (đi làm là tính OT)
    show_ot_button = bool(sal_cfg.get("enabled", False)) and (
        now >= dt_end or is_weekend or is_holiday
    )

    daily_gross = daily_earned + ot_earned
    # Tháng: past đầy đủ + gross hôm nay (không cap cứng bỏ OT — cap soft bằng monthly*1.5 nếu cần)
    month_base = past_work_days * daily_rate
    month_gross = month_base + daily_gross

    # --- BHXH NLĐ ước lượng ---
    deduct_bhxh = bool(sal_cfg.get("deduct_bhxh", True))
    bhxh_base = float(sal_cfg.get("bhxh_base") or 0)
    if bhxh_base <= 0:
        bhxh_base = monthly
    bhxh_rate_pct = float(sal_cfg.get("bhxh_rate_pct", 10.5))
    bhxh_month_full = bhxh_base * (bhxh_rate_pct / 100.0) if deduct_bhxh else 0.0

    progress = 0.0
    if monthly > 0:
        progress = max(0.0, min(1.0, month_gross / monthly))
    bhxh_month = bhxh_month_full * progress if deduct_bhxh else 0.0
    # Phần BHXH quy cho hôm nay theo tỷ lệ gross ngày / gross tháng
    if deduct_bhxh and month_gross > 0:
        bhxh_daily = bhxh_month * (daily_gross / month_gross)
    else:
        bhxh_daily = 0.0

    daily_net = daily_gross - bhxh_daily
    month_net = month_gross - bhxh_month

    clock_display = sal_cfg.get("clock_display", "gross")
    if clock_display not in ("gross", "net"):
        clock_display = "gross"
    if not deduct_bhxh:
        # net = gross khi tắt trừ
        daily_net = daily_gross
        month_net = month_gross

    daily_show = daily_net if clock_display == "net" else daily_gross
    month_show = month_net if clock_display == "net" else month_gross
    pct_month = (month_show / monthly) * 100.0 if monthly > 0 else 0.0

    is_hidden = sal_cfg.get("hidden", False)
    ot_tag = f" • +OT×{ot_mult:g}" if ot_active and ot_earned > 0 else ""

    if is_hidden:
        daily_str = SALARY_TEXTS["hidden_daily"]
        month_str = SALARY_TEXTS["hidden_month"].format(cycle_label=cycle_label)
    elif is_weekend and not ot_active:
        daily_str = SALARY_TEXTS["weekend"]
        month_str = f"📅 {cycle_label}: {_fmt_vnd(month_show)} ({pct_month:.1f}%)"
    elif is_paid_holiday and not ot_active:
        daily_str = SALARY_TEXTS["holiday"].format(daily=_fmt_vnd(daily_show))
        month_str = f"📅 {cycle_label}: {_fmt_vnd(month_show)} ({pct_month:.1f}%)"
    elif (is_weekend or is_holiday) and ot_active:
        # Ngày nghỉ đi làm: toàn bộ là tăng ca, không có tiến độ ca thường
        daily_str = f"💸 Ngày: {_fmt_vnd(daily_show)}{ot_tag} • OT {ot_hours:.2f}h"
        month_str = f"📅 {cycle_label}: {_fmt_vnd(month_show)} ({pct_month:.1f}%)"
    elif now < dt_start and not ot_active:
        daily_str = SALARY_TEXTS["before_work"].format(start_time=st_str[:5])
        month_str = f"📅 {cycle_label}: {_fmt_vnd(month_show)} ({pct_month:.1f}%)"
    elif is_lunch and not ot_active:
        pct_day = (worked_hours / today_scheduled_hours) * 100.0 if today_scheduled_hours > 0 else 0.0
        lunch_txt = SALARY_TEXTS["lunch_break"]
        daily_str = f"💸 Ngày: {_fmt_vnd(daily_show)} ({pct_day:.1f}%) • {lunch_txt}"
        month_str = f"📅 {cycle_label}: {_fmt_vnd(month_show)} ({pct_month:.1f}%)"
    elif now >= dt_end:
        pct_day = 100.0 if not is_weekend else 0.0
        after_txt = SALARY_TEXTS["after_work"]
        if ot_active:
            daily_str = f"💸 Ngày: {_fmt_vnd(daily_show)}{ot_tag} • OT {ot_hours:.2f}h"
        else:
            daily_str = f"💸 Ngày: {_fmt_vnd(daily_show)} ({pct_day:.0f}%) • {after_txt}"
        month_str = f"📅 {cycle_label}: {_fmt_vnd(month_show)} ({pct_month:.1f}%)"
    else:
        pct_day = (worked_hours / today_scheduled_hours) * 100.0 if today_scheduled_hours > 0 else 0.0
        daily_str = f"💸 Ngày: {_fmt_vnd(daily_show)} ({pct_day:.1f}%) • {worked_hours:.2f}h / {today_scheduled_hours:g}h{ot_tag}"
        month_str = f"📅 {cycle_label}: {_fmt_vnd(month_show)} ({pct_month:.1f}%)"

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
        "ot_active": ot_active,
        "ot_earned": ot_earned,
        "ot_hours": ot_hours,
        "ot_start_display": ot_start_display,
        "ot_multiplier_used": ot_mult,
        "ot_kind": ot_kind,
        "show_ot_button": show_ot_button,
        "dt_end_display": dt_end.strftime("%H:%M"),
        "is_weekend": is_weekend,
        "is_holiday": is_holiday,
        "after_work": now >= dt_end,
    }
