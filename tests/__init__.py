"""
Bộ kiểm thử tự động cho phần lõi tính toán (lương, thuế, lịch đi làm, Âm lịch, ngày lễ), hẹn giờ, cài đặt...

Chạy (không cần cài thêm thư viện nào):
    python -m unittest discover -s tests -v
"""
import atexit
import os
import shutil
import tempfile

from app.core import logger

# Nhiều test cố ý gây lỗi → ghi nhật ký vào thư mục tạm, không lẫn vào log thật của người dùng
_log_dir = tempfile.mkdtemp(prefix="floating-clock-test-")
atexit.register(shutil.rmtree, _log_dir, ignore_errors=True)
logger.LOG_FILE = os.path.join(_log_dir, "floating_clock_error.log")
