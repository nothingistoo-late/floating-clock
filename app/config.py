"""
Configuration manager for Top Floating Clock
"""
import copy
import json
import os
import shutil
import sys
from datetime import datetime

from app.core import secret_store
from app.core.holidays import migrate_legacy_holidays
from app.messages import HOLIDAYS_DATA

if getattr(sys, 'frozen', False):
    APP_DIR = os.path.dirname(sys.executable)
    BUNDLE_DIR = getattr(sys, '_MEIPASS', APP_DIR)
else:
    # app/config.py is in app/, root project dir is parent
    APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    BUNDLE_DIR = APP_DIR

DATA_DIR_NAME = "FloatingClock"
CONFIG_NAME = "clock_config.json"


def resolve_data_dir(frozen, app_dir, local_appdata):
    """
    Thư mục lưu dữ liệu người dùng (config, log).
    - Bản exe (cài đặt / portable / Microsoft Store): %LOCALAPPDATA%\\FloatingClock
      → luôn ghi được, kể cả khi app cài vào Program Files hay WindowsApps (chỉ đọc).
    - Chạy từ mã nguồn (dev): ngay thư mục dự án, không đụng tới cấu hình của bản đã cài.
    """
    if not frozen or not local_appdata:
        return app_dir
    return os.path.join(local_appdata, DATA_DIR_NAME)


def _ensure_dir(path, fallback):
    try:
        os.makedirs(path, exist_ok=True)
        return path
    except OSError:
        return fallback


DATA_DIR = _ensure_dir(
    resolve_data_dir(getattr(sys, "frozen", False), APP_DIR, os.environ.get("LOCALAPPDATA")),
    APP_DIR,
)
CONFIG_FILE = os.path.join(DATA_DIR, CONFIG_NAME)
# Bản ≤ v2.7 lưu config cạnh file exe
LEGACY_CONFIG_FILE = os.path.join(APP_DIR, CONFIG_NAME)


def migrate_legacy_config(legacy_file=None, config_file=None):
    """
    Bản cũ lưu config cạnh exe → chép sang thư mục dữ liệu mới (chỉ 1 lần, khi chỗ mới chưa có).
    GIỮ NGUYÊN file cũ: lỡ quay về bản cũ thì cấu hình vẫn còn.
    :return: True nếu đã chép
    """
    legacy_file = legacy_file or LEGACY_CONFIG_FILE
    config_file = config_file or CONFIG_FILE
    if os.path.normcase(os.path.abspath(legacy_file)) == os.path.normcase(os.path.abspath(config_file)):
        return False
    if os.path.exists(config_file) or not os.path.isfile(legacy_file):
        return False
    try:
        shutil.copy2(legacy_file, config_file)
        return True
    except OSError:
        return False

