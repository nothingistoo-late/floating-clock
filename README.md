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

App tự kiểm tra bản cập nhật mới trên GitHub khi khởi động (có thể tắt trong Bảng điều khiển), hoặc kiểm tra thủ công qua menu chuột phải → **Trợ giúp → Kiểm tra bản cập nhật...**

Lần đầu mở app sẽ hỏi bạn dùng nhóm tính năng nào (tiền lương, hẹn giờ & tập trung, thời tiết, YouTube). Nhóm không chọn được ẩn khỏi menu, Bảng điều khiển và đồng hồ; bật lại lúc nào cũng được trong **Bảng điều khiển → Hệ thống & dữ liệu**, dữ liệu vẫn giữ nguyên.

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
    - **🚀 Khởi động cùng Windows**: bật/tắt trong menu chuột phải → Hệ thống.
    - **🔔 Biểu tượng ở khay hệ thống** (cạnh đồng hồ Windows): bấm để gọi đồng hồ ra trước mặt; bấm chuột phải để hiện đồng hồ, tắt xuyên chuột, mở Bảng điều khiển hoặc thoát. Cứu cánh khi đồng hồ lạc mất hay đang xuyên chuột.
    - **💬 Thông báo Windows** (mặc định tắt): gửi kèm nhắc nhở thành thông báo Windows để xem lại trong Trung tâm thông báo. Khi bật Không làm phiền hoặc chơi game toàn màn hình, Windows không hiện thông báo ra mà chỉ cất vào đó.
    - **🖥️ Màn hình độ phân giải cao**: chữ và cửa sổ tự phóng theo tỉ lệ hiển thị của Windows (125%, 150%...) nên vẫn sắc nét.
    - **📦 Chuyển sang máy khác**: xuất / nhập cài đặt bằng 1 file trong Bảng điều khiển → Hệ thống & dữ liệu. File có mức lương của bạn, không có API key và key Pro.
    - **🩺 Báo lỗi**: nút sao chép thông tin lỗi (không có lương hay API key) và mở thư mục dữ liệu, cùng trang đó.
    - **Giao diện Sáng / Tối**: mặc định Sáng mềm, có chế độ tối Than chì. Chuyển trong menu chuột phải → Hiển thị → Giao diện tối, hoặc Bảng điều khiển → Giao diện & AI; mọi cửa sổ đổi màu ngay.
    - **Phong cách**: font **Be Vietnam Pro** (gói kèm app, giấy phép OFL), bo góc mềm, không dùng emoji. Bảng điều khiển có thanh điều hướng bên trái; menu chuột phải gọn với các nhóm Chế độ · Tiền lương · Tiện ích · Hiển thị · Floating Clock Pro · Hệ thống · Trợ giúp.

### 💎 Floating Clock Pro (mua 1 lần, dùng mãi)

App vẫn miễn phí như cũ — Pro chỉ mở thêm các món "có thì sướng". Các tính năng này nằm trong **menu chuột phải → Floating Clock Pro** (dòng chữ đậm màu xanh), cách mua & chỗ dán key cũng ở đó.

18. **💸 Lương của tôi đi đâu?**
    - Bật lên rồi làm việc bình thường: app đếm thời gian dùng từng app / trang web **trong giờ làm** (trừ nghỉ trưa, có tính lúc tăng ca) và quy ra tiền lương — *"Hôm nay công ty trả 108.000đ để fen lướt Facebook"*. Menu chuột phải hiện luôn *"hôm nay lướt mất ..."*.
    - Miễn phí: xem tổng hôm nay (tên app bị che). Pro: hiện tên từng app, xem 7 ngày / tháng này, **chép ảnh thẻ kết quả** để dán lên Facebook / Zalo.
    - Riêng tư: mặc định **tắt**; chỉ lưu tên app đã phân loại + số giây vào `usage_stats.json` trên máy — không lưu tiêu đề cửa sổ, không gửi đi đâu.
