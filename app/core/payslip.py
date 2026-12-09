"""
Phiếu lương — xuất 1 kỳ lương ra trang HTML in đẹp (mở bằng trình duyệt → In → Lưu PDF).

- build_payslip(): gom số liệu 1 kỳ từ Lịch đi làm + cài đặt lương (dùng đúng bộ tính của đồng hồ:
  estimate_period_pay / estimate_period_net) → dict gồm các khoản thu nhập, khấu trừ, thực nhận
  và bảng chấm công từng ngày.
- render_payslip_html(): dict → chuỗi HTML (trang 1: phiếu lương, trang 2: bảng chấm công chi tiết).
- money_in_words(): 15103000 → "Mười lăm triệu một trăm linh ba nghìn đồng".

Không đụng Tk / Win32 → dễ kiểm thử. Trình bày kiểu phiếu lương in của phòng kế toán (đen trắng,
Times New Roman có sẵn trên Windows, bảng kẻ ô) → file nhẹ, in ra giấy / PDF rõ ràng.
"""
import html
from datetime import date, timedelta

from app.core.salary_calculator import estimate_period_net, get_bhxh_settings
from app.core.tax_calculator import get_tax_settings
from app.core.work_calendar import (
    STATUS_HOLIDAY, STATUS_WORK, fmt_minutes, get_bonus_map, get_day_ot_minutes, get_day_status,
    get_ot_multiplier, get_penalty_map, get_short_work_hours, get_work_hours, get_work_weekdays, ot_units,
)
from app.core.holidays import find_holiday

WEEKDAY_SHORT = ("T2", "T3", "T4", "T5", "T6", "T7", "CN")

# ---------------------------------------------------------------------
# Số tiền bằng chữ
# ---------------------------------------------------------------------
_DIGITS = ("không", "một", "hai", "ba", "bốn", "năm", "sáu", "bảy", "tám", "chín")
_GROUPS = ("", "nghìn", "triệu", "tỷ", "nghìn tỷ", "triệu tỷ")


def _read_triple(n, full):
    """Đọc 1 nhóm 3 chữ số. full=True: nhóm không đứng đầu → đọc cả "không trăm", "linh"."""
    h, t, u = n // 100, (n // 10) % 10, n % 10
    words = []
    if full or h:
        words += [_DIGITS[h], "trăm"]
    if t == 0:
        if u and (full or h):
            words.append("linh")
    elif t == 1:
        words.append("mười")
    else:
        words += [_DIGITS[t], "mươi"]
    if u:
        if u == 1 and t >= 2:
            words.append("mốt")
        elif u == 5 and t >= 1:
            words.append("lăm")
        elif u == 4 and t >= 2:
            words.append("tư")
        else:
            words.append(_DIGITS[u])
    return " ".join(words)


def money_in_words(amount):
    """Số tiền (làm tròn tới đồng) → chữ tiếng Việt, viết hoa chữ đầu, kết thúc bằng "đồng"."""
    n = int(round(max(0.0, float(amount or 0))))
    if n == 0:
        return "Không đồng"
    groups = []
    while n:
        groups.append(n % 1000)
        n //= 1000
    groups = groups[:len(_GROUPS)]
    parts = []
    for i in range(len(groups) - 1, -1, -1):
        if groups[i] == 0:
            continue
        text = _read_triple(groups[i], full=i < len(groups) - 1)
        parts.append(f"{text} {_GROUPS[i]}".strip())
    text = " ".join(parts)
    return text[:1].upper() + text[1:] + " đồng"


def fmt_vnd(amount):
    """1234567.4 → '1.234.567' (không kèm đơn vị — bảng đã ghi VNĐ ở tiêu đề cột)."""
    return f"{int(round(amount or 0)):,}".replace(",", ".")


def _fmt_num(x):
    """25.5 → '25,5'; 26.0 → '26'."""
    return f"{x:.2f}".rstrip("0").rstrip(".").replace(".", ",")


def _d(day):
    return day.strftime("%d/%m/%Y")


