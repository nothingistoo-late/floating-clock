"""
Error logger dùng chung — ghi lỗi ra floating_clock_error.log trong thư mục dữ liệu (cạnh file config).
Tách riêng khỏi app/main.py để các module UI import được mà không bị vòng import.
"""
import datetime
import os
import time
import traceback

from app.config import DATA_DIR

# Cùng chỗ với config (%LOCALAPPDATA%\FloatingClock khi chạy bản exe) — thư mục cài đặt có thể chỉ đọc
LOG_FILE = os.path.join(DATA_DIR, "floating_clock_error.log")

# Log quá cỡ này thì đổi tên thành .1 (đè bản .1 cũ) rồi ghi file mới → tối đa ~2 MB trên đĩa
MAX_LOG_BYTES = 1024 * 1024

# Chống spam log: cùng một lỗi lặp lại liên tục (vd: trong vòng lặp 50ms) chỉ ghi 1 lần / khoảng thời gian
_last_logged = {}


def _rotate_if_needed():
    try:
        if os.path.getsize(LOG_FILE) >= MAX_LOG_BYTES:
            os.replace(LOG_FILE, LOG_FILE + ".1")
    except OSError:
        pass   # chưa có file, hoặc đang bị app khác mở


def log_error(err_msg, source="General"):
    """Ghi một bản tin lỗi kèm thời gian và nguồn phát sinh."""
    try:
        _rotate_if_needed()
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(f"[{now_str}] [{source}]\n{err_msg}\n{'-'*60}\n")
    except Exception:
        pass


def log_exception_throttled(source="General", min_interval_sec=60.0):
    """
    Ghi traceback của exception đang xử lý, nhưng cùng (source + nội dung lỗi)
    chỉ ghi tối đa 1 lần mỗi min_interval_sec giây.
    Gọi bên trong khối `except`.
    """
    try:
        err_msg = traceback.format_exc()
        key = (source, err_msg)
        now_ts = time.time()
        if now_ts - _last_logged.get(key, 0.0) < min_interval_sec:
            return
        _last_logged[key] = now_ts
        # Giữ dict nhỏ gọn
        if len(_last_logged) > 200:
            _last_logged.clear()
        log_error(err_msg, source=source)
    except Exception:
        pass
