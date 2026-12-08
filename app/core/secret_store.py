"""
Secret Store — mã hóa bí mật (API key AI) bằng DPAPI của Windows trước khi ghi ra file config.

- Chỉ đúng tài khoản Windows đó, trên đúng máy đó mới giải mã được → chép / gửi file
  clock_config.json cho người khác, đồng bộ OneDrive, sao lưu... không làm lộ API key.
- Không chống được mã độc chạy dưới chính tài khoản đó (nó gọi DPAPI y như app) — DPAPI chỉ
  bảo vệ bí mật khi FILE bị mang đi chỗ khác.
- Dạng lưu: "dpapi:<base64>". Không dùng thư viện ngoài (ctypes + crypt32.dll).
"""
import base64
import ctypes
from ctypes import wintypes

PREFIX = "dpapi:"
# "Muối" riêng của app: app khác gọi DPAPI trên cùng tài khoản cũng không giải mã nhầm được
_ENTROPY = b"FloatingClock/secret-store/v1"
_CRYPTPROTECT_UI_FORBIDDEN = 0x01


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data):
    buf = ctypes.create_string_buffer(data, len(data))
    return _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf


def _api():
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    sig = [ctypes.POINTER(_DataBlob), wintypes.LPCWSTR, ctypes.POINTER(_DataBlob),
           ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(_DataBlob)]
    crypt32.CryptProtectData.argtypes = sig
    crypt32.CryptProtectData.restype = wintypes.BOOL
    unprotect_sig = list(sig)
    unprotect_sig[1] = ctypes.POINTER(wintypes.LPWSTR)
    crypt32.CryptUnprotectData.argtypes = unprotect_sig
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    return crypt32, kernel32


def _take_output(out, kernel32):
    try:
        return ctypes.string_at(out.pbData, out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(out.pbData, ctypes.c_void_p))


def protect(text):
    """Chuỗi bí mật → "dpapi:<base64>". Lỗi → OSError."""
    crypt32, kernel32 = _api()
    data_in, _keep1 = _blob(str(text).encode("utf-8"))
    entropy, _keep2 = _blob(_ENTROPY)
    out = _DataBlob()
    if not crypt32.CryptProtectData(ctypes.byref(data_in), "FloatingClock", ctypes.byref(entropy),
                                    None, None, _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out)):
        raise ctypes.WinError(ctypes.get_last_error())
    return PREFIX + base64.b64encode(_take_output(out, kernel32)).decode("ascii")


def unprotect(value):
    """
    "dpapi:<base64>" → chuỗi gốc. Lỗi → OSError / ValueError
    (vd: file config chép từ máy / tài khoản khác thì KHÔNG giải mã được — đúng ý đồ).
    """
    value = str(value or "")
    if not value.startswith(PREFIX):
        raise ValueError("Không phải dữ liệu DPAPI")
    raw = base64.b64decode(value[len(PREFIX):], validate=True)
    crypt32, kernel32 = _api()
    data_in, _keep1 = _blob(raw)
    entropy, _keep2 = _blob(_ENTROPY)
    out = _DataBlob()
    if not crypt32.CryptUnprotectData(ctypes.byref(data_in), None, ctypes.byref(entropy),
                                      None, None, _CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out)):
        raise ctypes.WinError(ctypes.get_last_error())
    return _take_output(out, kernel32).decode("utf-8")