# ---------------------------------------------------------------------
# Gom số liệu
# ---------------------------------------------------------------------
def _day_rows(start, end, config, today):
    """Bảng chấm công từng ngày + tổng hợp tăng ca theo hệ số."""
    weekdays = get_work_weekdays(config)
    work_hours = get_work_hours(config)
    bonuses = get_bonus_map(config)
    penalties = get_penalty_map(config)
    holidays = config.get("holidays") or []
    rows, ot_groups = [], {}
    cur = start
    while cur <= end:
        key = cur.isoformat()
        planned = cur.weekday() in weekdays
        status = get_day_status(cur, config, weekdays)
        notes = []
        if status == STATUS_HOLIDAY:
            kind, label = "holiday", "Nghỉ lễ"
            hol = find_holiday(cur, holidays)[1]
            if hol:
                notes.append(hol)
            workday = 1.0
        elif status == STATUS_WORK and planned:
            kind, label = "work", "Đi làm"
            short = get_short_work_hours(cur, config)
            workday = short / work_hours if short is not None else 1.0
            if short is not None:
                notes.append(f"Làm {_fmt_num(short)}/{_fmt_num(work_hours)} giờ")
        elif status == STATUS_WORK:
            kind, label, workday = "extra", "Làm thêm", 0.0
        elif planned:
            kind, label, workday = "off", "Nghỉ", 0.0
        else:
            kind, label, workday = "weekend", "Nghỉ tuần", 0.0

        mins = get_day_ot_minutes(cur, config, weekdays, status)
        mult, mult_label = get_ot_multiplier(cur, config, weekdays)
        units = ot_units(mins, mult, config) if mins > 0 else 0.0
        if mins > 0:
            g = ot_groups.setdefault(mult, {"label": mult_label.split(" (")[0], "minutes": 0, "units": 0.0, "days": 0})
            g["minutes"] += mins
            g["units"] += units
            g["days"] += 1
        bonus = bonuses.get(key)
        penalty = penalties.get(key)
        if bonus and bonus["note"]:
            notes.append(f"Thưởng: {bonus['note']}")
        if penalty and penalty["note"]:
            notes.append(f"Trừ: {penalty['note']}")
        rows.append({
            "day": cur, "weekday": WEEKDAY_SHORT[cur.weekday()], "kind": kind, "status": label,
            "workday": workday, "ot_minutes": mins, "ot_mult": mult if mins > 0 else None, "ot_units": units,
            "bonus": bonus["amount"] if bonus else 0.0, "bonus_tax_free": bool(bonus and bonus["tax_free"]),
            "bonus_note": bonus["note"] if bonus else "",
            "penalty": penalty["amount"] if penalty else 0.0, "penalty_note": penalty["note"] if penalty else "",
            "notes": notes,
            "future": cur > today,
        })
        cur += timedelta(days=1)
    return rows, ot_groups


