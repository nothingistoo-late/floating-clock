"""
Thuế thu nhập cá nhân (TNCN) từ tiền lương — ước lượng theo tháng / kỳ lương.

Thu nhập tính thuế = Tổng thu nhập (gross)
                   − khoản được miễn thuế: phần tiền tăng ca trả cao hơn giờ làm bình thường
                     + tiền thưởng được đánh dấu "không tính thuế"
                   − BHXH / BHYT / BHTN người lao động đóng
                   − giảm trừ gia cảnh (bản thân + số người phụ thuộc)
Thuế = áp biểu thuế lũy tiến từng phần lên thu nhập tính thuế.

Mặc định theo quy định áp dụng từ kỳ tính thuế 2026:
- Giảm trừ bản thân 15.500.000 đ/tháng, mỗi người phụ thuộc 6.200.000 đ/tháng.
- Biểu thuế 5 bậc: đến 10tr 5% · 10–30tr 10% · 30–60tr 20% · 60–100tr 30% · trên 100tr 35%.
Tất cả chỉnh được ở tab Tiền Lương (config["salary"]["tax"]) phòng khi luật đổi.

Đây là số ƯỚC LƯỢNG theo tháng (như công ty tạm khấu trừ); số chính xác do quyết toán năm.
"""

import math

DEFAULT_PERSONAL_DEDUCTION = 15_500_000
DEFAULT_DEPENDENT_DEDUCTION = 6_200_000
# (mốc trên của bậc, thuế suất %) — bậc cuối mốc None = không giới hạn
DEFAULT_TAX_BRACKETS = [
    (10_000_000, 5),
    (30_000_000, 10),
    (60_000_000, 20),
    (100_000_000, 30),
    (None, 35),
]


def _num(value, default):
    try:
        v = float(value)
    except (TypeError, ValueError):
        return default
    return v if math.isfinite(v) and v >= 0 else default


def normalize_brackets(raw):
    """
    Chuẩn hóa biểu thuế [[mốc, %], ..., [None, %]] → list (mốc|None, %).
    Mốc phải tăng dần, bậc cuối không có mốc. Sai → ValueError.
    """
    if not isinstance(raw, (list, tuple)) or not raw:
        raise ValueError("Biểu thuế trống")
    out, prev = [], 0.0
    for i, item in enumerate(raw):
        limit, rate = item[0], float(item[1])
        if not (0 <= rate <= 100):
            raise ValueError("Thuế suất phải trong khoảng 0–100%")
        last = i == len(raw) - 1
        if last:
            out.append((None, rate))
            break
        limit = float(limit)
        if limit <= prev:
            raise ValueError("Mốc bậc thuế phải tăng dần")
        out.append((limit, rate))
        prev = limit
    return out


def get_tax_settings(config):
    """Đọc thiết lập thuế (thiếu / hỏng → dùng mặc định)."""
    tax = (config.get("salary", {}) or {}).get("tax") or {}
    try:
        brackets = normalize_brackets(tax.get("brackets")) if tax.get("brackets") else list(DEFAULT_TAX_BRACKETS)
    except (ValueError, TypeError, IndexError):
        brackets = list(DEFAULT_TAX_BRACKETS)
    try:
        dependents = max(0, int(tax.get("dependents", 0)))
    except (TypeError, ValueError):
        dependents = 0
    return {
        "enabled": bool(tax.get("enabled", False)),
        "dependents": dependents,
        "personal_deduction": _num(tax.get("personal_deduction"), DEFAULT_PERSONAL_DEDUCTION),
        "dependent_deduction": _num(tax.get("dependent_deduction"), DEFAULT_DEPENDENT_DEDUCTION),
        "brackets": brackets,
    }


def progressive_tax(taxable, brackets):
    """
    Thuế lũy tiến từng phần.
    :return: (tổng thuế, [(từ, đến|None, %, tiền thuế bậc đó), ...] — chỉ các bậc có phát sinh)
    """
    taxable = max(0.0, float(taxable or 0))
    total, parts, lower = 0.0, [], 0.0
    for limit, rate in brackets:
        if taxable <= lower:
            break
        upper = taxable if limit is None else min(taxable, limit)
        amount = (upper - lower) * rate / 100.0
        total += amount
        parts.append((lower, limit, rate, amount))
        if limit is None:
            break
        lower = limit
    return total, parts


def compute_income_tax(gross, exempt, insurance, config, settings=None):
    """
    Thuế TNCN của 1 tháng / kỳ lương.
    :param gross: tổng thu nhập kỳ (lương + tăng ca)
    :param exempt: khoản được miễn thuế (phần tăng ca trả cao hơn giờ thường + thưởng không tính thuế)
    :param insurance: BHXH/BHYT/BHTN người lao động đóng trong kỳ
    :return: dict(enabled, gross, exempt, insurance, deduction, taxable, tax, parts)
    """
    st = settings or get_tax_settings(config)
    deduction = st["personal_deduction"] + st["dependents"] * st["dependent_deduction"]
    taxable = max(0.0, float(gross) - float(exempt) - float(insurance) - deduction)
    tax, parts = progressive_tax(taxable, st["brackets"]) if st["enabled"] else (0.0, [])
    return {
        "enabled": st["enabled"],
        "gross": float(gross),
        "exempt": float(exempt),
        "insurance": float(insurance),
        "deduction": deduction,
        "taxable": taxable,
        "tax": tax,
        "parts": parts,
    }


def describe_brackets(brackets):
    """[(10tr,5), ..., (None,35)] → ('10, 30, 60, 100', '5, 10, 20, 30, 35') — để hiện trong ô nhập (đơn vị triệu)."""
    limits = ", ".join(f"{lim / 1_000_000:g}" for lim, _ in brackets if lim is not None)
    rates = ", ".join(f"{rate:g}" for _, rate in brackets)
    return limits, rates


def parse_brackets(limits_text, rates_text):
    """
    Ô nhập '10, 30, 60, 100' (triệu) + '5, 10, 20, 30, 35' (%) → biểu thuế.
    Số thuế suất phải nhiều hơn số mốc đúng 1 (bậc cuối không giới hạn). Sai → ValueError.
    """
    def _split(text):
        return [p.strip().replace(",", ".") for p in str(text).replace(";", ",").split(",") if p.strip()]

    try:
        limits = [float(x) * 1_000_000 for x in _split(limits_text)]
        rates = [float(x.rstrip("%")) for x in _split(rates_text)]
    except ValueError:
        raise ValueError("Mốc và thuế suất chỉ nhập số, cách nhau bằng dấu phẩy") from None
    if len(rates) != len(limits) + 1:
        raise ValueError(f"Có {len(limits)} mốc thì cần {len(limits) + 1} thuế suất (bậc cuối là phần vượt mốc cao nhất)")
    return normalize_brackets([[lim, r] for lim, r in zip(limits + [None], rates)])


def brackets_to_config(brackets):
    """Biểu thuế → dạng lưu JSON [[mốc|null, %], ...]."""
    return [[lim, rate] for lim, rate in brackets]
