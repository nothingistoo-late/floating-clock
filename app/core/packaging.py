"""
Packaging — nhận biết app đang chạy trong gói MSIX (bản cài từ Microsoft Store) hay bản thường.

Bản MSIX khác bản thường ở mấy điểm:
- Thư mục cài đặt (WindowsApps) CHỈ ĐỌC → config / log phải nằm ở %LOCALAPPDATA% (xem app/config.py).
- Khởi động cùng Windows dùng StartupTask khai báo trong AppxManifest.xml, KHÔNG dùng Registry Run
  (ghi Registry trong gói bị ảo hóa riêng, Windows không đọc tới) → người dùng bật / tắt trong
  Cài đặt Windows > Ứng dụng > Khởi động.
- Cập nhật do Microsoft Store lo → tắt trình tự kiểm tra bản mới qua GitHub.

Không cần build riêng: cùng 1 file exe, chạy trong gói MSIX thì tự đổi hành vi.
"""
import ctypes
import os
from functools import lru_cache

ERROR_INSUFFICIENT_BUFFER = 122
APPMODEL_ERROR_NO_PACKAGE = 15700

# Trang "Ứng dụng khởi động" trong Cài đặt Windows
STARTUP_SETTINGS_URI = "ms-settings:startupapps"


@lru_cache(maxsize=1)
def is_msix_packaged():
    """
    True nếu tiến trình có "package identity" (đang chạy từ gói MSIX / Microsoft Store).
    Gọi GetCurrentPackageFullName với bộ đệm rỗng: có gói → báo thiếu bộ đệm (122),
    không có gói → APPMODEL_ERROR_NO_PACKAGE (15700). Windows cũ không có hàm → coi như bản thường.
    """
    try:
        length = ctypes.c_uint32(0)
        rc = ctypes.windll.kernel32.GetCurrentPackageFullName(ctypes.byref(length), None)
        return rc == ERROR_INSUFFICIENT_BUFFER
    except (AttributeError, OSError):
        return False


def open_startup_settings():
    """Mở Cài đặt Windows > Ứng dụng > Khởi động. Trả True nếu mở được."""
    try:
        os.startfile(STARTUP_SETTINGS_URI)
        return True
    except OSError:
        return False
