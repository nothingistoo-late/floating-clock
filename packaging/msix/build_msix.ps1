<#
.SYNOPSIS
  Đóng gói Floating Clock thành MSIX để nộp lên Microsoft Store.

.DESCRIPTION
  1. Gom file vào dist\msix: FloatingClock.exe, mpv.exe (+ giấy phép), LICENSE, THIRD_PARTY_NOTICES.md
  2. Tạo logo Store từ icon.ico (ảnh pixel art → phóng to theo bội số nguyên, giữ nét)
  3. Điền AppxManifest.template.xml → dist\msix\AppxManifest.xml
  4. makeappx pack → dist\FloatingClock_<version>.msix (CHƯA ký — Microsoft Store tự ký khi phát hành)

  Cần build exe trước:  pyinstaller FloatingClock.spec --clean --noconfirm

.PARAMETER Register
  Thử trên máy mình trước khi nộp Store: đăng ký thẳng thư mục dist\msix (không cần ký,
  cần bật Developer Mode trong Cài đặt Windows). Gỡ bằng: Get-AppxPackage *FloatingClock* | Remove-AppxPackage

.EXAMPLE
  powershell -ExecutionPolicy Bypass -File packaging\msix\build_msix.ps1 -Version v2.8.0
.EXAMPLE
  powershell -ExecutionPolicy Bypass -File packaging\msix\build_msix.ps1 -Register
#>
param(
    [string]$Version = "",
    # Lấy ở Partner Center > Product identity. Để trống = giá trị thử nghiệm (chỉ dùng trên máy mình)
    [string]$IdentityName = $env:MSIX_IDENTITY_NAME,
    [string]$Publisher = $env:MSIX_PUBLISHER,
    [string]$PublisherDisplayName = $env:MSIX_PUBLISHER_DISPLAY_NAME,
    # Tên app trên Store — phải TRÙNG tên đã giữ ở Partner Center (Product management > Product identity)
    [string]$DisplayName = $env:MSIX_DISPLAY_NAME,
    [string]$ExePath = "dist\FloatingClock.exe",
    [string]$OutDir = "dist",
    [switch]$Register
)

$ErrorActionPreference = "Stop"
$Root = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Set-Location $Root

if (-not $IdentityName) { $IdentityName = "FloatingClock.Dev" }
if (-not $Publisher) { $Publisher = "CN=FloatingClockDev" }
if (-not $PublisherDisplayName) { $PublisherDisplayName = "nothingistoo-late" }
# File này lưu UTF-8 có BOM để Windows PowerShell 5.1 đọc đúng chữ tiếng Việt — giữ nguyên khi sửa
if (-not $DisplayName) { $DisplayName = "Floating Clock - Đồng hồ vạn năng" }

# ---- Phiên bản: "v2.7.0" → "2.7.0.0" (Store bắt buộc số cuối = 0) ----
if (-not $Version) {
    $m = Select-String -Path "app\constants.py" -Pattern 'APP_VERSION\s*=\s*"([^"]+)"' | Select-Object -First 1
    if (-not $m) { throw "Khong doc duoc APP_VERSION trong app\constants.py" }
    $Version = $m.Matches[0].Groups[1].Value
}
$nums = @(($Version.TrimStart("v", "V") -split "[.\-+]") | Where-Object { $_ -match '^\d+$' } | Select-Object -First 3)
if ($nums.Count -eq 0) { throw "Phien ban khong hop le: $Version" }
while ($nums.Count -lt 3) { $nums += "0" }
$MsixVersion = (($nums + "0") -join ".")
Write-Host "Phien ban MSIX: $MsixVersion  ($IdentityName)"

if (-not [System.IO.Path]::IsPathRooted($OutDir)) { $OutDir = Join-Path $Root $OutDir }
if (-not [System.IO.Path]::IsPathRooted($ExePath)) { $ExePath = Join-Path $Root $ExePath }
if (-not (Test-Path $ExePath)) { throw "Chua co $ExePath - chay PyInstaller truoc (pyinstaller FloatingClock.spec)" }

