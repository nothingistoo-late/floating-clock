"""
Thông tin để báo lỗi: phiên bản app, Windows, tỉ lệ màn hình và các dòng log cuối.
KHÔNG lấy cài đặt của người dùng (lương, API key...) và che tên tài khoản Windows trong đường dẫn.
"""
import os
import platform
import re
import sys

from app.config import DATA_DIR
from app.constants import APP_VERSION
from app.core.logger import LOG_FILE
from app.core.packaging import is_msix_packaged

LOG_LINES = 50


def redact(text):
    """C:\\Users\\nguyenvana\\... → C:\\Users\\***\\..."""
    return re.sub(r"(?i)([\\/]users[\\/]+)[^\\/\r\n\"']+", r"\1***", text)


def _build_kind():
    if is_msix_packaged():
        return "Microsoft Store"
    return "exe" if getattr(sys, "frozen", False) else "mã nguồn"


def tail_log(lines=LOG_LINES, path=None):
    try:
        with open(path or LOG_FILE, "r", encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-lines:]).strip()
    except OSError:
        return ""


def build_report(ui_scale=1.0, log_path=None):
    log = tail_log(path=log_path)
    return redact("\n".join([
        f"Floating Clock {APP_VERSION} ({_build_kind()})",
        f"Windows {platform.version()} {platform.machine()}  ·  Python {platform.python_version()}",
        f"Tỉ lệ màn hình: {ui_scale:.0%}",
        "",
        f"--- {LOG_LINES} dòng log cuối ---",
        log or "(không có lỗi nào được ghi)",
    ]))


def open_data_dir():
    """Mở thư mục chứa cài đặt & log bằng File Explorer. Trả True nếu mở được."""
    try:
        os.startfile(DATA_DIR)
        return True
    except OSError:
        return False
