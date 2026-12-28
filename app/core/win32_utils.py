"""
Win32 Window styling and Global Hotkey listener
"""
import ctypes
from ctypes import wintypes
import threading
from app.constants import (
    GWL_EXSTYLE,
    WS_EX_LAYERED,
    WS_EX_TRANSPARENT,
    WS_EX_TOOLWINDOW,
    WS_EX_APPWINDOW,
    SWP_CLICKTHROUGH_REFRESH,
    MOD_NOREPEAT,
)

from app.core.logger import log_exception_throttled
user32 = ctypes.windll.user32

# SetWindowPos HWND insert-after
HWND_TOPMOST = -1
# Phải truyền dạng HWND con trỏ: int -1 bị ctypes truyền thành 32-bit (0xFFFFFFFF) trên Windows 64-bit
# → SetWindowPos báo lỗi 1400 (invalid window handle) và không làm gì cả
_HWND_TOPMOST_PTR = wintypes.HWND(-1)
# GetSystemMetrics virtual desktop
SM_XVIRTUALSCREEN = 76
SM_YVIRTUALSCREEN = 77
SM_CXVIRTUALSCREEN = 78
SM_CYVIRTUALSCREEN = 79


def _get_exstyle(hwnd):
    """Đọc extended style dưới dạng unsigned 32-bit (tránh số âm từ GetWindowLongW)."""
    return user32.GetWindowLongW(hwnd, GWL_EXSTYLE) & 0xFFFFFFFF


def _set_exstyle(hwnd, style):
    user32.SetWindowLongW(hwnd, GWL_EXSTYLE, style & 0xFFFFFFFF)


def _refresh_frame(hwnd):
    """Ép Windows áp dụng lại hit-test / non-client sau khi đổi extended style."""
    user32.SetWindowPos(hwnd, 0, 0, 0, 0, 0, SWP_CLICKTHROUGH_REFRESH)


def resolve_tk_hwnds(tk_window_or_hwnd):
    """
    Trả về (child_hwnd, top_hwnd) cho cửa sổ Tk.
    Nhận tk widget (có winfo_id) hoặc HWND int sẵn.
    """
    if hasattr(tk_window_or_hwnd, "winfo_id"):
        child = int(tk_window_or_hwnd.winfo_id())
    else:
        child = int(tk_window_or_hwnd)
    top = user32.GetParent(child) or user32.GetAncestor(child, 2) or child
    return child, top


def get_virtual_screen_rect():
    """Hình chữ nhật desktop ảo (mọi monitor): (x, y, width, height)."""
    try:
        return (
            int(user32.GetSystemMetrics(SM_XVIRTUALSCREEN)),
            int(user32.GetSystemMetrics(SM_YVIRTUALSCREEN)),
            int(user32.GetSystemMetrics(SM_CXVIRTUALSCREEN)),
            int(user32.GetSystemMetrics(SM_CYVIRTUALSCREEN)),
        )
    except Exception:
        return (0, 0, 1920, 1080)


def force_topmost(tk_window):
    """Ép cửa sổ luôn trên cùng bằng Win32 (ổn định hơn attributes sau sleep/fullscreen)."""
    try:
        _, top = resolve_tk_hwnds(tk_window)
        if not top:
            return
        # SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
        user32.SetWindowPos(top, _HWND_TOPMOST_PTR, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0010)
    except Exception:
        pass


def is_window_visible_win32(tk_window):
    """True nếu HWND toplevel đang IsWindowVisible."""
    try:
        _, top = resolve_tk_hwnds(tk_window)
        return bool(top and user32.IsWindowVisible(top))
    except Exception:
        return True


def hide_from_taskbar(tk_window):
    """
    Ẩn cửa sổ khỏi taskbar và danh sách Alt+Tab.

    Với cửa sổ Tkinter đã đặt overrideredirect(True), Windows mặc định đã là WS_POPUP
    và không có nút trên taskbar. Hàm này chỉ đảm bảo gắn WS_EX_TOOLWINDOW và gỡ
    WS_EX_APPWINDOW một cách an toàn mà không gọi user32.ShowWindow (SW_HIDE/SW_SHOWNA),
    tránh làm hỏng DWM composite buffer của Tkinter (gây ra màn hình đen) hoặc vô tình
    ẩn nhầm cửa sổ chính khi bong bóng thoại/dialog con xuất hiện.
    """
    try:
        tk_window.update_idletasks()
        _, hwnd = resolve_tk_hwnds(tk_window)
        if not hwnd:
            return

        style = _get_exstyle(hwnd)
        new_style = (style | WS_EX_TOOLWINDOW) & ~WS_EX_APPWINDOW
        if new_style != style:
            _set_exstyle(hwnd, new_style)
    except Exception:
        pass


