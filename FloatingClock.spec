# -*- mode: python ; coding: utf-8 -*-
import os
import re

from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

block_cipher = None

# Thông tin hiện ở chuột phải file exe > Properties > Details, lấy từ APP_VERSION để khỏi sửa 2 nơi
with open('app/constants.py', encoding='utf-8') as f:
    app_version = re.search(r'^APP_VERSION = "v([\d.]+)', f.read(), re.M).group(1)
version_numbers = tuple(([int(n) for n in app_version.split('.')] + [0, 0, 0, 0])[:4])
version_info = VSVersionInfo(
    ffi=FixedFileInfo(filevers=version_numbers, prodvers=version_numbers),
    kids=[
        StringFileInfo([StringTable('042A04B0', [       # 042A = tiếng Việt, 04B0 = Unicode
            StringStruct('ProductName', 'Floating Clock'),
            StringStruct('FileDescription', 'Floating Clock'),
            StringStruct('FileVersion', app_version),
            StringStruct('ProductVersion', app_version),
            StringStruct('OriginalFilename', 'FloatingClock.exe'),
        ])]),
        VarFileInfo([VarStruct('Translation', [0x042A, 0x04B0])]),
    ],
)

# Gather data files
datas = [
    ('app/assets', 'app/assets'),
    ('icon.ico', '.'),
    ('clock_config.example.json', '.'),
]

# Include yt-dlp.exe if present
if os.path.exists('app/bin/yt-dlp.exe'):
    datas.append(('app/bin/yt-dlp.exe', 'app/bin'))

a = Analysis(
    ['main.py'],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=[],       # app chỉ dùng thư viện chuẩn, PyInstaller tự dò được hết
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name='FloatingClock',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon='icon.ico',
    version=version_info,
)
