"""
Biểu tượng ở khay hệ thống (cạnh đồng hồ Windows), viết bằng Win32 thuần.

Đồng hồ không có nút taskbar, lại có thể bị mờ, xuyên chuột hoặc khuất mất → luôn cần 1 chỗ cố định để bấm.
- Bấm trái: hiện đồng hồ. Bấm phải: menu gọn (do app đưa vào).
- notify(): gửi thông báo Windows (vào được Trung tâm thông báo để xem lại).
- Explorer khởi động lại thì tự gắn lại biểu tượng.

Chạy ở luồng riêng có vòng lặp tin nhắn; mọi hành động được đẩy về luồng Tk qua `dispatcher`.
"""
import ctypes
import threading
from ctypes import wintypes

from app.core.logger import log_exception_throttled

LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)

WM_NULL, WM_DESTROY, WM_CLOSE = 0x0000, 0x0002, 0x0010
WM_LBUTTONUP, WM_RBUTTONUP = 0x0202, 0x0205
WM_TRAY = 0x8001
NIN_BALLOONUSERCLICK = 0x0405
NIM_ADD, NIM_MODIFY, NIM_DELETE = 0, 1, 2
NIF_MESSAGE, NIF_ICON, NIF_TIP, NIF_INFO = 0x01, 0x02, 0x04, 0x10
NIIF_USER, NIIF_NOSOUND = 0x04, 0x10          # app tự reo chuông rồi, không kêu thêm tiếng thông báo
MF_STRING, MF_CHECKED, MF_SEPARATOR = 0x0000, 0x0008, 0x0800
TPM_RIGHTBUTTON, TPM_NONOTIFY, TPM_RETURNCMD = 0x0002, 0x0080, 0x0100
IMAGE_ICON, LR_LOADFROMFILE = 1, 0x0010
SM_CXSMICON = 49
CLASS_NAME = "FloatingClockTray"
ICON_ID = 1


class _WNDCLASSW(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int), ("hInstance", wintypes.HINSTANCE), ("hIcon", wintypes.HANDLE),
                ("hCursor", wintypes.HANDLE), ("hbrBackground", wintypes.HANDLE),
                ("lpszMenuName", wintypes.LPCWSTR), ("lpszClassName", wintypes.LPCWSTR)]


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("hWnd", wintypes.HWND), ("uID", wintypes.UINT),
                ("uFlags", wintypes.UINT), ("uCallbackMessage", wintypes.UINT), ("hIcon", wintypes.HANDLE),
                ("szTip", wintypes.WCHAR * 128), ("dwState", wintypes.DWORD), ("dwStateMask", wintypes.DWORD),
                ("szInfo", wintypes.WCHAR * 256), ("uVersion", wintypes.UINT), ("szInfoTitle", wintypes.WCHAR * 64),
                ("dwInfoFlags", wintypes.DWORD), ("guidItem", ctypes.c_byte * 16), ("hBalloonIcon", wintypes.HANDLE)]


def _load_api():
    """DLL riêng (không dùng ctypes.windll chung) để khai báo kiểu tham số không ảnh hưởng module khác."""
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    H, U, W, L, N, S = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM, ctypes.c_int, wintypes.LPCWSTR)
    ptr, handle = ctypes.c_void_p, wintypes.HANDLE
    for fn, restype, argtypes in (
        (kernel32.GetModuleHandleW, wintypes.HINSTANCE, [S]),
        (user32.RegisterClassW, wintypes.ATOM, [ctypes.POINTER(_WNDCLASSW)]),
        (user32.UnregisterClassW, wintypes.BOOL, [S, wintypes.HINSTANCE]),
        (user32.CreateWindowExW, H, [wintypes.DWORD, S, S, wintypes.DWORD, N, N, N, N, H, handle, wintypes.HINSTANCE, ptr]),
        (user32.DestroyWindow, wintypes.BOOL, [H]),
        (user32.DefWindowProcW, LRESULT, [H, U, W, L]),
        (user32.PostMessageW, wintypes.BOOL, [H, U, W, L]),
        (user32.PostQuitMessage, None, [N]),
        (user32.GetMessageW, N, [ptr, H, U, U]),
        (user32.DispatchMessageW, LRESULT, [ptr]),
        (user32.RegisterWindowMessageW, U, [S]),
        (user32.LoadImageW, handle, [wintypes.HINSTANCE, S, U, N, N, U]),
        (user32.DestroyIcon, wintypes.BOOL, [handle]),
        (user32.GetSystemMetrics, N, [N]),
        (user32.SetForegroundWindow, wintypes.BOOL, [H]),
        (user32.GetCursorPos, wintypes.BOOL, [ctypes.POINTER(wintypes.POINT)]),
        (user32.CreatePopupMenu, handle, []),
        (user32.AppendMenuW, wintypes.BOOL, [handle, U, ctypes.c_size_t, S]),
        (user32.TrackPopupMenu, N, [handle, U, N, N, N, H, ptr]),
        (user32.DestroyMenu, wintypes.BOOL, [handle]),
        (shell32.Shell_NotifyIconW, wintypes.BOOL, [wintypes.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)]),
    ):
        fn.restype, fn.argtypes = restype, argtypes
    return user32, shell32, kernel32