19. **🐷 Heo đất mục tiêu**
    - Đặt mục tiêu (iPhone 25 triệu, đi Đà Lạt...) và tỷ lệ bỏ heo (vd 20% lương): heo **đầy dần theo lương chạy từng giây**, có thanh tiến độ ngay trên đồng hồ (double-click để mở) và ước tính *"còn ~42 ngày làm nữa"*. Đủ tiền thì mèo chúc mừng.
    - Tiền trong heo = số có sẵn + tỷ lệ × lương **thực nhận** từ lúc đặt mục tiêu (theo Lịch đi làm: ngày công, tăng ca, thưởng, bị trừ — đã trừ BHXH / thuế nếu đang bật). Các mục tiêu cộng lại trích tối đa 100% lương. Cần bật tính lương.
    - Bấm **Sửa** để đổi tên, số tiền cần, % lương, số đang có trong heo, hoặc **bỏ heo thêm** (thưởng Tết, tiền ngoài) — số đã tích được giữ nguyên.
    - Miễn phí: 1 mục tiêu. Pro: tới 5 mục tiêu (đồng hồ xoay vòng 8 giây / cái), chép ảnh để khoe.
20. **🏅 Hồ sơ công sở**
    - Tổng kết đi làm: số ngày công, tăng ca (giờ & tiền), lương kiếm được, giờ đến trung bình / sớm nhất, về muộn nhất, **chuỗi ngày tan làm đúng giờ**, thời gian lướt web.
    - **12 huy hiệu** để săn: Chim sớm, Tan làm đúng giờ, Chiến thần OT, Cú đêm văn phòng, Chuyên cần, Heo đầy bụng... Mở được huy hiệu mới thì mèo báo.
    - Giờ đến / về: app tự ghi lúc dùng máy đầu & cuối mỗi ngày (chỉ giờ phút, vào `work_journal.json` trên máy); tắt được trong hộp thoại.
    - Miễn phí: xem Tháng này. Pro: Năm nay / Tất cả, tường huy hiệu, chép ảnh để khoe.
21. **🙈 Tàng hình khi chia sẻ màn hình** (Pro): đồng hồ vẫn hiện với bạn nhưng biến mất khi share màn hình Teams / Zoom / Meet, chụp hay quay màn hình (Windows 10 bản 2004 trở lên).

---

## ⌨️ Phím Tắt & Thao Tác Nhanh

> Phím tắt hoạt động khi đồng hồ đang được chọn (focus), riêng `F8` là phím nóng toàn hệ thống.
> Dưới đây là phím mặc định. Đổi phím ở **Bảng điều khiển → Phím tắt**, app tự báo nếu bị trùng. Phím của nhóm tính năng đang tắt thì không có tác dụng.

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

- Cấu hình lưu tại `clock_config.json`: khi chạy từ mã nguồn thì nằm ngay thư mục dự án (đã gitignore);
  bản exe (cài đặt / portable / Microsoft Store) lưu ở `%LOCALAPPDATA%\FloatingClock\` — config cũ cạnh exe được tự chép sang.
  Xem mẫu: `clock_config.example.json`.
- Lỗi phát sinh được ghi vào `floating_clock_error.log` (cùng thư mục với config), đầy 1 MB thì chuyển sang `floating_clock_error.log.1` rồi ghi file mới.
- Thử giao diện ở tỉ lệ màn hình khác mà không cần đổi cài đặt Windows: đặt biến môi trường `FLOATING_CLOCK_UI_SCALE` (vd `1.5`) trước khi chạy.
- API key AI được mã hoá bằng DPAPI của Windows trước khi ghi vào config: chép file sang máy / tài khoản khác thì key không dùng được (cần nhập lại).
- CI tải yt-dlp / mpv / PyInstaller theo **phiên bản ghim + SHA256**. Cập nhật lên bản mới: `python .github/scripts/update_pins.py`.
- Đóng gói cho Microsoft Store (MSIX): xem [`packaging/msix/README.md`](packaging/msix/README.md).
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
├── core/       # Logic thuần: lương, ngày lễ, âm lịch, giờ làm, phím tắt, nhóm tính năng, xuất / nhập cài đặt, Win32, logger, bản quyền Pro, heo đất, hồ sơ công sở
├── services/   # Dịch vụ nền: đếm ngược, bấm giờ, Pomodoro, báo thức, khay hệ thống, AI, âm thanh, thời tiết, cập nhật, YouTube, mascot, đếm giờ dùng app, sổ giờ đến / về
├── ui/         # Cửa sổ chính (chia theo việc: mặt đồng hồ, vị trí / DPI, nhắc nhở, mèo, cập nhật...), menu chuột phải, các hộp thoại
├── assets/     # Icon, sprite mèo, âm thanh
├── config.py   # Đọc / ghi cấu hình
└── messages.py # Toàn bộ câu chữ hiển thị
tests/          # Kiểm thử tự động: lương, thuế, lịch đi làm, Âm lịch, hẹn giờ, báo thức, phím tắt, key Pro, đếm giờ dùng app, heo đất, hồ sơ công sở
tools/          # Công cụ của tác giả (tạo key Pro) — không đóng gói vào app
```

