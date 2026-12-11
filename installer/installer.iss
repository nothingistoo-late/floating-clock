; Inno Setup Script for Floating Clock
; Creates a professional Windows Setup Wizard (.exe)

#ifndef MyAppVersion
#define MyAppVersion "1.0.0"
#endif

#define MyAppName "Floating Clock"
#define MyAppPublisher "nothingistoo-late"
#define MyAppURL "https://github.com/nothingistoo-late/floating-clock"
#define MyAppExeName "FloatingClock.exe"

[Setup]
; App Information
AppId={{C6D2B19F-6F80-4D5C-B212-A83A20B71E14}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppVerName={#MyAppName} {#MyAppVersion}
AppPublisher={#MyAppPublisher}
AppPublisherURL={#MyAppURL}
AppSupportURL={#MyAppURL}
AppUpdatesURL={#MyAppURL}

; Destination Directories
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes

; Output Configuration
OutputDir=..\dist
OutputBaseFilename=FloatingClock_Setup_{#MyAppVersion}
Compression=lzma2/ultra64
SolidCompression=yes
WizardStyle=modern
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
; App tự cập nhật chạy Setup kèm /CLOSEAPPLICATIONS: nếu đồng hồ chưa tắt hẳn thì Setup tự đóng giúp
CloseApplications=yes

; Visuals
SetupIconFile=..\icon.ico
UninstallDisplayIcon={app}\{#MyAppExeName}
DisableWelcomePage=no

[Languages]
Name: "english"; MessagesFile: "compiler:Default.isl"

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: checkedonce
Name: "autostart"; Description: "Tự động khởi động cùng Windows khi mở máy"; GroupDescription: "Khởi động:"

[Files]
Source: "..\dist\FloatingClock.exe"; DestDir: "{app}"; Flags: ignoreversion
; Trình phát mpv cho tính năng xem YouTube khi rê chuột (để ngoài exe onefile cho khởi động nhanh)
Source: "..\app\bin\mpv.exe"; DestDir: "{app}\app\bin"; Flags: ignoreversion skipifsourcedoesntexist
; mpv là GPL → luôn phát hành kèm giấy phép & thông tin bản build (nguồn mã tương ứng)
Source: "..\app\bin\mpv-LICENSE.GPL.txt"; DestDir: "{app}\app\bin"; Flags: ignoreversion skipifsourcedoesntexist
Source: "..\app\bin\mpv-BUILD-INFO.txt"; DestDir: "{app}\app\bin"; Flags: ignoreversion skipifsourcedoesntexist
; Giấy phép của Floating Clock & các thành phần bên thứ ba
Source: "..\LICENSE"; DestDir: "{app}"; DestName: "LICENSE.txt"; Flags: ignoreversion
Source: "..\THIRD_PARTY_NOTICES.md"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\{cm:UninstallProgram,{#MyAppName}}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon
; Không tạo shortcut Startup nữa — dùng Registry Run (đồng bộ với nút trong app).
; Shortcut cũ (nếu có) sẽ được app gỡ khi bật/tắt autostart trong Control Center.

[Registry]
Root: HKCU; Subkey: "Software\Microsoft\Windows\CurrentVersion\Run"; ValueType: string; ValueName: "FloatingClock"; ValueData: """{app}\{#MyAppExeName}"""; Flags: uninsdeletevalue; Tasks: autostart

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "{cm:LaunchProgram,{#StringChange(MyAppName, '&', '&&')}}"; Flags: nowait postinstall skipifsilent
; Tự cập nhật từ trong app: app chạy Setup với /SILENT /RELAUNCH=1 rồi tự thoát → cài xong mở lại app luôn
; (cài im lặng bình thường, vd. IT triển khai hàng loạt, không có /RELAUNCH=1 nên không tự mở app)
Filename: "{app}\{#MyAppExeName}"; Flags: nowait runasoriginaluser; Check: ShouldRelaunch

[Code]
function ShouldRelaunch: Boolean;
begin
  Result := ExpandConstant('{param:relaunch|0}') = '1';
end;