class TrayIcon:
    """
    :param build_menu: hàm trả danh sách (nhãn, đang tick, hàm xử lý); None = đường kẻ.
                       Gọi ở luồng của khay nên chỉ được đọc config, không đụng widget Tk.
    :param on_activate: bấm trái vào biểu tượng, hoặc bấm vào thông báo.
    :param dispatcher: hàm nhận 1 hàm và chạy nó ở luồng Tk.
    """

    def __init__(self, icon_path, tooltip, build_menu, on_activate, dispatcher):
        self.icon_path = icon_path
        self.tooltip = tooltip
        self.build_menu = build_menu
        self.on_activate = on_activate
        self.dispatcher = dispatcher
        self._thread = None
        self._hwnd = None
        self._icon = None
        self._ready = threading.Event()
        self.visible = False

    # ---------------- Gọi từ luồng Tk ----------------
    def start(self):
        if self._thread is not None and self._thread.is_alive():
            return
        self._ready.clear()
        self._thread = threading.Thread(target=self._run, name="TrayIcon", daemon=True)
        self._thread.start()

    def wait_ready(self, timeout=2.0):
        """Chờ gắn xong biểu tượng. Trả True nếu đang hiện."""
        self._ready.wait(timeout)
        return self.visible

    def stop(self):
        hwnd, self._hwnd = self._hwnd, None
        if hwnd:
            # Gỡ biểu tượng NGAY (app thoát bằng os._exit, không gỡ thì để lại biểu tượng "ma" ở khay)
            self._notify_icon(NIM_DELETE, hwnd)
            self._user32.PostMessageW(hwnd, WM_CLOSE, 0, 0)
        self.visible = False
        if self._thread is not None:
            self._thread.join(timeout=0.3)
            self._thread = None

    def notify(self, title, text):
        """Gửi thông báo Windows. Trả True nếu Windows nhận."""
        if not self.visible or not self._hwnd:
            return False
        return self._notify_icon(NIM_MODIFY, self._hwnd, NIF_INFO, szInfoTitle=title[:63], szInfo=text[:255],
                                 dwInfoFlags=NIIF_USER | NIIF_NOSOUND)

    # ---------------- Luồng khay ----------------
    def _notify_icon(self, action, hwnd, flags=0, **fields):
        data = _NOTIFYICONDATAW(cbSize=ctypes.sizeof(_NOTIFYICONDATAW), hWnd=hwnd, uID=ICON_ID, uFlags=flags, **fields)
        return bool(self._shell32.Shell_NotifyIconW(action, ctypes.byref(data)))

    def _add(self, hwnd):
        self.visible = self._notify_icon(NIM_ADD, hwnd, NIF_MESSAGE | NIF_ICON | NIF_TIP,
                                         uCallbackMessage=WM_TRAY, hIcon=self._icon, szTip=self.tooltip[:127])

    def _run(self):
        try:
            self._user32, self._shell32, kernel32 = _load_api()
            u = self._user32
            size = u.GetSystemMetrics(SM_CXSMICON)
            self._icon = u.LoadImageW(None, self.icon_path, IMAGE_ICON, size, size, LR_LOADFROMFILE)
            self._taskbar_created = u.RegisterWindowMessageW("TaskbarCreated")
            instance = kernel32.GetModuleHandleW(None)
            proc = WNDPROC(self._wndproc)      # giữ tham chiếu tới hết vòng lặp, không thì Python dọn mất
            u.RegisterClassW(ctypes.byref(_WNDCLASSW(lpfnWndProc=proc, hInstance=instance, lpszClassName=CLASS_NAME)))
            # Cửa sổ thường nhưng không hiện: loại message-only không nhận được tin "TaskbarCreated"
            hwnd = u.CreateWindowExW(0, CLASS_NAME, "", 0, 0, 0, 0, 0, None, None, instance, None)
            if not hwnd:
                raise ctypes.WinError(ctypes.get_last_error())
            self._hwnd = hwnd
            self._add(hwnd)
            self._ready.set()
            msg = wintypes.MSG()
            while u.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                u.DispatchMessageW(ctypes.byref(msg))
            u.UnregisterClassW(CLASS_NAME, instance)
            if self._icon:
                u.DestroyIcon(self._icon)
        except Exception:
            log_exception_throttled(source="TrayIcon")
        finally:
            self.visible = False
            self._ready.set()

    def _wndproc(self, hwnd, msg, wparam, lparam):
        try:
            if msg == WM_TRAY:
                if lparam in (WM_LBUTTONUP, NIN_BALLOONUSERCLICK):
                    self.dispatcher(self.on_activate)
                elif lparam == WM_RBUTTONUP:
                    self._show_menu(hwnd)
                return 0
            if msg == self._taskbar_created:
                self._add(hwnd)
                return 0
            if msg == WM_CLOSE:
                self._user32.DestroyWindow(hwnd)
                return 0
            if msg == WM_DESTROY:
                self._user32.PostQuitMessage(0)
                return 0
        except Exception:
            log_exception_throttled(source="TrayIcon")
        return self._user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def _show_menu(self, hwnd):
        u = self._user32
        items = self.build_menu()
        menu = u.CreatePopupMenu()
        try:
            for i, item in enumerate(items, start=1):
                if item is None:
                    u.AppendMenuW(menu, MF_SEPARATOR, 0, None)
                else:
                    u.AppendMenuW(menu, MF_CHECKED if item[1] else MF_STRING, i, item[0])
            pos = wintypes.POINT()
            u.GetCursorPos(ctypes.byref(pos))
            # Phải lấy foreground trước, không thì bấm ra ngoài menu không tự đóng (yêu cầu của Windows)
            u.SetForegroundWindow(hwnd)
            chosen = u.TrackPopupMenu(menu, TPM_RIGHTBUTTON | TPM_NONOTIFY | TPM_RETURNCMD, pos.x, pos.y, 0, hwnd, None)
            u.PostMessageW(hwnd, WM_NULL, 0, 0)
        finally:
            u.DestroyMenu(menu)
        if chosen:
            self.dispatcher(items[chosen - 1][2])