def set_click_through(hwnd, enable=True):
    """
    Bật/tắt xuyên chuột (WS_EX_TRANSPARENT).

    Chỉ gắn lên HWND wrapper toplevel — KHÔNG đụng HWND con Tk.
    Gắn + SetWindowPos(FRAMECHANGED) lên child làm đơ PhotoImage (mascot đứng hình).
    Hit-test Windows đi từ toplevel nên chỉ cần wrapper.
    """
    try:
        _, top_hwnd = resolve_tk_hwnds(hwnd)
        if not top_hwnd:
            return False

        style = _get_exstyle(top_hwnd)
        if enable:
            new_style = style | WS_EX_LAYERED | WS_EX_TRANSPARENT
        else:
            new_style = (style | WS_EX_LAYERED) & ~WS_EX_TRANSPARENT

        if new_style != style:
            _set_exstyle(top_hwnd, new_style)
            # FRAMECHANGED 1 lần trên wrapper thôi — đủ để hit-test cập nhật
            _refresh_frame(top_hwnd)

        got = _get_exstyle(top_hwnd)
        return bool(got & WS_EX_TRANSPARENT) == bool(enable)
    except Exception:
        log_exception_throttled(source="ClickThrough")
        return False


def is_click_through_active(hwnd):
    """True nếu wrapper toplevel đang có WS_EX_TRANSPARENT."""
    try:
        _, top = resolve_tk_hwnds(hwnd)
        return bool(_get_exstyle(top) & WS_EX_TRANSPARENT)
    except Exception:
        return False


class GlobalHotkeyManager:
    """
    Phím tắt toàn hệ thống (RegisterHotKey), dùng được cả khi đồng hồ đang xuyên chuột và không có focus bàn phím.
    Chạy ở luồng riêng có vòng lặp tin nhắn; `on_pressed` được gọi TỪ LUỒNG ĐÓ nên phải tự đẩy về luồng Tk.
    :param key: "F1".."F24"; rỗng = không đăng ký phím nào
    """
    HOTKEY_ID = 1088
    WM_HOTKEY, WM_QUIT, WM_USER = 0x0312, 0x0012, 0x0400
    VK_F1 = 0x70

    def __init__(self, key, on_pressed):
        self.key = key
        self.on_pressed = on_pressed
        self.registered = False
        self._thread = None
        self._thread_id = None

    def start(self):
        if not self.key or (self._thread is not None and self._thread.is_alive()):
            return
        ready = threading.Event()
        self._thread = threading.Thread(target=self._loop, args=(ready,), name="GlobalHotkey", daemon=True)
        self._thread.start()
        # Chờ luồng có hàng đợi tin nhắn (vài mili giây), không thì stop() ngay sau đó gửi WM_QUIT vào chỗ trống
        ready.wait(1.0)

    def _loop(self, ready):
        msg = wintypes.MSG()
        user32.PeekMessageW(ctypes.byref(msg), None, self.WM_USER, self.WM_USER, 0)   # tạo hàng đợi tin nhắn
        self._thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
        vk = self.VK_F1 + int(self.key[1:]) - 1
        self.registered = bool(user32.RegisterHotKey(None, self.HOTKEY_ID, MOD_NOREPEAT, vk))
        ready.set()
        # GetMessage chờ tới khi có tin nhắn; trả 0 khi nhận WM_QUIT
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            if msg.message == self.WM_HOTKEY and msg.wParam == self.HOTKEY_ID:
                self.on_pressed()
        user32.UnregisterHotKey(None, self.HOTKEY_ID)
        self.registered = False

    def stop(self, timeout=0.05):
        if self._thread is not None and self._thread.is_alive():
            user32.PostThreadMessageW(self._thread_id, self.WM_QUIT, 0, 0)
            self._thread.join(timeout)
        self._thread = None

    def rebind(self, key):
        """Đổi sang phím khác (phải chờ luồng cũ nhả phím rồi mới đăng ký lại)."""
        if key != self.key:
            self.stop(timeout=1.0)
            self.key = key
            self.start()


