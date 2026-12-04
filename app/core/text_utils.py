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