DEFAULT_CONFIG = {
    "x": None,
    "y": 10,
    "opacity": 0.90,
    "font_size": 20,
    # (cũ) màu của giao diện đời trước — giờ màu lấy theo app/ui/theme.py, giữ khóa cho config cũ đọc được
    "text_color": "#00FFCC",
    "bg_color": "#0f131a",
    "border_color": "#2a3447",
    "clock_text_color": "",          # Màu số giờ cố định; rỗng = theo màu chữ của giao diện Sáng / Tối
    "locked": False,
    "click_through": False,
    "mini_mode": False,              # Chế độ thu nhỏ tối giản (chỉ hiện mỗi số giờ)
    "dynamic_time_color": True,      # Tự động đổi màu theo thời gian
    "mode": "clock",                 # "clock", "target_time", "timer", "stopwatch", "pomodoro"
    "mascot": "",                    # (cũ) linh vật emoji ở dòng phụ — giao diện mới không dùng emoji
    "show_seconds": True,
    "show_ms": False,
    "show_date": True,
    "show_sublabel": True,
    "show_quote": True,
    "show_progress": True,
    "sound_enabled": True,
    "time_format_12h": False,
    # Work Departure Schedule
    "target_time_str": "17:45:00",
    "target_time_label": "Tan làm",
    "target_time_active": True,
    "target_time_is_work": True,         # Luôn tự động theo dõi lịch tan làm của ngày hôm nay
    "work_departure": {
        "start_time": "08:30",
        "mon_fri_time": "17:45",
        "sat_time": "16:00",
        "lunch_start": "12:00",
        "lunch_end": "13:15",
        "auto_schedule": True
    },
    # AI Quotes API Configuration
    "ai_quotes": {
        "enabled": True,
        "provider": "gemini",    # "gemini", "openai", "groq", "custom"
        "api_key": "",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "gemini_model": "gemini-flash-latest",  # alias luôn trỏ Gemini Flash mới nhất
        "auto_refresh_min": 15
    },
    # Hydration & Posture reminder
    "water_reminder": {
        "enabled": True,
        "interval_min": 45
    },
    # Timer settings
    "timer_duration": 300,
    "timer_remaining": 300,
    "timer_state": "stopped",
    # Alarms list
    "alarms": [
        {"id": 1, "time": "07:00", "label": "Thức dậy / Buổi sáng", "enabled": False, "repeat": True},
        {"id": 2, "time": "12:00", "label": "Giờ ăn trưa & nghỉ ngơi", "enabled": False, "repeat": True},
        {"id": 3, "time": "17:45", "label": "Hết giờ làm việc / Tan ca", "enabled": False, "repeat": True}
    ],
    # Pomodoro settings
    "pomo_work_min": 25,
    "pomo_break_min": 5,
    "pomo_long_break_min": 15,
    "pomo_cycles": 4,
    # Mẹo của mèo (app/services/tip_service.py): bật / tắt + các mẹo đã nhắc
    "tips": {"enabled": True, "seen": []},
    # Realtime Salary Ticker (Bộ đếm tiền lương theo giây: Ngày & Tháng)
    "salary": {
        "enabled": False,
        "show_daily": True,
        "show_monthly": True,
        "monthly": 15000000,
        "work_days": 22,            # (cũ) chỉ dùng để suy ra work_weekdays cho config đời trước
        "work_weekdays": [0, 1, 2, 3, 4],   # Lịch đi làm cố định: 0 = T2 ... 6 = CN
        "day_overrides": {},        # {"YYYY-MM-DD": "off" | "work"} — ngày nghỉ / làm thêm khác lịch
        "day_work_hours": {},       # {"YYYY-MM-DD": giờ} — ngày đi làm thiếu giờ (về sớm / nửa buổi)
        "day_bonuses": {},          # {"YYYY-MM-DD": {"amount": tiền, "note": lý do, "tax_free": true?}} — tiền thưởng
        "day_penalties": {},        # {"YYYY-MM-DD": {"amount": tiền, "note": lý do}} — tiền bị trừ (phạt / khấu trừ)
        "day_ot_minutes": {},       # {"YYYY-MM-DD": phút} — phút tăng ca / phút làm ngày làm thêm (× hệ số)
        "work_hours": 8.0,
        "calc_cycle": "calendar_month",  # "calendar_month" hoặc "payday_cycle"
        "hidden": False,
        # Tăng ca: bấm nút sau tan làm → nhập giờ bắt đầu → đếm realtime × hệ số
        "ot_multiplier_weekday": 1.5,
        "ot_multiplier_sunday": 2.0,
        "ot_multiplier_holiday": 3.0,
        "ot_round_down_minutes": True,  # phút quy đổi (phút × hệ số) mỗi ngày làm tròn xuống, như bảng lương chấm công
        "ot_start": None,           # "HH:MM:SS" hoặc null
        "ot_date": "",              # YYYY-MM-DD — reset session khi đổi ngày
        # BHXH NLĐ (ước lượng realtime)
        "deduct_bhxh": True,
        "bhxh_base": 0,             # 0 = dùng monthly
        "bhxh_rate_pct": 10.5,
        "bhxh_round_thousand": True,   # tiền đóng BHXH làm tròn tới nghìn gần nhất (602.700 → 603.000)
        # Thuế TNCN (ước lượng) — mặc định theo quy định từ kỳ tính thuế 2026, sửa được ở tab Tiền Lương
        "tax": {
            "enabled": False,
            "dependents": 0,                     # số người phụ thuộc
            "personal_deduction": 15500000,      # giảm trừ bản thân / tháng
            "dependent_deduction": 6200000,      # giảm trừ mỗi người phụ thuộc / tháng
            # [mốc trên của bậc (đ) | null = không giới hạn, thuế suất %]
            "brackets": [[10000000, 5], [30000000, 10], [60000000, 20], [100000000, 30], [None, 35]],
        },
        # Hiển thị trên đồng hồ: "gross" | "net" (net = đã trừ BHXH và thuế nếu bật)
        "clock_display": "gross",
    },
    # Focus MIT Task (Mục tiêu quan trọng trong ngày)
    "focus_task": {
        "enabled": False,
        "text": "🎯 Hoàn thành công việc trước 17h45",
        "done": False
    },
    # Milestone & Payday Countdown (Đếm ngược ngày lương & Lễ)
    "payday_day": 5,
    # Lễ Âm lịch tự tính theo từng năm — định dạng xem app/core/holidays.py
    "holidays": copy.deepcopy(HOLIDAYS_DATA),
    # System Monitor (CPU & RAM)
    "show_sys_monitor": False,
    # Auto-Hide on edge (Tự thu gọn khi rời chuột)
    "auto_hide": False,
    "hide_clock_with_dialogs": True,   # mở bảng (Bảng điều khiển, Lịch đi làm...) → tạm ẩn đồng hồ, đóng hết thì hiện lại
    # Weather Forecast (Dự báo thời tiết Open-Meteo)
    "weather": {
        "enabled": True,
        "city_name": "Hà Nội",
        "lat": 21.0285,
        "lon": 105.8542,
        "auto_refresh_min": 30
    },
    # Focus Ambient Sound (Âm thanh nền tập trung tự nhiên)
    "focus_sound": {
        "enabled": False,
        "sound_type": "rain",
        "volume": 50
    },
    # Xem YouTube khi rê chuột vào đồng hồ (mpv nhúng, phát trực tuyến)
    "youtube": {
        "last_url": "",
        "width": 480,               # bề rộng popup video (px), cao tự theo 16:9
        "volume": 70,
        "hover_enabled": True,
        "opacity": 1.0,             # độ đậm khung video khi hiện (0.4 = mờ nhiều, 1.0 = rõ hẳn)
        "loop": "off",              # "off" hết thì dừng | "one" lặp 1 video | "all" lặp cả danh sách
        "hover_delay_sec": 3.0,     # giữ chuột trên đồng hồ bao lâu (giây) mới chuyển sang video
        "quality": "720",           # chất lượng video: "1080" | "720" | "480" | "360"
        "speed": 1.0                # tốc độ phát
    },
    # Auto Check Updates from GitHub (Tự kiểm tra cập nhật)
    "check_updates_on_startup": True,
    # Giao diện: "light" (Sáng mềm, mặc định) | "dark" (Than chì) — xem app/ui/theme.py
    "ui_theme": "light",
    "last_update_check_date": "",
    # 💎 Floating Clock Pro — key bản quyền (xem app/core/license.py)
    "license": {"key": ""},
    # "Lương của tôi đi đâu?" — đếm thời gian dùng app trong giờ làm (chỉ lưu trên máy, mặc định TẮT)
    "usage_tracking": {
        "enabled": False,
        "idle_min": 3,              # rời chuột / phím quá bao nhiêu phút thì thôi đếm (xem video / họp: 30 phút)
        "slack_alert": True,        # mèo nhắc khi lướt (MXH / mua sắm / đọc báo) liên tục quá lâu
        "slack_alert_min": 15,      # ... quá bao nhiêu phút (5 – 120), nhắc lại mỗi lần thêm chừng ấy phút
    },
    # Tàng hình khi chia sẻ / chụp màn hình (Pro)
    "hide_from_capture": False,
    # Heo đất mục tiêu: [{id, name, price, pct (% lương bỏ heo), saved (có sẵn), start, offset, done}]
    "goals": {"items": [], "show_on_clock": True},
    # Hồ sơ công sở: huy hiệu đã mở {mã: "YYYY-MM-DD"}
    "profile": {"badges": {}},
    # Ghi giờ đến / về (giờ dùng máy đầu & cuối mỗi ngày) cho Hồ sơ công sở — chỉ lưu trên máy
    "work_journal": {"enabled": True},
    # Nhóm tính năng đang dùng {mã nhóm: bool}, thiếu = bật (xem app/core/features.py)
    "features": {},
    # Phím tắt đã đổi {mã thao tác: phím}, chỉ ghi phím khác mặc định (xem app/core/shortcuts.py)
    "shortcuts": {},
    # Biểu tượng ở khay hệ thống (cạnh đồng hồ Windows)
    "tray_icon": True,
    # Gửi kèm thông báo Windows khi tới giờ (báo thức, hết giờ, Pomodoro, tan làm); cần tray_icon
    "windows_notify": False,
    # Đã qua màn hình chào lần đầu mở app
    "onboarded": False,
}



