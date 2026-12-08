# Giấy phép thành phần bên thứ ba (Third-Party Notices)

Mã nguồn Floating Clock dùng giấy phép PolyForm Noncommercial 1.0.0 kèm điều khoản bổ sung (xem `LICENSE`). Bản cài đặt / bản portable còn kèm
các thành phần dưới đây — mỗi thành phần giữ nguyên giấy phép của tác giả gốc.

| Thành phần | Dùng để | Giấy phép | Nguồn |
| :--- | :--- | :--- | :--- |
| **mpv** (`app\bin\mpv.exe`) | Phát video YouTube khi rê chuột | GNU GPL v2 trở lên (bản build Windows có thể kèm thư viện GPLv3) | https://github.com/mpv-player/mpv · bản build: https://github.com/shinchiro/mpv-winbuild-cmake |
| **yt-dlp** (`yt-dlp.exe`, đóng gói trong app) | Lấy luồng phát YouTube | The Unlicense (public domain) | https://github.com/yt-dlp/yt-dlp |
| **Be Vietnam Pro** (`app\assets\fonts`) | Font giao diện | SIL Open Font License 1.1 — xem `app/assets/fonts/OFL-BeVietnamPro.txt` | https://github.com/bettergui/BeVietnamPro |
| **Âm thanh tập trung** (`app\assets\sounds`) | Âm thanh nền | Mixkit Sound Effects Free License & Freesound CC0 — xem `app/assets/sounds/CREDITS.txt` | https://mixkit.co/license/ |
| **Python** (đóng gói qua PyInstaller) | Chạy ứng dụng | PSF License | https://www.python.org/ |
| **Tcl/Tk** (Tkinter) | Giao diện | Tcl/Tk License (kiểu BSD) | https://www.tcl.tk/ |
| **PyInstaller bootloader** | Đóng gói file exe | GPL v2 kèm ngoại lệ cho phép phân phối chương trình dưới giấy phép bất kỳ | https://github.com/pyinstaller/pyinstaller |

## Về mpv (GPL)

- `mpv.exe` là **chương trình độc lập**: Floating Clock chỉ khởi chạy nó như một tiến trình riêng
  (không liên kết thư viện), nên GPL áp dụng cho bản thân `mpv.exe`, không áp dụng cho mã nguồn Floating Clock.
- Bản phát hành kèm theo `app\bin\mpv-LICENSE.GPL.txt` (toàn văn GPL) và `app\bin\mpv-BUILD-INFO.txt`
  (đúng tên bản build đã đóng gói + liên kết tới mã nguồn tương ứng).
- Theo GPL, bạn có quyền nhận mã nguồn tương ứng của bản `mpv.exe` đã được phân phối:
  xem các liên kết trong `mpv-BUILD-INFO.txt`, hoặc liên hệ tác giả qua trang Issues của dự án
  (https://github.com/nothingistoo-late/floating-clock/issues) — yêu cầu này có hiệu lực ít nhất 3 năm kể từ ngày phát hành.
- Bạn có thể thay `mpv.exe` bằng bất kỳ bản build mpv nào khác — app vẫn chạy bình thường.
