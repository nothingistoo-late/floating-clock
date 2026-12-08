"""
Tiện ích chữ: lọc emoji khỏi chuỗi hiển thị (giao diện không dùng emoji, chỉ dùng chữ & kaomoji).
"""
import re

# Emoji màu, cờ, biểu tượng thời tiết / đồ vật, ký tự nối (ZWJ, variation selector, keycap)
_EMOJI_RE = re.compile(
    "["
    "\U0001F000-\U0001FAFF"   # emoji chính (mặt cười, đồ vật, thời tiết, cờ ...)
    "\U0001F1E6-\U0001F1FF"   # chữ cái tạo cờ quốc gia
    "☀-⛿"           # biểu tượng (☀ ☕ ⚡ ⭐ ...)
    "✀-➿"           # dingbat (✨ ✅ ➕ ...)
    "⬀-⯿"           # mũi tên / ngôi sao (⭐ ⬇ ...)
    "⌚-⌛⏩-⏺"  # đồng hồ, nút media (⏳ ⏰ ⏸ ...)
    "️‍⃣"      # variation selector, ZWJ, keycap
    "]+"
)


def strip_emoji(text):
    """Bỏ emoji + gộp khoảng trắng thừa. Giữ nguyên chữ Việt, kaomoji, ký tự • – ✓."""
    if not isinstance(text, str):
        return text
    out = _EMOJI_RE.sub("", text)
    out = re.sub(r"[ \t]{2,}", " ", out)
    return out.strip()


def parse_number(text, label, low, high, allow_low=False):
    """
    Ô nhập số (chấp nhận dấu phẩy thập phân) → float trong khoảng (low, high] — hoặc [low, high] nếu allow_low.
    Chặn cả "inf" / "nan": float() nhận chúng nhưng làm hỏng mọi phép tính tiền phía sau.
    Sai → ValueError kèm câu báo lỗi dễ hiểu.
    """
    import math

    raw = str(text or "").strip().replace(",", ".")
    try:
        value = float(raw)
    except ValueError:
        raise ValueError(f"{label} phải là một con số") from None
    ok_low = value >= low if allow_low else value > low
    if not math.isfinite(value) or not ok_low or value > high:
        sign = "từ" if allow_low else "lớn hơn"
        raise ValueError(f"{label} phải {sign} {low:g} và không quá {high:g}")
    return value
