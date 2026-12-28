"""
Màn hình & quyền riêng tư (Win32):
- set_hidden_from_capture(): cửa sổ VẪN HIỆN với mình nhưng TÀNG HÌNH khi chia sẻ màn hình
  (Teams / Zoom / Google Meet), chụp màn hình, quay màn hình — SetWindowDisplayAffinity +
  WDA_EXCLUDEFROMCAPTURE (Windows 10 bản 2004 trở lên).
- copy_region_to_clipboard(): chụp 1 vùng màn hình (vd: thẻ "Lương của tôi đi đâu?") vào clipboard
  để dán thẳng lên Facebook / Zalo.
"""
import ctypes
import sys
from ctypes import wintypes

from app.core.logger import log_exception_throttled
from app.core.win32_utils import resolve_tk_hwnds

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WDA_NONE = 0x00
WDA_EXCLUDEFROMCAPTURE = 0x11
MIN_BUILD_EXCLUDE = 19041   # Windows 10 bản 2004

_user32.SetWindowDisplayAffinity.argtypes = [wintypes.HWND, wintypes.DWORD]
_user32.SetWindowDisplayAffinity.restype = wintypes.BOOL


def supports_hide_from_capture():
    try:
        return sys.getwindowsversion().build >= MIN_BUILD_EXCLUDE
    except Exception:
        return False


def set_hidden_from_capture(tk_window, enable=True):
    """
    Bật / tắt tàng hình khi chia sẻ / chụp màn hình cho cửa sổ Tk (gắn lên HWND toplevel).
    :return: True nếu Windows nhận lệnh (Windows cũ / lỗi → False)
    """
    if not supports_hide_from_capture():
        return False
    try:
        tk_window.update_idletasks()
        _, top = resolve_tk_hwnds(tk_window)
        if not top:
            return False
        return bool(_user32.SetWindowDisplayAffinity(top, WDA_EXCLUDEFROMCAPTURE if enable else WDA_NONE))
    except Exception:
        log_exception_throttled(source="CapturePrivacy")
        return False


# ---------------- Chụp 1 vùng màn hình vào clipboard ----------------
class _BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
    ]


_SRCCOPY = 0x00CC0020
_CF_DIB = 8
_GMEM_MOVEABLE = 0x0002

_user32.GetDC.argtypes = [wintypes.HWND]
_user32.GetDC.restype = wintypes.HDC
_user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
_user32.OpenClipboard.argtypes = [wintypes.HWND]
_user32.EmptyClipboard.restype = wintypes.BOOL
_user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
_user32.SetClipboardData.restype = wintypes.HANDLE
_gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
_gdi32.CreateCompatibleDC.restype = wintypes.HDC
_gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
_gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
_gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
_gdi32.SelectObject.restype = wintypes.HGDIOBJ
_gdi32.BitBlt.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
                          wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD]
_gdi32.GetDIBits.argtypes = [wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT,
                             ctypes.c_void_p, ctypes.c_void_p, wintypes.UINT]
_gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
_gdi32.DeleteDC.argtypes = [wintypes.HDC]
_kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
_kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
_kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
_kernel32.GlobalLock.restype = ctypes.c_void_p
_kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
_kernel32.GlobalFree.argtypes = [wintypes.HGLOBAL]


def grab_region_dib(x, y, w, h):
    """Chụp vùng màn hình (x, y, w, h) → bytes ảnh DIB 24-bit (header + điểm ảnh). Lỗi → None."""
    if w <= 0 or h <= 0:
        return None
    screen_dc = _user32.GetDC(None)
    if not screen_dc:
        return None
    mem_dc = _gdi32.CreateCompatibleDC(screen_dc)
    bmp = _gdi32.CreateCompatibleBitmap(screen_dc, w, h)
    try:
        if not mem_dc or not bmp:
            return None
        old = _gdi32.SelectObject(mem_dc, bmp)
        ok = _gdi32.BitBlt(mem_dc, 0, 0, w, h, screen_dc, x, y, _SRCCOPY)
        _gdi32.SelectObject(mem_dc, old)
        if not ok:
            return None
        header = _BITMAPINFOHEADER()
        header.biSize = ctypes.sizeof(_BITMAPINFOHEADER)
        header.biWidth, header.biHeight = w, h          # biHeight dương = ảnh lưu từ dưới lên (chuẩn CF_DIB)
        header.biPlanes, header.biBitCount = 1, 24
        stride = (w * 3 + 3) & ~3
        header.biSizeImage = stride * h
        pixels = ctypes.create_string_buffer(header.biSizeImage)
        if _gdi32.GetDIBits(mem_dc, bmp, 0, h, pixels, ctypes.byref(header), 0) != h:
            return None
        return bytes(header) + pixels.raw
    finally:
        if bmp:
            _gdi32.DeleteObject(bmp)
        if mem_dc:
            _gdi32.DeleteDC(mem_dc)
        _user32.ReleaseDC(None, screen_dc)


def copy_dib_to_clipboard(dib):
    if not dib or not _user32.OpenClipboard(None):
        return False
    try:
        _user32.EmptyClipboard()
        handle = _kernel32.GlobalAlloc(_GMEM_MOVEABLE, len(dib))
        if not handle:
            return False
        ptr = _kernel32.GlobalLock(handle)
        if not ptr:
            _kernel32.GlobalFree(handle)
            return False
        ctypes.memmove(ptr, dib, len(dib))
        _kernel32.GlobalUnlock(handle)
        if not _user32.SetClipboardData(_CF_DIB, handle):
            _kernel32.GlobalFree(handle)
            return False
        return True   # clipboard đã giữ handle — không tự giải phóng
    finally:
        _user32.CloseClipboard()


def copy_widget_to_clipboard(widget):
    """Chụp đúng vùng của 1 widget Tk đang hiện trên màn hình → clipboard (dán bằng Ctrl+V)."""
    try:
        widget.update_idletasks()
        dib = grab_region_dib(widget.winfo_rootx(), widget.winfo_rooty(), widget.winfo_width(), widget.winfo_height())
        return copy_dib_to_clipboard(dib)
    except Exception:
        log_exception_throttled(source="CopyCard")
        return False