def build_payslip(start, end, config, period_label="", today=None):
    """Số liệu phiếu lương kỳ [start, end] — xem đầu file."""
    today = today or date.today()
    net = estimate_period_net(start, end, config)
    pay = net["pay"]
    s = pay["summary"]
    sal = config.get("salary", {}) or {}
    monthly = float(sal.get("monthly", 0) or 0)
    work_hours = get_work_hours(config)
    days, ot_groups = _day_rows(start, end, config, today)
    minute_rate = pay["minute_rate"]

    # ---- I. Thu nhập ----
    income = []
    base_notes = []
    if s["holiday"]:
        base_notes.append(f"Gồm {s['holiday']} ngày nghỉ lễ hưởng lương")
    if s["off"]:
        base_notes.append(f"Nghỉ không lương {s['off']} ngày (−{fmt_vnd(s['off'] * pay['daily_rate'])})")
    if s["short_hours"]:
        base_notes.append(f"Làm thiếu {_fmt_num(s['short_hours'])} giờ "
                          f"(−{fmt_vnd(s['short_hours'] * pay['hourly_rate'])})")
    income.append({
        "name": "Lương theo ngày công",
        "detail": f"{_fmt_num(pay['work_days'])} / {s['standard']} công × {fmt_vnd(pay['daily_rate'])}",
        "amount": pay["base"], "subs": [(n, None) for n in base_notes],
    })
    if ot_groups:
        subs = []
        for mult in sorted(ot_groups):
            g = ot_groups[mult]
            subs.append((f"{g['label']} ×{_fmt_num(mult)} · {fmt_minutes(g['minutes'], long=True)} "
                         f"({g['days']} ngày)", g["units"] * minute_rate))
        income.append({
            "name": "Tăng ca / làm thêm",
            "detail": f"{fmt_minutes(s['ot_minutes'], long=True)} · đơn giá {fmt_vnd(pay['hourly_rate'])}/giờ",
            "amount": pay["ot"], "subs": subs,
        })
    bonus_days = [r for r in days if r["bonus"] > 0]
    if bonus_days:
        income.append({
            "name": "Tiền thưởng",
            "detail": f"{len(bonus_days)} khoản" + (" · có khoản không tính thuế" if s["bonus_tax_free"] else ""),
            "amount": pay["bonus"],
            "subs": [(f"{r['day'].strftime('%d/%m')} · {r['bonus_note'] or 'Thưởng'}"
                      + (" (không tính thuế)" if r["bonus_tax_free"] else ""), r["bonus"]) for r in bonus_days],
        })
    gross = net["gross"]

    # ---- II. Khấu trừ ----
    deductions = []
    deduct_bhxh, bhxh_base, bhxh_rate, _amount = get_bhxh_settings(config)
    if deduct_bhxh and net["bhxh"] > 0:
        deductions.append({
            "name": "Bảo hiểm bắt buộc (BHXH, BHYT, BHTN)",
            "detail": f"{_fmt_num(bhxh_rate)}% × mức đóng {fmt_vnd(bhxh_base)}",
            "amount": net["bhxh"], "subs": [],
        })
    tax = net["tax"]
    if tax["enabled"]:
        ts = get_tax_settings(config)
        subs = []
        if tax["exempt"] > 0:
            subs.append(("Thu nhập miễn thuế (phần tăng ca cao hơn giờ thường, thưởng miễn thuế)", -tax["exempt"]))
        if tax["insurance"] > 0:
            subs.append(("Trừ bảo hiểm bắt buộc", -tax["insurance"]))
        dep_txt = f" + {ts['dependents']} người phụ thuộc × {fmt_vnd(ts['dependent_deduction'])}" if ts["dependents"] else ""
        subs.append((f"Giảm trừ gia cảnh: bản thân {fmt_vnd(ts['personal_deduction'])}{dep_txt}", -tax["deduction"]))
        subs.append(("Thu nhập tính thuế", tax["taxable"]))
        for lower, limit, rate, amount in tax["parts"]:
            rng = f"trên {fmt_vnd(lower)}" if limit is None else f"{fmt_vnd(lower)} – {fmt_vnd(limit)}"
            subs.append((f"Bậc {_fmt_num(rate)}% ({rng})", amount))
        deductions.append({
            "name": "Thuế thu nhập cá nhân",
            "detail": "Lũy tiến từng phần" if tax["tax"] > 0 else "Chưa tới mức phải nộp",
            "amount": tax["tax"], "subs": subs,
        })
    penalty_days = [r for r in days if r["penalty"] > 0]
    if penalty_days:
        deductions.append({
            "name": "Phạt / khấu trừ khác",
            "detail": f"{len(penalty_days)} khoản",
            "amount": net["penalty"],
            "subs": [(f"{r['day'].strftime('%d/%m')} · {r['penalty_note'] or 'Khấu trừ'}", r["penalty"])
                     for r in penalty_days],
        })
    total_deduct = sum(d["amount"] for d in deductions)

    return {
        "start": start, "end": end, "label": period_label, "today": today,
        "provisional": end >= today,
        "monthly": monthly, "standard_days": s["standard"], "work_hours": work_hours,
        "daily_rate": pay["daily_rate"], "hourly_rate": pay["hourly_rate"],
        "income": income, "gross": gross,
        "deductions": deductions, "total_deduct": total_deduct,
        "net": net["net"], "net_words": money_in_words(net["net"]),
        "days": days,
        "totals": {
            "workdays": sum(r["workday"] for r in days), "ot_minutes": s["ot_minutes"],
            "bonus": pay["bonus"], "penalty": net["penalty"],
            "worked": s["worked"], "off": s["off"], "holiday": s["holiday"], "extra": s["extra"],
        },
    }