def deep_merge(base, override):
    """
    Hòa trộn đệ quy cấu hình override vào base để đảm bảo không bị thiếu key con
    khi người dùng nâng cấp từ phiên bản cũ.
    """
    result = copy.deepcopy(base)
    for key, value in override.items():
        if key in result and isinstance(result[key], dict) and isinstance(value, dict):
            result[key] = deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


# ---------------- 🔐 BÍ MẬT TRONG CONFIG (API key) ----------------
# Trên đĩa: "api_key" để trống, "api_key_protected" = "dpapi:..." (xem app/core/secret_store.py).
# Trong bộ nhớ: "api_key" là chữ thường như cũ → các module khác không phải đổi gì.
SECRET_FIELDS = (("ai_quotes", "api_key"),)
PROTECTED_SUFFIX = "_protected"


def encrypt_secrets_for_disk(config_dict):
    """Bản sao để ghi ra file: bí mật → DPAPI. KHÔNG sửa dict đang dùng trong app."""
    out = dict(config_dict)
    for section, field in SECRET_FIELDS:
        sec = config_dict.get(section)
        if not isinstance(sec, dict):
            continue
        sec = dict(sec)
        sec.pop(field + PROTECTED_SUFFIX, None)
        plain = str(sec.get(field) or "").strip()
        if plain:
            try:
                sec[field + PROTECTED_SUFFIX] = secret_store.protect(plain)
                sec[field] = ""
            except Exception:
                pass  # không mã hóa được (rất hiếm) → giữ chữ thường, còn hơn làm mất key của người dùng
        out[section] = sec
    return out