def activate_existing_floating_clock():
    """
    Tìm cửa sổ Floating Clock đang chạy (kể cả bị ẩn/mờ) rồi hiện + đưa lên trên.
    Dùng khi user mở lại trong lúc single-instance đang chặn process mới.
    """
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def _enum(hwnd, _lparam):
        try:
            if not user32.IsWindow(hwnd):
                return True
            length = user32.GetWindowTextLengthW(hwnd)
            title = ""
            if length > 0:
                buf = ctypes.create_unicode_buffer(length + 1)
                user32.GetWindowTextW(hwnd, buf, length + 1)
                title = buf.value or ""
            # Title do root.title() — vẫn có trên HWND wrapper dù overrideredirect
            if "Floating" in title and "Clock" in title:
                found.append(hwnd)
        except Exception:
            pass
        return True

    try:
        user32.EnumWindows(_enum, 0)
    except Exception:
        return False

    if not found:
        return False

    SW_SHOW = 5
    SW_RESTORE = 9
    for hwnd in found:
        try:
            user32.ShowWindow(hwnd, SW_RESTORE)
            user32.ShowWindow(hwnd, SW_SHOW)
            # HWND_TOPMOST, NOMOVE|NOSIZE|SHOWWINDOW
            user32.SetWindowPos(hwnd, _HWND_TOPMOST_PTR, 0, 0, 0, 0, 0x0001 | 0x0002 | 0x0040)
            user32.SetForegroundWindow(hwnd)
        except Exception:
            pass
    return True


class SingleInstanceMutex:
    """
    Quản lý Named Mutex của Windows để đảm bảo chỉ có duy nhất một tiến trình
    Floating Clock chạy tại một thời điểm (chống chạy trùng nhiều bản cùng lúc).
    """
    MUTEX_NAME = "Local\\TopFloatingClock_SingleInstance_Mutex"

    ERROR_ALREADY_EXISTS = 183

    def __init__(self):
        self._mutex = None
        # WinDLL riêng với use_last_error=True: ctypes tự lưu mã lỗi ngay sau lời gọi.
        # Gọi kernel32.GetLastError() trực tiếp không đáng tin (Python có thể gọi API khác xen giữa
        # → mất ERROR_ALREADY_EXISTS → chạy được 2 bản cùng lúc).
        self._kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        # Khai báo kiểu HANDLE: mặc định restype là int 32-bit, cắt cụt handle trên Windows 64-bit
        self._kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        self._kernel32.CreateMutexW.restype = wintypes.HANDLE
        self._kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._kernel32.CloseHandle.restype = wintypes.BOOL

    def is_already_running(self):
        self._mutex = self._kernel32.CreateMutexW(None, False, self.MUTEX_NAME)
        last_error = ctypes.get_last_error()
        if last_error == self.ERROR_ALREADY_EXISTS:
            if self._mutex:
                try:
                    self._kernel32.CloseHandle(self._mutex)
                except Exception:
                    pass
                self._mutex = None
            return True
        return False

    def release(self):
        if self._mutex:
            try:
                self._kernel32.CloseHandle(self._mutex)
            except Exception:
                pass
            self._mutex = None



def is_popup_menu_open():
    """
    Menu chuột phải (tk.Menu) của app có đang mở không.
    Trên Windows Tk dùng menu gốc của hệ điều hành (cửa sổ lớp "#32768"): lúc menu đang hiện,
    winfo_ismapped() vẫn trả 0 và không có sự kiện <Map>/<Unmap> → phải hỏi thẳng Windows.
    """
    pid = ctypes.windll.kernel32.GetCurrentProcessId()
    found = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def _enum(hwnd, _lparam):
        try:
            if not user32.IsWindowVisible(hwnd):
                return True
            buf = ctypes.create_unicode_buffer(16)
            user32.GetClassNameW(hwnd, buf, 16)
            if buf.value != "#32768":
                return True
            owner = wintypes.DWORD(0)
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(owner))
            if owner.value == pid:
                found.append(hwnd)
                return False  # thấy rồi, thôi duyệt
        except Exception:
            pass
        return True

    try:
        user32.EnumWindows(_enum, 0)
    except Exception:
        return False
    return bool(found)