# ---------------------------------------------------------------------
# Dựng HTML
# ---------------------------------------------------------------------
# Kiểu phiếu lương in của phòng kế toán: đen trắng, Times New Roman, bảng kẻ ô đầy đủ, mục I / II / III.
_CSS = """
*{box-sizing:border-box}
html{background:#E6E6E6}
body{margin:0;font-family:'Times New Roman',Times,serif;color:#000;font-size:14px;line-height:1.35}
.bar{text-align:center;padding:10px;font-family:Arial,sans-serif;font-size:12px;color:#333}
.bar button{font:inherit;font-size:13px;padding:5px 16px;margin-right:10px;cursor:pointer}
.page{width:210mm;min-height:297mm;margin:0 auto 16px;background:#fff;padding:15mm 16mm;
box-shadow:0 0 0 1px #CCC}
.top{display:flex;justify-content:space-between;font-size:13px}
.top .r{text-align:right}
h1{text-align:center;font-size:20px;margin:18px 0 2px;text-transform:uppercase}
.sub{text-align:center;font-style:italic;margin-bottom:14px}
.info{width:100%;border-collapse:collapse;margin-bottom:12px}
.info td{padding:2px 0;width:50%}
table.t{width:100%;border-collapse:collapse}
.t th,.t td{border:1px solid #000;padding:4px 6px;vertical-align:top;text-align:left}
.t th{background:#E8E8E8;font-weight:bold;text-align:center}
.t .c{text-align:center}
.t .n{text-align:right;white-space:nowrap}
.t tr.sec td{background:#F2F2F2;font-weight:bold}
.t tr.sub td{font-style:italic;font-size:13px;border-top:1px dotted #777}
.t tr.sub td.d{padding-left:20px}
.t tr.item + tr.sub td,.t tr.sub + tr.sub td{border-top:1px dotted #777}
.t tr.tot td{font-weight:bold}
.t tr.net td{font-weight:bold;font-size:16px;background:#F2F2F2}
.words{margin-top:8px}
.words i{font-style:italic}
.note{margin-top:14px;font-size:12px;font-style:italic;color:#333}
.att th,.att td{font-size:12.5px;padding:2px 5px}
.att tr.we td{background:#F2F2F2}
.att tr.fu td{color:#666}
.sum{margin:0 0 8px}
.pno{text-align:right;font-size:12px;margin-top:10px}
@media print{
  html{background:#fff}
  .bar{display:none}
  .page{margin:0;box-shadow:none;width:auto;min-height:auto;padding:4px 0 0}
  .page + .page{break-before:page;page-break-before:always}
  .t tr{break-inside:avoid}
  @page{size:A4;margin:14mm 15mm}
}
"""


def _e(text):
    return html.escape(str(text))


def _title_period(data):
    start, end = data["start"], data["end"]
    if start.day == 1 and (end + timedelta(days=1)).day == 1:
        return f"tháng {start.month:02d}/{start.year}"
    return f"kỳ {_d(start)} – {_d(end)}"


def _money_rows(roman, title, items, total_label):
    out = [f'<tr class="sec"><td class="c">{roman}</td><td colspan="2">{_e(title)}</td><td></td></tr>']
    if not items:
        out.append('<tr><td></td><td colspan="2"><i>Không có</i></td><td class="n">0</td></tr>')
    for i, it in enumerate(items, 1):
        out.append(f'<tr class="item"><td class="c">{i}</td><td>{_e(it["name"])}</td><td>{_e(it["detail"])}</td>'
                   f'<td class="n">{fmt_vnd(it["amount"])}</td></tr>')
        for text, amount in it["subs"]:
            amt = "" if amount is None else (("(" + fmt_vnd(-amount) + ")") if amount < 0 else fmt_vnd(amount))
            out.append(f'<tr class="sub"><td></td><td colspan="2" class="d">- {_e(text)}</td>'
                       f'<td class="n">{amt}</td></tr>')
    out.append(f'<tr class="tot"><td></td><td colspan="2">{_e(total_label)}</td><td class="n">{{total}}</td></tr>')
    return "".join(out)


def _attendance(data):
    t = data["totals"]
    out = [f'<p class="sum">Tổng hợp: đi làm {t["worked"] - t["extra"]} ngày; nghỉ lễ {t["holiday"]} ngày; '
           f'nghỉ không lương {t["off"]} ngày; làm thêm {t["extra"]} ngày; '
           f'tăng ca {fmt_minutes(t["ot_minutes"], long=True)}.</p>',
           '<table class="t att"><thead><tr><th>Ngày</th><th>Thứ</th><th>Trạng thái</th><th>Công</th>'
           '<th>Tăng ca</th><th>Hệ số</th><th>Thưởng</th><th>Bị trừ</th><th>Ghi chú</th></tr></thead><tbody>']
    for r in data["days"]:
        cls = " ".join(c for c, on in (("we", r["kind"] == "weekend"), ("fu", r["future"])) if on)
        out.append(
            f'<tr class="{cls}"><td class="c">{r["day"].strftime("%d/%m")}</td><td class="c">{r["weekday"]}</td>'
            f'<td>{_e(r["status"])}</td><td class="c">{_fmt_num(r["workday"]) if r["workday"] else ""}</td>'
            f'<td class="c">{fmt_minutes(r["ot_minutes"]) if r["ot_minutes"] else ""}</td>'
            f'<td class="c">{_fmt_num(r["ot_mult"]) if r["ot_mult"] else ""}</td>'
            f'<td class="n">{fmt_vnd(r["bonus"]) if r["bonus"] else ""}</td>'
            f'<td class="n">{fmt_vnd(r["penalty"]) if r["penalty"] else ""}</td>'
            f'<td>{_e("; ".join(r["notes"]))}</td></tr>')
    out.append(f'<tr class="tot"><td colspan="3" class="c">Cộng</td><td class="c">{_fmt_num(t["workdays"])}</td>'
               f'<td class="c">{fmt_minutes(t["ot_minutes"]) if t["ot_minutes"] else ""}</td><td></td>'
               f'<td class="n">{fmt_vnd(t["bonus"]) if t["bonus"] else ""}</td>'
               f'<td class="n">{fmt_vnd(t["penalty"]) if t["penalty"] else ""}</td><td></td></tr>')
    out.append("</tbody></table>")
    return "".join(out)


