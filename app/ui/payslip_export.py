"""
Xuất phiếu lương: hỏi chỗ lưu (mặc định thư mục Tài liệu) → ghi file HTML → mở bằng trình duyệt
để người dùng bấm "In / Lưu PDF".

Lưu vào chỗ người dùng tự chọn (không lưu trong thư mục dữ liệu của app): bản cài từ Microsoft Store
bị Windows "ảo hóa" thư mục AppData, trình duyệt bên ngoài có thể không mở được file nằm trong đó.
"""
import ctypes
import os
import uuid
from datetime import date
from tkinter import filedialog, messagebox

from app.core.payslip import build_payslip, render_payslip_html, suggested_filename
from app.core.work_calendar import get_salary_period

TITLE = "Xuất phiếu lương"


class _GUID(ctypes.Structure):
    _fields_ = [("Data1", ctypes.c_ulong), ("Data2", ctypes.c_ushort), ("Data3", ctypes.c_ushort),
                ("Data4", ctypes.c_ubyte * 8)]


def documents_dir():
    """Thư mục Tài liệu thật của người dùng (kể cả khi đã chuyển sang OneDrive); lỗi → thư mục nhà."""
    try:
        raw = uuid.UUID("{FDD39AD0-238F-46AF-ADB4-6C85480369C7}").bytes_le   # FOLDERID_Documents
        guid = _GUID.from_buffer_copy(raw)
        out = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out)) == 0:
            path = out.value
            ctypes.windll.ole32.CoTaskMemFree(out)
            if path and os.path.isdir(path):
                return path
    except Exception:
        pass
    home = os.path.expanduser("~")
    docs = os.path.join(home, "Documents")
    return docs if os.path.isdir(docs) else home


def export_payslip(config, parent, period=None):
    """
    Xuất phiếu lương kỳ `period` = (bắt đầu, kết thúc, nhãn); None → kỳ hiện tại.
    :return: đường dẫn file đã lưu, hoặc None (chưa nhập lương / người dùng bấm Hủy / lỗi ghi file).
    """
    sal = config.get("salary", {}) or {}
    if float(sal.get("monthly", 0) or 0) <= 0:
        messagebox.showinfo(TITLE, "Nhập lương tháng ở Bảng điều khiển → Tiền lương trước rồi xuất phiếu nha (◕‿◕)",
                            parent=parent)
        return None
    start, end, label = period or get_salary_period(date.today(), config)
    path = filedialog.asksaveasfilename(
        parent=parent, title=TITLE, initialdir=documents_dir(), initialfile=suggested_filename(start, end),
        defaultextension=".html", filetypes=[("Phiếu lương (mở bằng trình duyệt)", "*.html")],
    )
    if not path:
        return None
    try:
        html = render_payslip_html(build_payslip(start, end, config, label))
        with open(path, "w", encoding="utf-8") as f:
            f.write(html)
    except OSError as e:
        messagebox.showerror(TITLE, f"Không lưu được file (；￣Д￣)\n{e}", parent=parent)
        return None
    try:
        os.startfile(path)
    except OSError:
        messagebox.showinfo(TITLE, f"Đã lưu phiếu lương tại:\n{path}\n\nMở file bằng trình duyệt rồi bấm "
                                   f"\"In / Lưu PDF\" nha.", parent=parent)
    return path
