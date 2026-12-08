"""
Đọc hoạt động trên máy bằng Win32 (cho "Lương của tôi đi đâu?"):
- get_foreground_app(): (đường dẫn .exe, tiêu đề) của cửa sổ đang dùng
- get_idle_seconds(): đã bao lâu không đụng chuột / bàn phím
- describe_exe(): tên mô tả ghi trong file .exe ("Snipping Tool") — đặt tên cho app lạ

Chỉ ĐỌC — không chụp màn hình, không ghi phím. Dùng WinDLL riêng (use_last_error) để khai báo
argtypes 64-bit an toàn mà không ảnh hưởng chỗ khác đang dùng ctypes.windll.user32.
"""
import ctypes
import os
from ctypes import wintypes

from app.core.app_usage import SELF_EXE

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
_version = ctypes.WinDLL("version", use_last_error=True)
_OWN_PID = os.getpid()

_PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

_user32.GetForegroundWindow.restype = wintypes.HWND
_user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
_user32.GetWindowTextLengthW.restype = ctypes.c_int
_user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
_user32.GetWindowTextW.restype = ctypes.c_int
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD
_kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
_kernel32.OpenProcess.restype = wintypes.HANDLE
_kernel32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                 ctypes.POINTER(wintypes.DWORD)]
_kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL
_kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
_kernel32.GetTickCount.restype = wintypes.DWORD
_version.GetFileVersionInfoSizeW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(wintypes.DWORD)]
_version.GetFileVersionInfoSizeW.restype = wintypes.DWORD
_version.GetFileVersionInfoW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID]
_version.GetFileVersionInfoW.restype = wintypes.BOOL
_version.VerQueryValueW.argtypes = [wintypes.LPCVOID, wintypes.LPCWSTR, ctypes.POINTER(wintypes.LPVOID),
                                    ctypes.POINTER(wintypes.UINT)]
_version.VerQueryValueW.restype = wintypes.BOOL


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]


_user32.GetLastInputInfo.argtypes = [ctypes.POINTER(_LASTINPUTINFO)]
_user32.GetLastInputInfo.restype = wintypes.BOOL

# Bộ nhớ đệm pid → đường dẫn exe (đỡ mở process liên tục; pid tái sử dụng thì kiểm lại theo hwnd)
_exe_cache = {}
_EXE_CACHE_MAX = 256


def _process_path(pid):
    if pid in _exe_cache:
        return _exe_cache[pid]
    path = ""
    handle = _kernel32.OpenProcess(_PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if handle:
        try:
            size = wintypes.DWORD(1024)
            buf = ctypes.create_unicode_buffer(size.value)
            if _kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
                path = buf.value
        finally:
            _kernel32.CloseHandle(handle)
    if len(_exe_cache) >= _EXE_CACHE_MAX:
        _exe_cache.clear()
    _exe_cache[pid] = path
    return path


def get_foreground_app():
    """(đường dẫn .exe, tiêu đề cửa sổ) đang ở trên cùng; không có cửa sổ nào → ("", "")."""
    try:
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            return "", ""
        length = min(_user32.GetWindowTextLengthW(hwnd), 512)
        buf = ctypes.create_unicode_buffer(length + 1)
        _user32.GetWindowTextW(hwnd, buf, length + 1)
        pid = wintypes.DWORD(0)
        _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value == _OWN_PID:
            return SELF_EXE, ""   # đang bấm vào chính đồng hồ / hộp thoại của app
        return (_process_path(pid.value) if pid.value else ""), buf.value
    except Exception:
        return "", ""


# Bộ nhớ đệm đường dẫn exe → tên mô tả (đọc file 1 lần cho mỗi app)
_desc_cache = {}


def _ver_string(data, sub_block):
    ptr = wintypes.LPVOID()
    size = wintypes.UINT(0)
    if not _version.VerQueryValueW(data, sub_block, ctypes.byref(ptr), ctypes.byref(size)) or not ptr.value:
        return None, 0
    return ptr, size.value


def _read_description(path):
    handle = wintypes.DWORD(0)
    size = _version.GetFileVersionInfoSizeW(path, ctypes.byref(handle))
    if not size or size > 4 * 1024 * 1024:
        return ""
    data = ctypes.create_string_buffer(size)
    if not _version.GetFileVersionInfoW(path, 0, size, data):
        return ""
    langs = []
    ptr, n = _ver_string(data, r"\VarFileInfo\Translation")
    if ptr is not None:
        pairs = ctypes.cast(ptr, ctypes.POINTER(wintypes.WORD))
        langs = [f"{pairs[i]:04x}{pairs[i + 1]:04x}" for i in range(0, min(n // 2, 8) - 1, 2)]
    for lang in langs + ["040904b0", "040904e4", "000004b0"]:
        for key in ("FileDescription", "ProductName"):
            ptr, n = _ver_string(data, rf"\StringFileInfo\{lang}\{key}")
            if ptr is not None and n > 1:
                text = ctypes.wstring_at(ptr.value, n).split("\0")[0].strip()
                if text:
                    return text
    return ""


def describe_exe(path):
    """Tên mô tả trong file .exe (vd ...\\System32\\mstsc.exe → "Remote Desktop Connection"); lỗi → ""."""
    path = str(path or "")
    if not path or not os.path.isabs(path):
        return ""
    if path not in _desc_cache:
        try:
            _desc_cache[path] = _read_description(path)
        except Exception:
            _desc_cache[path] = ""
        if len(_desc_cache) > _EXE_CACHE_MAX:
            _desc_cache.clear()
    return _desc_cache.get(path, "")


def get_idle_seconds():
    """Số giây kể từ lần cuối đụng chuột / bàn phím (lỗi → 0, coi như đang dùng máy)."""
    try:
        info = _LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(_LASTINPUTINFO)
        if not _user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        return ((_kernel32.GetTickCount() - info.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return 0.0
