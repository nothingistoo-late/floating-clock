# Đưa Floating Clock lên Microsoft Store

Bản Store được đóng gói dạng **MSIX**. Microsoft Store **tự ký số miễn phí** khi phát hành,
không cần mua chứng thư. Đăng ký tài khoản nhà phát triển **cá nhân** cũng miễn phí.

## App chạy trong gói Store khác bản thường thế nào

Dùng chung một file `FloatingClock.exe`. App tự nhận biết khi đang chạy trong gói MSIX
(`app/core/packaging.py`) và đổi hành vi:

| | Bản thường (Setup / Portable) | Bản Microsoft Store |
| :--- | :--- | :--- |
| Config & log | `%LOCALAPPDATA%\FloatingClock\` | như bản thường (Windows tự chuyển vào vùng riêng của gói) |
| Khởi động cùng Windows | Ghi Registry `Run` | Mở **Cài đặt > Ứng dụng > Khởi động** để người dùng tự bật (StartupTask trong manifest) |
| Cập nhật | Tự kiểm tra GitHub Releases | Store tự cập nhật, menu "Kiểm tra bản cập nhật" bị ẩn |

## Các bước nộp lần đầu

1. **Tạo tài khoản**: https://partner.microsoft.com/dashboard → chọn *Individual* (cá nhân), đăng nhập bằng tài khoản Microsoft cá nhân.
2. **Đặt tên app**: *Apps and games* → *New product* → *MSIX or PWA app* → đặt tên. Tên `Floating Clock` đã có người khác giữ,
   app dùng tên **`Floating Clock - Đồng hồ vạn năng`** (mặc định trong `build_msix.ps1`).
3. **Lấy danh tính gói**: trong app vừa tạo → *Product management* → *Product identity*. Chép 3 giá trị:
   - `Package/Identity/Name`            → `MSIX_IDENTITY_NAME`
   - `Package/Identity/Publisher`       → `MSIX_PUBLISHER` (dạng `CN=XXXXXXXX-XXXX-...`)
   - `Package/Properties/PublisherDisplayName` → `MSIX_PUBLISHER_DISPLAY_NAME`
   - (không bắt buộc) `Package/Properties/DisplayName` → `MSIX_DISPLAY_NAME` — chỉ cần khi đổi sang tên khác tên mặc định.
     Tên trong gói phải TRÙNG tên đã giữ, nếu không Partner Center báo lỗi lúc tải gói lên.
4. **Khai báo cho CI**: GitHub repo → *Settings* → *Secrets and variables* → *Actions* → tab **Variables** → thêm 3 biến trên.
   Từ lần đẩy tag `v*` tiếp theo, CI build thêm file `.msix` (mục *Artifacts* của lượt chạy workflow).
5. **Nộp bài**: *Start your submission* → điền giá (Free), mô tả, ảnh chụp màn hình, độ tuổi → *Packages* → tải file `.msix` lên → *Submit*.
   Microsoft duyệt thường mất vài ngày.

## Build & thử trên máy mình

Cần Windows SDK (có `makeappx.exe`) và build exe trước:

```powershell
pyinstaller FloatingClock.spec --clean --noconfirm

# Đóng gói ra dist\FloatingClock_vX.Y.Z.msix (dùng danh tính thật nếu đã đặt biến môi trường MSIX_*)
powershell -ExecutionPolicy Bypass -File packaging\msix\build_msix.ps1

# Hoặc cài thử thẳng từ thư mục (cần bật Developer Mode trong Cài đặt Windows, không cần ký)
powershell -ExecutionPolicy Bypass -File packaging\msix\build_msix.ps1 -Register
# Gỡ bản thử:
Get-AppxPackage *FloatingClock* | Remove-AppxPackage
```

Khi cài thử, kiểm tra: mở app, đổi cài đặt rồi tắt / mở lại (config phải còn), menu chuột phải
→ Hệ thống → "Khởi động cùng Windows..." phải mở trang Cài đặt và có dòng Floating Clock.

## Lưu ý khi Microsoft duyệt

- **Logo** đang được phóng to tự động từ `icon.ico` (32×32). Nên vẽ logo riêng ≥ 300×300 cho đẹp trên Store.
- **Tính năng YouTube** (yt-dlp + mpv) có thể bị xét kỹ vì liên quan điều khoản của YouTube.
  Nếu bị từ chối vì lý do này, cần tắt tính năng đó trong bản Store.
- `Resource Language` trong manifest là `vi-VN` → trang giới thiệu trên Store cần có bản tiếng Việt.