def decrypt_secrets_after_load(cfg):
    """
    Giải mã bí mật vào config trong bộ nhớ.
    - Ô chữ thường có giá trị (config đời cũ / người dùng tự sửa file) → dùng luôn, lần ghi sau sẽ mã hóa.
    - Không giải mã được (file chép từ máy / tài khoản khác) → để trống, người dùng nhập lại key.
    :return: True nếu file đang chứa bí mật dạng chữ thường (nên ghi lại ngay để mã hóa)
    """
    needs_resave = False
    for section, field in SECRET_FIELDS:
        sec = cfg.get(section)
        if not isinstance(sec, dict):
            continue
        protected = sec.pop(field + PROTECTED_SUFFIX, None)
        if str(sec.get(field) or "").strip():
            needs_resave = True
        elif protected:
            try:
                sec[field] = secret_store.unprotect(protected)
            except Exception:
                _log_problem("DecryptSecret")
                sec[field] = ""
    return needs_resave


def _log_problem(source):
    """Ghi lỗi đang xử lý. Import muộn vì logger cần DATA_DIR của chính module này."""
    from app.core.logger import log_exception_throttled
    log_exception_throttled(source=source)


def load_config():
    """Tải file config hoặc trả về cấu hình mặc định"""
    migrate_legacy_config()
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            if isinstance(data, dict):
                cfg = deep_merge(cfg, data)
                # Người dùng cũ nâng cấp lên: không hiện màn hình chào nữa
                cfg["onboarded"] = data.get("onboarded", True)
                # Nâng cấp lễ mặc định kiểu cũ (Tết ghi cứng 17/2/2026...) sang lễ Âm lịch tự tính
                cfg["holidays"], _ = migrate_legacy_holidays(cfg.get("holidays"), HOLIDAYS_DATA)
                # Config đời trước chưa có Lịch đi làm: suy ra từ số công cũ (> 22 công = có làm thứ 7)
                saved_sal = data.get("salary") if isinstance(data.get("salary"), dict) else {}
                if "work_weekdays" not in saved_sal:
                    try:
                        old_days = int(saved_sal.get("work_days", 22))
                    except (TypeError, ValueError):
                        old_days = 22
                    cfg["salary"]["work_weekdays"] = [0, 1, 2, 3, 4, 5] if old_days > 22 else [0, 1, 2, 3, 4]
                # API key: giải mã DPAPI; config đời cũ còn key chữ thường → ghi lại ngay để mã hóa
                if decrypt_secrets_after_load(cfg):
                    save_config(cfg)
            else:
                _backup_broken_config()
        except Exception:
            # File hỏng (JSON lỗi, sai encoding...) → giữ lại bản sao để người dùng khôi phục,
            # tránh lần save kế tiếp ghi đè mất hết cấu hình cũ.
            _log_problem("LoadConfig")
            _backup_broken_config()
    return cfg


def _backup_broken_config():
    """Đổi tên file config hỏng thành clock_config.json.broken-YYYYmmdd-HHMMSS.bak"""
    try:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        os.replace(CONFIG_FILE, f"{CONFIG_FILE}.broken-{stamp}.bak")
    except Exception:
        _log_problem("BackupBrokenConfig")


def save_config(config_dict):
    """Lưu cấu hình ra file JSON an toàn (API key được mã hóa DPAPI trước khi ghi)"""
    config_dict = encrypt_secrets_for_disk(config_dict)
    try:
        temp_file = CONFIG_FILE + ".tmp"
        with open(temp_file, "w", encoding="utf-8") as f:
            json.dump(config_dict, f, indent=4, ensure_ascii=False)
        # Atomically replace or rename
        if os.path.exists(CONFIG_FILE):
            os.replace(temp_file, CONFIG_FILE)
        else:
            os.rename(temp_file, CONFIG_FILE)
        return True
    except Exception:
        # Fallback direct write
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(config_dict, f, indent=4, ensure_ascii=False)
            return True
        except Exception:
            _log_problem("SaveConfig")      # ổ đĩa đầy, bị khóa ghi...: người dùng mất cài đặt mà không hay biết
            return False