class ShowClockRequest:
    """
    "Chuông gọi" giữa 2 tiến trình: mở app lần nữa (double-click run_clock.bat) khi app đang chạy
    → bản mới rung chuông (SetEvent) rồi thoát, bản đang chạy nghe chuông → bắt đồng hồ hiện lại
    (kể cả khi đang tàng hình vì cờ ẩn bị kẹt).
    Dùng Named Event auto-reset: mỗi lần rung chỉ được xử lý 1 lần.
    """
    EVENT_NAME = "Local\\TopFloatingClock_ShowRequest"
    EVENT_MODIFY_STATE = 0x0002
    WAIT_OBJECT_0 = 0

    def __init__(self):
        self._handle = None
        self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self._k32.CreateEventW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
        self._k32.CreateEventW.restype = wintypes.HANDLE
        self._k32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
        self._k32.OpenEventW.restype = wintypes.HANDLE
        self._k32.SetEvent.argtypes = [wintypes.HANDLE]
        self._k32.SetEvent.restype = wintypes.BOOL
        self._k32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self._k32.WaitForSingleObject.restype = wintypes.DWORD
        self._k32.CloseHandle.argtypes = [wintypes.HANDLE]
        self._k32.CloseHandle.restype = wintypes.BOOL

    def listen(self):
        """Bản đang chạy: tạo chuông để nghe. Trả về True nếu tạo được."""
        if self._handle is None:
            # auto-reset, ban đầu chưa rung
            self._handle = self._k32.CreateEventW(None, False, False, self.EVENT_NAME) or None
        return self._handle is not None

    def poll(self):
        """Có ai vừa rung chuông không (không chờ). Đọc xong chuông tự tắt."""
        if not self._handle:
            return False
        try:
            return self._k32.WaitForSingleObject(self._handle, 0) == self.WAIT_OBJECT_0
        except Exception:
            return False

    def ring(self):
        """Bản mở sau: rung chuông gọi bản đang chạy. Trả về True nếu gọi được."""
        h = self._k32.OpenEventW(self.EVENT_MODIFY_STATE, False, self.EVENT_NAME)
        if not h:
            return False
        try:
            return bool(self._k32.SetEvent(h))
        finally:
            self._k32.CloseHandle(h)

    def close(self):
        if self._handle:
            try:
                self._k32.CloseHandle(self._handle)
            except Exception:
                pass
            self._handle = None


# ====================================================================
# 📺 Tiện ích cho trình phát YouTube nhúng (popup video khi hover)
# ====================================================================
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
MONITOR_DEFAULTTONEAREST = 2


class _RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG),
                ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", _RECT),
                ("rcWork", _RECT), ("dwFlags", wintypes.DWORD)]


_MonitorFromPoint = user32.MonitorFromPoint
_MonitorFromPoint.argtypes = [wintypes.POINT, wintypes.DWORD]
_MonitorFromPoint.restype = wintypes.HANDLE
_GetMonitorInfoW = user32.GetMonitorInfoW
_GetMonitorInfoW.argtypes = [wintypes.HANDLE, ctypes.POINTER(_MONITORINFO)]
_GetMonitorInfoW.restype = wintypes.BOOL


def get_monitor_work_area(x, y):
    """
    Vùng làm việc (trừ taskbar) của màn hình chứa điểm (x, y): (left, top, right, bottom).
    Lỗi → dùng desktop ảo.
    """
    try:
        hmon = _MonitorFromPoint(wintypes.POINT(int(x), int(y)), MONITOR_DEFAULTTONEAREST)
        mi = _MONITORINFO()
        mi.cbSize = ctypes.sizeof(_MONITORINFO)
        if hmon and _GetMonitorInfoW(hmon, ctypes.byref(mi)):
            r = mi.rcWork
            return (int(r.left), int(r.top), int(r.right), int(r.bottom))
    except Exception:
        pass
    vx, vy, vw, vh = get_virtual_screen_rect()
    return (vx, vy, vx + vw, vy + vh)


