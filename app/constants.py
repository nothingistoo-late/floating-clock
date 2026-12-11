"""
Constants and definitions for Top Floating Clock
"""

# Win32 API Constants for Click-through and Extended Styles
GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
# Tool window: không nút taskbar, không xuất hiện trong Alt+Tab
WS_EX_TOOLWINDOW = 0x00000080
# App window: ép cửa sổ lên taskbar — cần gỡ bỏ
WS_EX_APPWINDOW = 0x00040000

# SetWindowPos flags — bắt buộc SWP_FRAMECHANGED sau khi đổi WS_EX_TRANSPARENT
# nếu không Windows đôi khi giữ hit-test cũ (xuyên chuột "có style nhưng bấm vẫn dính")
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020
SWP_CLICKTHROUGH_REFRESH = SWP_NOSIZE | SWP_NOMOVE | SWP_NOZORDER | SWP_NOACTIVATE | SWP_FRAMECHANGED

# Win32 Hotkey Constants
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
VK_F8 = 0x77

# Pomodoro: giai đoạn → (khóa config, số phút mặc định, số phút tối đa); tối thiểu luôn là 1 phút
POMO_DURATION_LIMITS = {
    "work": ("pomo_work_min", 25, 120),
    "break": ("pomo_break_min", 5, 60),
    "long_break": ("pomo_long_break_min", 15, 60),
}

# Danh mục tọa độ kinh độ - vĩ độ các thành phố lớn tại Việt Nam
CITY_COORDINATES = {
    "Hà Nội": (21.0285, 105.8542),
    "TP. Hồ Chí Minh": (10.8231, 106.6297),
    "Đà Nẵng": (16.0544, 108.2022),
    "Hải Phòng": (20.8449, 106.6881),
    "Cần Thơ": (10.0452, 105.7469),
    "Nha Trang": (12.2388, 109.1967),
    "Đà Lạt": (11.9404, 108.4583),
    "Huế": (16.4637, 107.5909),
    "Vũng Tàu": (10.3460, 107.0843),
    "Quy Nhơn": (13.7830, 109.2197),
}

# Ánh xạ mã thời tiết Open-Meteo (WMO Weather interpretation codes)
WEATHER_CODE_MAP = {
    0: ("", "Nắng ráo"),
    1: ("", "Nắng nhẹ / Ít mây"),
    2: ("", "Có mây"),
    3: ("", "Nhiều mây"),
    45: ("", "Sương mù"),
    48: ("", "Sương mù lạnh"),
    51: ("", "Mưa phùn nhẹ"),
    53: ("", "Mưa phùn vừa"),
    55: ("", "Mưa phùn dày"),
    61: ("", "Mưa nhỏ"),
    63: ("", "Mưa vừa"),
    65: ("", "Mưa to"),
    71: ("", "Tuyết rơi nhẹ"),
    73: ("", "Tuyết rơi vừa"),
    75: ("", "Tuyết rơi dày"),
    80: ("", "Mưa rào nhẹ"),
    81: ("", "Mưa rào vừa"),
    82: ("", "Mưa rào rất to"),
    95: ("", "Giông bão"),
    96: ("", "Giông bão kèm mưa đá"),
    99: ("", "Giông bão dữ dội"),
}

from app.messages import MOTIVATIONAL_QUOTES

# 💬 GENZ MOTIVATION & QUOTES POOL (OFFLINE & CLOUD) - alias to app.messages
DEFAULT_QUOTES = MOTIVATIONAL_QUOTES

# 🚀 Thông tin phiên bản & Cập nhật GitHub
APP_VERSION = "v3.2.0"
GITHUB_REPO = "nothingistoo-late/floating-clock"
GITHUB_RELEASES_URL = f"https://github.com/{GITHUB_REPO}/releases"
GITHUB_API_LATEST_RELEASE = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
GITHUB_REPO_URL = f"https://github.com/{GITHUB_REPO}"

# ☕ Ủng hộ tác giả (menu chuột phải → "Ủng hộ tác giả...")
# - Ảnh mã QR (VietQR / Momo...): đặt file PNG vào app/assets/donate/qr.png — không có file thì ẩn phần QR.
# - Dòng nào để trống ("") thì không hiện. Nút "Tặng sao trên GitHub" luôn có.
DONATE_INFO = {
    "bank_name": "MB Bank",        # vd: "MB Bank"
    "account_number": "0339381305",   # vd: "0123456789"
    "account_name": "HOANG CHI TRUNG",     # vd: "NGUYEN VAN A"
    "transfer_note": "Ung ho Floating Clock",   # nội dung chuyển khoản gợi ý
    # (nhãn nút, liên kết) — liên kết trống thì ẩn nút
    "links": [
        ("Momo", ""),           # vd: "https://me.momo.vn/ten-cua-ban"
        ("Ko-fi", ""),          # vd: "https://ko-fi.com/ten-cua-ban"
    ],
}

# 💎 Floating Clock Pro (menu chuột phải → "Floating Clock Pro...")
# Người mua chuyển khoản tới tài khoản ở DONATE_INFO với nội dung "<transfer_prefix> <email>",
# tác giả tạo key bằng tools/make_key.py rồi gửi email thủ công.
PRO_INFO = {
    "price": 49000,                 # đồng
    "transfer_prefix": "FCPRO",
    # (nhãn nút, liên kết) để người mua nhắn tác giả — liên kết trống thì ẩn nút
    "contact_links": [
        ("Nhắn tác giả qua Facebook", ""),
        ("Nhắn qua Zalo", ""),
    ],
}


