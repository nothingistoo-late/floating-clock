# Chính sách quyền riêng tư — Floating Clock - Đồng hồ vạn năng

*Áp dụng từ ngày 08/12/2026 · [English version below](#privacy-policy-english)*

Floating Clock là đồng hồ nổi trên màn hình cho dân văn phòng. App **không có tài khoản, không quảng cáo,
không gửi số liệu sử dụng (telemetry) cho tác giả**. Mọi dữ liệu bạn nhập hoặc app ghi lại đều nằm trên máy của bạn.

## 1. Dữ liệu lưu trên máy của bạn

Lưu trong thư mục `%LOCALAPPDATA%\FloatingClock` trên máy tính của bạn, không gửi đi đâu:

| Dữ liệu | Dùng để làm gì |
| :--- | :--- |
| Cài đặt: giờ làm, lương, Lịch đi làm (ngày nghỉ, tăng ca, thưởng / bị trừ), thuế / BHXH, thành phố xem thời tiết, mục tiêu Heo đất | Tính lương, đếm ngược tan làm, hiển thị trên đồng hồ |
| API key AI (nếu bạn tự nhập) | Gọi dịch vụ AI bạn chọn. Được mã hóa bằng DPAPI của Windows — chỉ tài khoản Windows của bạn trên máy đó giải mã được |
| Key Floating Clock Pro (có tên và email người mua) | Mở khóa bản Pro. Key được kiểm tra ngay trên máy, không gửi đi để xác thực |
| Số liệu "Lương của tôi đi đâu?" (chỉ khi bạn bật, mặc định tắt) | Tên nhóm đã phân loại (vd "Excel", "Facebook", "Đọc báo") và số giây dùng mỗi ngày |
| Sổ giờ đến / về của "Hồ sơ công sở" (tắt được trong hộp thoại Hồ sơ công sở) | Giờ dùng máy đầu tiên và cuối cùng mỗi ngày (HH:MM), để thống kê đi làm và mở huy hiệu |
| Nhật ký lỗi | Ghi lỗi của app để sửa lỗi; chỉ nằm trên máy, tự giới hạn dung lượng |

## 2. Dữ liệu app đọc nhưng không lưu

Khi bạn bật **"Lương của tôi đi đâu?"**, cứ vài giây app đọc **tên cửa sổ đang dùng** và **tên file chương trình**
(vd `chrome.exe`) để xếp vào một nhóm như "YouTube" hay "Excel". App **chỉ lưu tên nhóm và số giây** —
không lưu tiêu đề cửa sổ, địa chỉ trang web, nội dung bạn gõ hay ảnh màn hình.

App cũng đọc **khoảng thời gian không đụng chuột / bàn phím** để không tính lúc bạn rời máy.
Không ghi lại phím bấm, không chụp màn hình.

## 3. Khi nào app kết nối Internet

| Dịch vụ | Khi nào | Gửi đi những gì |
| :--- | :--- | :--- |
| Open-Meteo (thời tiết) | Khi bật hiển thị thời tiết (mặc định bật, tắt được trong cài đặt) | Tọa độ của **thành phố bạn chọn** (không dùng GPS / vị trí thật của máy) |
| Dịch vụ AI bạn chọn (Google Gemini, OpenAI, Groq, OpenRouter) | Chỉ khi bạn tự nhập API key | Một câu nhờ viết lời động viên kèm thời điểm trong ngày (vd "buổi chiều") và API key của bạn. **Không** gửi lương, lịch làm hay dữ liệu cá nhân nào khác. Dữ liệu tại dịch vụ đó theo chính sách của họ |
| GitHub | Bản cài từ GitHub: kiểm tra bản mới khi mở app (tắt được) hoặc khi bạn bấm "Kiểm tra bản cập nhật". Bản Microsoft Store **không** tự kiểm tra — Store tự cập nhật | Yêu cầu đọc thông tin bản phát hành mới nhất; cùng lúc đó tải bản mới của yt-dlp (công cụ phát YouTube) từ trang GitHub chính chủ |
| YouTube | Chỉ khi bạn dán link video / playlist để xem trên đồng hồ | Link bạn dán (trình phát tải video trực tiếp từ YouTube) |

Như mọi kết nối Internet, các dịch vụ trên nhìn thấy địa chỉ IP của bạn. Tác giả không nhận được dữ liệu nào từ các kết nối này.

## 4. Chia sẻ dữ liệu

Tác giả **không thu thập, không bán, không chia sẻ** dữ liệu của bạn với bất kỳ ai. App không có quảng cáo hay
công cụ theo dõi của bên thứ ba.

Ảnh thẻ (Heo đất, Hồ sơ công sở, báo cáo) chỉ được chép vào clipboard khi **bạn bấm nút chép** — bạn tự quyết định dán ở đâu.

**Xuất cài đặt:** file chỉ được ghi vào chỗ **bạn chọn** khi bạn bấm "Xuất cài đặt". File có mức lương và lịch đi làm của bạn
ở dạng đọc được, nên đừng gửi cho người lạ. File **không** có API key AI và key Pro.

**Sao chép thông tin lỗi:** gồm phiên bản app, phiên bản Windows, tỉ lệ màn hình và 50 dòng nhật ký lỗi cuối
(tên tài khoản Windows trong đường dẫn được che). Nội dung chỉ được chép vào clipboard, app không tự gửi đi.

**Thông báo Windows** (mặc định tắt): nội dung nhắc nhở, gồm cả ghi chú báo thức, hiện ở góc màn hình và nằm lại
trong Trung tâm thông báo của Windows cho tới khi bạn xóa.

**Mua Floating Clock Pro:** bạn chuyển khoản và gửi email cho tác giả ngoài app. Email chỉ dùng để gửi key cho bạn.

## 5. Xóa dữ liệu

- "Lương của tôi đi đâu?" → nút **Xóa dữ liệu**.
- Hồ sơ công sở → nút **Xóa giờ đến / về** (hoặc tắt hẳn sổ giờ đến / về).
- Xóa toàn bộ: thoát app rồi xóa thư mục `%LOCALAPPDATA%\FloatingClock`.
- Bản Microsoft Store: gỡ app thì Windows xóa luôn dữ liệu của app.

## 6. Trẻ em

App dành cho người đi làm, không nhắm tới trẻ em và không cố ý thu thập dữ liệu của trẻ em.

## 7. Thay đổi và liên hệ

Chính sách này có thể được cập nhật khi app thêm tính năng; ngày áp dụng ở đầu trang sẽ đổi theo.
Câu hỏi về quyền riêng tư: mở issue tại https://github.com/nothingistoo-late/floating-clock/issues

---

## Privacy Policy (English)

*Effective December 8, 2026*

Floating Clock - Đồng hồ vạn năng ("Floating Clock") is a floating desktop clock for office workers.
It has **no accounts, no ads and no telemetry**. Everything you enter or the app records stays on your device.

**Stored locally** (in `%LOCALAPPDATA%\FloatingClock`, never uploaded): your settings (work hours, salary,
work calendar, tax settings, weather city, savings goals); your AI API key if you enter one (encrypted with
Windows DPAPI); your Pro license key (contains the buyer's name and email, verified offline); daily usage totals
per category for "Where does my salary go?" (opt-in, off by default); first and last computer-use time per day
for the "Office profile" (can be turned off); a local error log.

**Read but not stored:** when "Where does my salary go?" is enabled, the app reads the foreground window title
and program name every few seconds to classify it into a category (e.g. "YouTube", "Excel"). Only the category
and the number of seconds are saved — no window titles, URLs, keystrokes or screenshots. The app also reads
idle time (time since last mouse / keyboard input) to skip time away from the computer.

**Network connections:** Open-Meteo (coordinates of the city you selected, for weather; on by default, can be turned off); the AI provider you
choose (Google Gemini, OpenAI, Groq or OpenRouter) only if you enter your own API key — the request contains a
fixed prompt for a motivational quote, the time of day and your API key, and no personal data; GitHub to check
for new versions and update the bundled yt-dlp video tool (GitHub builds only — the Microsoft Store version does not); YouTube only when you paste a link
to play. These services see your IP address like any Internet connection. The developer receives no data.

**Sharing:** the developer does not collect, sell or share your data. There are no ads or third-party trackers.
Cards are copied to the clipboard only when you press the copy button. "Export settings" writes a file only where you
choose; it contains your salary and work calendar in readable form, but not your AI API key or Pro key. "Copy error info"
puts the app version, Windows version, display scale and the last 50 error log lines (Windows user name masked) on the
clipboard; nothing is sent automatically. Windows notifications are off by default; when on, reminder text (including
alarm notes) also appears in the Windows notification center. When you buy Pro, your email is used only
to send you the license key.

**Deleting data:** use the "Clear data" buttons in the app, delete the `%LOCALAPPDATA%\FloatingClock` folder,
or uninstall the Microsoft Store version (Windows removes its data).

**Children:** the app is intended for working adults and does not knowingly collect data from children.

**Contact:** https://github.com/nothingistoo-late/floating-clock/issues