def move_window_noactivate(tk_window, x, y, w=None, h=None, topmost=True):
    """
    Di chuyển / đổi cỡ cửa sổ Tk bằng SetWindowPos + SWP_NOACTIVATE:
    hiện popup khi hover mà KHÔNG cướp focus bàn phím của app người dùng đang gõ.
    """
    try:
        _, top = resolve_tk_hwnds(tk_window)
        if not top:
            return False
        flags = SWP_NOACTIVATE
        if w is None or h is None:
            flags |= SWP_NOSIZE
            w = h = 0
        insert_after = _HWND_TOPMOST_PTR if topmost else None
        if not topmost:
            flags |= SWP_NOZORDER
        return bool(user32.SetWindowPos(top, insert_after, int(x), int(y), int(w), int(h), flags))
    except Exception:
        return False


def raise_topmost_noactivate(tk_window):
    """Đưa cửa sổ lên trên cùng (topmost) mà không đổi vị trí / kích thước / focus."""
    try:
        _, top = resolve_tk_hwnds(tk_window)
        if top:
            user32.SetWindowPos(top, _HWND_TOPMOST_PTR, 0, 0, 0, 0, SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE)
    except Exception:
        pass


# --- Job Object: process con (mpv) tự bị tắt khi app thoát hoặc crash ---
class _IO_COUNTERS(ctypes.Structure):
    _fields_ = [(n, ctypes.c_ulonglong) for n in (
        "ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
        "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _JOBOBJECT_BASIC_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", wintypes.DWORD),
        ("MinimumWorkingSetSize", ctypes.c_size_t),
        ("MaximumWorkingSetSize", ctypes.c_size_t),
        ("ActiveProcessLimit", wintypes.DWORD),
        ("Affinity", ctypes.c_size_t),
        ("PriorityClass", wintypes.DWORD),
        ("SchedulingClass", wintypes.DWORD),
    ]


class _JOBOBJECT_EXTENDED_LIMIT_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _JOBOBJECT_BASIC_LIMIT_INFORMATION),
        ("IoInfo", _IO_COUNTERS),
        ("ProcessMemoryLimit", ctypes.c_size_t),
        ("JobMemoryLimit", ctypes.c_size_t),
        ("PeakProcessMemoryUsed", ctypes.c_size_t),
        ("PeakJobMemoryUsed", ctypes.c_size_t),
    ]


_JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE = 0x2000
_JobObjectExtendedLimitInformation = 9
_kill_job_handle = None


def _get_kill_job():
    """Tạo (1 lần) Job Object có cờ KILL_ON_JOB_CLOSE; handle giữ tới khi process app kết thúc."""
    global _kill_job_handle
    if _kill_job_handle:
        return _kill_job_handle
    k32 = ctypes.windll.kernel32
    k32.CreateJobObjectW.argtypes = [ctypes.c_void_p, wintypes.LPCWSTR]
    k32.CreateJobObjectW.restype = wintypes.HANDLE
    k32.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    k32.SetInformationJobObject.restype = wintypes.BOOL
    job = k32.CreateJobObjectW(None, None)
    if not job:
        return None
    info = _JOBOBJECT_EXTENDED_LIMIT_INFORMATION()
    info.BasicLimitInformation.LimitFlags = _JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    if not k32.SetInformationJobObject(job, _JobObjectExtendedLimitInformation,
                                       ctypes.byref(info), ctypes.sizeof(info)):
        k32.CloseHandle(job)
        return None
    _kill_job_handle = job
    return job


def assign_process_to_kill_job(process_handle):
    """Gắn process con vào Job kill-on-close. Trả True nếu thành công."""
    try:
        job = _get_kill_job()
        if not job:
            return False
        k32 = ctypes.windll.kernel32
        k32.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
        k32.AssignProcessToJobObject.restype = wintypes.BOOL
        return bool(k32.AssignProcessToJobObject(job, process_handle))
    except Exception:
        return False


def is_left_mouse_down():
    """True nếu chuột trái đang được giữ (vd: đang kéo thanh tua video) — tránh ẩn popup giữa chừng."""
    try:
        return bool(user32.GetAsyncKeyState(0x01) & 0x8000)
    except Exception:
        return False


def is_any_mouse_button_down():
    """True nếu đang giữ chuột trái / phải / giữa (người dùng đang thao tác)."""
    try:
        return any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in (0x01, 0x02, 0x04))
    except Exception:
        return False