def render_payslip_html(data):
    period = _title_period(data)
    status = (f"Tạm tính đến ngày {_d(data['today'])} — các ngày còn lại tính theo lịch đi làm dự kiến"
              if data["provisional"] else f"Kỳ lương từ {_d(data['start'])} đến {_d(data['end'])}")
    top = (f'<div class="top"><div>Kỳ lương: {_d(data["start"])} – {_d(data["end"])}</div>'
           f'<div class="r">Ngày lập: {_d(data["today"])}</div></div>')
    income = _money_rows("I", "THU NHẬP", data["income"], "Tổng thu nhập (A)").replace(
        "{total}", fmt_vnd(data["gross"]))
    deduct = _money_rows("II", "CÁC KHOẢN KHẤU TRỪ", data["deductions"], "Tổng khấu trừ (B)").replace(
        "{total}", fmt_vnd(data["total_deduct"]))
    page1 = f"""
<section class="page">
  {top}
  <h1>Phiếu lương {period}</h1>
  <div class="sub">({_e(status)})</div>
  <table class="info"><tr>
    <td>Lương hợp đồng: <b>{fmt_vnd(data['monthly'])} đ/tháng</b></td>
    <td>Ngày công chuẩn: <b>{data['standard_days']} ngày</b> ({_fmt_num(data['work_hours'])} giờ/ngày)</td>
  </tr><tr>
    <td>Đơn giá ngày công: <b>{fmt_vnd(data['daily_rate'])} đ</b></td>
    <td>Đơn giá giờ: <b>{fmt_vnd(data['hourly_rate'])} đ</b></td>
  </tr></table>
  <table class="t">
    <colgroup><col style="width:9%"><col style="width:33%"><col><col style="width:19%"></colgroup>
    <thead><tr><th>STT</th><th>Khoản mục</th><th>Diễn giải</th><th>Số tiền (đồng)</th></tr></thead>
    <tbody>
      {income}
      {deduct}
      <tr class="net"><td class="c">III</td><td colspan="2">THỰC LĨNH (A − B)</td><td class="n">{fmt_vnd(data['net'])}</td></tr>
    </tbody>
  </table>
  <div class="words">Số tiền bằng chữ: <i>{_e(data['net_words'])}.</i></div>
  <div class="note">Ghi chú: phiếu do ứng dụng Floating Clock tính từ lịch đi làm và cài đặt lương người dùng
    tự nhập, dùng để tham khảo và đối chiếu với phiếu lương của công ty.</div>
  <div class="pno">Trang 1/2</div>
</section>"""
    page2 = f"""
<section class="page">
  {top}
  <h1>Bảng chấm công {period}</h1>
  <div class="sub">({_e(status)})</div>
  {_attendance(data)}
  <div class="note">Công: 1 = đủ ngày, số lẻ = làm thiếu giờ. Tăng ca ngày làm thêm và ngày lễ nhân theo hệ số tương ứng.</div>
  <div class="pno">Trang 2/2</div>
</section>"""
    return f"""<!DOCTYPE html>
<html lang="vi"><head><meta charset="utf-8">
<title>Phiếu lương {_e(period)}</title>
<style>{_CSS}</style></head>
<body>
<div class="bar"><button onclick="window.print()">In / Lưu PDF</button>Chọn máy in “Microsoft Print to PDF” hoặc “Lưu dưới dạng PDF”.</div>
{page1}
{page2}
</body></html>"""


def suggested_filename(start, end):
    if start.day == 1 and (end + timedelta(days=1)).day == 1:
        return f"Phieu-luong-{start.month:02d}-{start.year}.html"
    return f"Phieu-luong-{start.strftime('%d%m%Y')}-{end.strftime('%d%m%Y')}.html"
