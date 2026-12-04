# 🕒 Top Floating Multi-Clock (Đồng Hồ Nổi Ghim Đỉnh Màn Hình Đa Năng)

Ứng dụng đồng hồ nổi luôn nằm trên cùng (Floating Always-On-Top) cho Windows, siêu nhẹ, viết bằng Python + Tkinter thuần.
Tích hợp: **Đồng hồ, Đếm ngược tan làm, Timer, Stopwatch, Pomodoro, Báo thức, Bộ đếm tiền lương realtime (kèm tăng ca & BHXH), Đếm ngược ngày lễ (hỗ trợ Âm lịch), Thời tiết, Âm thanh tập trung, Xem YouTube khi rê chuột, Mèo Pixel Cat** và nhiều tiện ích khác.

---

## 📥 Cài Đặt

Tải bản mới nhất tại trang [**Releases**](https://github.com/nothingistoo-late/floating-clock/releases):

| Gói | Mô tả |
| :--- | :--- |
| `FloatingClock_Setup_vX.Y.Z.exe` | **Bộ cài đặt (khuyên dùng)**: tạo shortcut, tuỳ chọn khởi động cùng Windows, gỡ cài đặt sạch sẽ. |
| `FloatingClock_Portable_vX.Y.Z.zip` | **Bản portable**: giải nén ra là chạy, không cần cài. Giữ nguyên thư mục `app\bin` cạnh file exe (chứa `mpv.exe` cho tính năng YouTube). |

App tự kiểm tra bản cập nhật mới trên GitHub khi khởi động (có thể tắt trong Bảng điều khiển), hoặc kiểm tra thủ công qua menu chuột phải → **🔄 Kiểm tra bản cập nhật...**

---

## ✨ Các Chế Độ & Tính Năng

### ⏱️ Các chế độ hiển thị (đổi nhanh bằng phím `F2`)

1. **🕒 Đồng Hồ Thời Gian Thực (Clock)**
   - Hiển thị `HH:MM:SS`, hỗ trợ 12h/24h, mili-giây.
   - Tự hiển thị Thứ & Ngày tháng (`Thứ 5, 03/12/2026`) và mốc báo thức sắp tới gần nhất.

2. **🎯 Đếm Ngược Tan Làm (Target Time)**
   - Tự nhận diện thứ trong tuần: **T2 – T6** mặc định `17:45`, **Thứ 7** mặc định `16:00` (chỉnh được trong Bảng điều khiển).
   - Chủ nhật & ngày nghỉ lễ hiện **🌴 NGHỈ** thay vì đếm ngược; ngày làm đến giờ thì reo chuông chúc mừng tan làm.

3. **⏳ Đếm Ngược (Countdown Timer)**
   - Cài nhanh 1m / 3m / 5m / 10m / 15m / 25m / 30m / 1h hoặc nhập tuỳ ý.
   - 10 giây cuối số giờ nháy đỏ / vàng cảnh báo; hết giờ: chuông + viền nhấp nháy + hộp thoại (Tắt chuông / Lặp lại).

4. **⏱️ Bấm Giờ (Stopwatch)**: chính xác 1/100 giây, ghi vòng Lap.

5. **🍅 Pomodoro**: 25m Focus / 5m Break / 15m Long Break, số vòng tuỳ chỉnh, có nút Bắt đầu / Tạm dừng / Bỏ qua.

> Timer & Pomodoro vẫn chạy ngầm khi bạn chuyển sang xem chế độ khác, và không bị lệch khi Windows tự đồng bộ lại giờ hệ thống.

### 💸 Tiền lương & Ngày lễ

6. **💸 Bộ Đếm Tiền Lương Realtime**
   - **Dòng Ngày**: tiền kiếm được hôm nay nhảy theo từng giây. **Dòng Tháng**: tổng tích luỹ từ đầu tháng (hoặc từ ngày lương kỳ trước) + % tháng.
   - Tuỳ chỉnh lương tháng, số giờ/ngày, giờ nghỉ trưa; tính theo tháng dương lịch hoặc theo kỳ lương.
   - **📆 Lịch đi làm**: chọn các thứ đi làm cố định (vd: T2–T6), lịch tháng tự tick sẵn ngày đi làm — **nghỉ ngày nào bấm vào ngày đó** để bỏ tick (bị trừ lương), đi làm thêm (vd: thứ 7) thì bấm để tick thêm. Ngày lễ tự đánh dấu và vẫn có lương.
     Lương ngày = lương tháng ÷ số ngày đi làm theo lịch của chính tháng / kỳ đó → đi làm đủ lịch thì cuối tháng luôn ra đúng 100% lương. Mở từ tab **💸 Tiền Lương**, bảng thống kê lương hoặc menu chuột phải.
   - **⏰ Tăng ca (OT)**: sau giờ tan làm bấm nút OT → nhập giờ bắt đầu → đếm tiền OT realtime theo hệ số ngày thường / Chủ nhật / ngày lễ.
   - **🧾 BHXH**: ước lượng khoản trích BHXH người lao động, chọn hiển thị Gross hoặc Net trên đồng hồ.
   - **📊 Thống kê chi tiết**: nhấp đúp vào dòng lương để xem bảng Gross / OT / BHXH / Net.
   - **🔒 Chế độ riêng tư**: bấm phím `S` để che số tiền (`💸 •••••• đ`).

7. **📅 Đếm Ngược Ngày Nhận Lương & Dịp Lễ**
   - Đếm ngược tới ngày nhận lương định kỳ (vd: mùng 5 hàng tháng).
   - Danh sách lễ Việt Nam mặc định: Tết Dương lịch, **Tết Nguyên Đán**, **Giỗ Tổ Hùng Vương**, 30/4 – 1/5, Quốc khánh 2/9, Giáng Sinh.
   - **🌙 Hỗ trợ Âm lịch**: lễ Âm lịch được tự đổi sang ngày Dương **đúng theo từng năm** (vd: Tết 2027 là 06/02/2027).
   - **Kỳ nghỉ nhiều ngày**: Tết nghỉ từ ngày cuối năm (29 hoặc 30 Tết) đến hết mùng 4, 30/4 – 1/5 nghỉ 2 ngày. Ngày nghỉ lễ được tính là ngày nghỉ hưởng lương và không báo tan làm.
   - Giáng Sinh chỉ để đếm ngược, **không** tính là ngày nghỉ (đúng theo Bộ luật Lao động).
   - **✏️ Thêm / Sửa dễ dàng** trong Bảng điều khiển → tab **📅 Ngày Lễ & Lương**: bấm chọn 1 dòng để nạp vào form, chỉnh rồi bấm **💾 Lưu thay đổi**. Mỗi dịp lễ gồm:

     | Trường | Ý nghĩa |
     | :--- | :--- |
     | Ngày / Tháng + 🌙 Âm lịch | Ngày mốc của dịp lễ (Dương lịch, hoặc Âm lịch nếu tick) |
     | Nghỉ trước mốc | Kỳ nghỉ bắt đầu sớm hơn ngày mốc bao nhiêu ngày (vd: Tết nghỉ từ ngày cuối năm → `1`) |
     | Tổng số ngày nghỉ | Số ngày nghỉ liên tiếp, tính cả ngày bắt đầu |
     | 💼 Nghỉ hưởng lương | Bỏ tick nếu chỉ muốn đếm ngược (không tính là ngày nghỉ khi tính lương / báo tan làm) |

     Dòng **📆 Lần tới** bên dưới form hiện ngay kỳ nghỉ thực tế theo ngày Dương để bạn khớp với lịch nghỉ chính thức mỗi năm.
     *Ví dụ: Tết 2027 nghỉ 9 ngày từ 27 Tết → Ngày `1` / Tháng `1` / Âm lịch, Nghỉ trước mốc `3`, Tổng số ngày nghỉ `9`.*

### 🧘 Tập trung & Sức khoẻ

8. **🎯 Focus MIT Task**: giữ 1 nhiệm vụ quan trọng nhất hôm nay hiển thị cạnh đồng hồ. Bấm `T` để cập nhật / đánh dấu hoàn thành.

9. **🎧 Âm Thanh Tập Trung (phím `F9`)**: phát lặp âm thanh nền thư giãn, chỉnh âm lượng:
   🌧️ Mưa rào • 🌊 Sóng biển • ☕ Không gian quán cà phê • 🌲 Rừng đêm yên tĩnh • 📻 White noise
   *(Âm thanh từ Mixkit & Freesound — xem `app/assets/sounds/CREDITS.txt`)*

10. **💧 Nhắc Uống Nước & Vươn Vai**: chuông nhẹ + popup nhắc nhở sau mỗi 45 phút (tuỳ chỉnh được).

11. **⏰ Báo Thức Đa Năng**: đặt không giới hạn mốc báo thức kèm ghi chú, lặp hằng ngày hoặc 1 lần, hỗ trợ Snooze 5 phút.
    Nếu máy sleep / treo đúng lúc báo thức, app vẫn reo bù khi máy thức dậy (trong vòng 10 phút).

### 🎨 Giải trí & Tiện ích

12. **📺 Xem YouTube Khi Rê Chuột (`Ctrl+V`)**
    - Copy link YouTube (video hoặc playlist) rồi bấm `Ctrl+V` lên đồng hồ.
    - Giữ chuột trên đồng hồ vài giây (viền nháy đỏ báo hiệu) → đồng hồ chuyển thành khung video; rời chuột là video tạm dừng.
    - Tuỳ chỉnh: kích thước, độ mờ, chất lượng, tốc độ, lặp 1 video / cả danh sách, chuyển bài trước/sau.
    - Phát trực tuyến bằng **mpv + yt-dlp**, chỉ đệm trong RAM, không ghi file video ra ổ. yt-dlp được tự cập nhật để theo kịp thay đổi của YouTube.

13. **🐱 Thú Cưng Pixel Cat (phím `P`)**: chú mèo pixel động theo trạng thái — gõ phím khi làm việc, cuộn tròn ngủ giờ nghỉ trưa & đêm khuya, nhảy mừng khi sắp tan làm. Nhấp vào mèo để nghe nó nói chuyện.

14. **🤖 Câu Động Viên GenZ bằng AI**
    - Hỗ trợ **Google Gemini**, **Groq**, **OpenAI**, **OpenRouter** hoặc API tương thích OpenAI tuỳ chỉnh.
    - Có sẵn kho câu offline khi không có API key / mất mạng. Nhấp vào dòng chữ để đổi câu mới.

15. **🌦️ Thời Tiết Realtime (phím `W`)**: nhiệt độ & tình trạng thời tiết cho các tỉnh thành lớn (Open-Meteo, miễn phí, không cần API key).

16. **📊 Giám Sát CPU & RAM**: đo bằng Win32 API thuần, siêu nhẹ.

17. **🎛️ Tuỳ biến giao diện**
    - **🔍 Mini Mode (`M`)**: thu gọn dạng capsule, chỉ hiện số giờ.
    - **🌈 Màu động theo thời gian (`D`)**: màu số giờ đổi theo thời gian còn lại đến giờ tan làm — 🔴 > 6 tiếng, 🟠 > 3 tiếng, 🟡 ≥ 2 tiếng, 🟢 ≥ 1 tiếng, ⚪ < 1 tiếng (Chủ nhật / ngày lễ dùng màu chữ cố định).
    - **🧲 Tự làm mờ khi rời chuột (`H`)**, **🖱️ Xuyên chuột (`F8`)**, khoá vị trí, màu số giờ, độ trong suốt, cỡ chữ, đưa nhanh về vị trí.
    - **🚀 Khởi động cùng Windows**: bật/tắt trong menu chuột phải.
    - **Giao diện Sáng / Tối**: mặc định Sáng mềm, có chế độ tối Than chì. Chuyển trong menu chuột phải ("Chuyển sang giao diện tối/sáng") hoặc Bảng điều khiển → Giao diện & AI; mọi cửa sổ đổi màu ngay.
    - **Phong cách**: font **Be Vietnam Pro** (gói kèm app, giấy phép OFL), bo góc mềm, không dùng emoji. Bảng điều khiển có thanh điều hướng bên trái; menu chuột phải gọn với các nhóm Chế độ · Tiện ích · Hiển thị · Hệ thống.

---

## ⌨️ Phím Tắt & Thao Tác Nhanh

> Phím tắt hoạt động khi đồng hồ đang được chọn (focus), riêng `F8` là phím nóng toàn hệ thống.

| Thao Tác | Chức Năng |
| :--- | :--- |
| **Kéo chuột trái** | Di chuyển đồng hồ tới bất kỳ đâu (hỗ trợ nhiều màn hình) |
| **Nhấp đúp** | Start / Pause (Timer, Stopwatch, Pomodoro) hoặc bật/tắt Mini Mode |
| **Chuột phải** | Mở menu đầy đủ chức năng |
| **Nhấp đúp dòng lương** | Mở bảng thống kê lương chi tiết |
| `F2` | Chuyển chế độ: Clock ⇄ Tan làm ⇄ Timer ⇄ Stopwatch ⇄ Pomodoro |
| `F8` | Bật / Tắt xuyên chuột (Click-through) — dùng được cả khi đang xuyên chuột |
| `F9` | Bật / Tắt âm thanh tập trung |
| `Space` | Start / Pause nhanh Timer hoặc Stopwatch |
| `Ctrl+V` | Dán link YouTube để xem khi rê chuột |
| `M` | Mini Mode |
| `D` | Màu động theo thời gian |
| `S` | Ẩn / Hiện số tiền lương |
| `T` | Task trọng tâm hôm nay |
| `W` | Dự báo thời tiết chi tiết |
| `H` | Tự làm mờ khi rời chuột |
| `P` | Bật / Tắt mèo Pixel Cat |

---

## 🛠️ Chạy Từ Mã Nguồn (Dành cho Dev)

Yêu cầu: **Windows 10/11**, **Python 3.10+** (có sẵn Tkinter). Không cần thư viện ngoài.

```bash
python main.py
```

Hoặc nhấp đúp `run_clock.bat` (tự tìm `pythonw` để chạy ẩn, không hiện cửa sổ cmd).

- Cấu hình lưu tại `clock_config.json` cạnh ứng dụng (đã gitignore). Xem mẫu: `clock_config.example.json`.
- Lỗi phát sinh được ghi vào `floating_clock_error.log`.
- Tính năng YouTube cần `mpv.exe` và `yt-dlp.exe` trong `app\bin\` (CI tự tải khi build).

### 📦 Build

```bash
pip install pyinstaller
pyinstaller FloatingClock.spec --clean --noconfirm      # → dist\FloatingClock.exe
```

Bộ cài đặt được build bằng **Inno Setup** từ `installer\installer.iss`.
Đẩy một tag `v*` lên GitHub, workflow `.github/workflows/build-release.yml` sẽ tự build exe, bộ cài, bản portable và tạo trang Release kèm changelog.

### 📁 Cấu trúc thư mục

```
app/
├── core/       # Logic thuần: lương, ngày lễ, âm lịch, Win32, autostart, logger
├── services/   # Dịch vụ nền: AI, âm thanh, thời tiết, cập nhật, YouTube, mascot
├── ui/         # Cửa sổ chính, menu chuột phải, các hộp thoại
├── assets/     # Icon, sprite mèo, âm thanh
├── config.py   # Đọc / ghi cấu hình
└── messages.py # Toàn bộ câu chữ hiển thị
```