# ---- 1. Gom file ----
$Stage = Join-Path $OutDir "msix"
if (Test-Path $Stage) { Remove-Item -Recurse -Force $Stage }
New-Item -ItemType Directory -Force -Path "$Stage\Assets", "$Stage\app\bin" | Out-Null
Copy-Item $ExePath "$Stage\FloatingClock.exe"
foreach ($f in "mpv.exe", "mpv-LICENSE.GPL.txt", "mpv-BUILD-INFO.txt") {
    if (Test-Path "app\bin\$f") { Copy-Item "app\bin\$f" "$Stage\app\bin\" }
}
if (-not (Test-Path "$Stage\app\bin\mpv.exe")) { Write-Warning "Khong co app\bin\mpv.exe - tinh nang YouTube se khong chay trong goi nay" }
Copy-Item "LICENSE" "$Stage\LICENSE.txt"
Copy-Item "THIRD_PARTY_NOTICES.md" "$Stage\"

# ---- 2. Logo từ icon.ico (pixel art 32px → phóng to bội số nguyên, đặt giữa nền trong suốt) ----
Add-Type -AssemblyName System.Drawing
$icon = New-Object System.Drawing.Icon((Join-Path $Root "icon.ico"), 256, 256)
$src = $icon.ToBitmap()
function New-Logo([int]$Size, [string]$Path) {
    $scale = [Math]::Max(1, [Math]::Floor($Size / $src.Width))
    $w = $src.Width * $scale
    $off = [int](($Size - $w) / 2)
    $bmp = New-Object System.Drawing.Bitmap($Size, $Size)
    $g = [System.Drawing.Graphics]::FromImage($bmp)
    $g.Clear([System.Drawing.Color]::Transparent)
    $g.InterpolationMode = [System.Drawing.Drawing2D.InterpolationMode]::NearestNeighbor
    $g.PixelOffsetMode = [System.Drawing.Drawing2D.PixelOffsetMode]::Half
    $g.DrawImage($src, $off, $off, $w, $w)
    $bmp.Save($Path, [System.Drawing.Imaging.ImageFormat]::Png)
    $g.Dispose(); $bmp.Dispose()
}
New-Logo 44 "$Stage\Assets\Square44x44Logo.png"
New-Logo 150 "$Stage\Assets\Square150x150Logo.png"
New-Logo 50 "$Stage\Assets\StoreLogo.png"

# ---- 3. Manifest ----
function ConvertTo-XmlText([string]$s) { return [System.Security.SecurityElement]::Escape($s) }
$xml = Get-Content -Raw -Encoding UTF8 "packaging\msix\AppxManifest.template.xml"
$xml = $xml.Replace("{{IDENTITY_NAME}}", (ConvertTo-XmlText $IdentityName))
$xml = $xml.Replace("{{PUBLISHER}}", (ConvertTo-XmlText $Publisher))
$xml = $xml.Replace("{{PUBLISHER_DISPLAY_NAME}}", (ConvertTo-XmlText $PublisherDisplayName))
$xml = $xml.Replace("{{DISPLAY_NAME}}", (ConvertTo-XmlText $DisplayName))
$xml = $xml.Replace("{{VERSION}}", $MsixVersion)
if ($xml -match "\{\{[A-Z_]+\}\}") { throw "Manifest con cho chua dien: $($Matches[0])" }
[System.IO.File]::WriteAllText("$Stage\AppxManifest.xml", $xml, (New-Object System.Text.UTF8Encoding $false))

# ---- Thử trên máy: đăng ký thư mục (Developer Mode), không cần ký ----
if ($Register) {
    Get-AppxPackage -Name $IdentityName | Remove-AppxPackage
    Add-AppxPackage -Register "$Stage\AppxManifest.xml"
    Write-Host "Da cai ban thu nghiem - mo '$DisplayName' trong Start menu."
    return
}

# ---- 4. Đóng gói ----
$makeappx = Get-ChildItem "${env:ProgramFiles(x86)}\Windows Kits\10\bin\*\x64\makeappx.exe" -ErrorAction SilentlyContinue |
    Sort-Object { [version]($_.Directory.Parent.Name) } -Descending | Select-Object -First 1
if (-not $makeappx) { throw "Khong tim thay makeappx.exe - cai Windows SDK (https://developer.microsoft.com/windows/downloads/windows-sdk/)" }
$Out = Join-Path $OutDir ("FloatingClock_v" + ($nums -join ".") + ".msix")
& $makeappx.FullName pack /d $Stage /p $Out /o /h SHA256
if ($LASTEXITCODE -ne 0) { throw "makeappx pack that bai (ma $LASTEXITCODE)" }
Write-Host "Xong: $Out  (chua ky - tai len Partner Center, Microsoft Store tu ky)"