### 🧪 Chạy kiểm thử

Không cần cài thêm thư viện:

```bash
python -m unittest discover -s tests -t . -v
```

Kiểm tra lỗi mã nguồn bằng [ruff](https://docs.astral.sh/ruff/) (quy tắc ở `pyproject.toml`):

```bash
pip install ruff
ruff check .
```

CI chạy cả hai mỗi lần push / mở pull request (`.github/workflows/ci.yml`) và trước khi build bản phát hành — hỏng thì không ra bản mới.

---

## ☕ Ủng hộ tác giả

Menu chuột phải → **Trợ giúp → Ủng hộ tác giả...** (QR chuyển khoản, Momo, Ko-fi, hoặc tặng sao trên GitHub).
Cấu hình thông tin: `DONATE_INFO` trong `app/constants.py`, ảnh QR đặt tại `app/assets/donate/qr.png`.

### 🔑 Bán key Pro (dành cho tác giả)

Key là chữ ký số **Ed25519** (`FC1-<dữ liệu>.<chữ ký>`), app kiểm tra **offline** bằng khóa công khai trong `app/core/license.py`.
Giá & nội dung chuyển khoản: `PRO_INFO` trong `app/constants.py`.

```bash
python tools/make_key.py genkey                          # 1 lần duy nhất: tạo cặp khóa
python tools/make_key.py make "Nguyễn Văn A" a@gmail.com # mỗi đơn: in key + mẫu email để gửi
python tools/make_key.py check FC1-xxxx.yyyy             # kiểm tra key khách báo lỗi
python tools/make_key.py list [tìm kiếm]                 # tra lại key đã bán (khách mất mail)
```

Khóa **bí mật** nằm ở `%USERPROFILE%\.floating-clock-license\private_key.txt` (ngoài repo) — **sao lưu cẩn thận, không commit, không gửi ai**. Mất file này thì không tạo được key mới khớp với các bản app đã phát hành.

## 📜 Giấy phép

Mã nguồn: **PolyForm Noncommercial 1.0.0** kèm điều khoản bổ sung — xem [`LICENSE`](LICENSE).

- Ai cũng được tải và dùng **bản chính thức** miễn phí, kể cả dùng ở công ty.
- Được xem / học / sửa mã nguồn cho mục đích phi thương mại.
- **Không** được bán lại, cho thuê hay phát hành bản sửa đổi để kiếm tiền khi chưa được tác giả đồng ý bằng văn bản.
- Chỉ tải app tại trang [Releases](https://github.com/nothingistoo-late/floating-clock/releases) chính thức.

Các thành phần đi kèm (mpv — GPL, yt-dlp, font Be Vietnam Pro, âm thanh) giữ giấy phép riêng — xem [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).
