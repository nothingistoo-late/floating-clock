"""
Tự cập nhật (bản cài bằng Setup từ GitHub) — tải bộ cài mới, XÁC MINH chữ ký, rồi chạy cài đè im lặng.

Luồng:
  1. Tải "update-manifest.json" của bản phát hành → kiểm tra chữ ký Ed25519 (app/core/update_signature.py).
  2. Manifest phải đúng phiên bản vừa phát hiện + mới hơn bản đang chạy (chống hạ cấp về bản cũ).
  3. Tải file Setup ghi trong manifest về thư mục tạm, vừa tải vừa tính SHA256, khớp kích thước + SHA256.
  4. Chạy Setup với /SILENT ... /RELAUNCH=1 → app tự thoát, Setup cài đè rồi mở lại app
     (cấu hình & dữ liệu ở %LOCALAPPDATA%\\FloatingClock nên không mất gì).

Không áp dụng cho: bản Microsoft Store (Store tự cập nhật), bản Portable (không có bộ cài),
chạy từ mã nguồn (dev), hoặc khi app chưa có khóa kiểm tra → quay về mở trang GitHub như cũ.
"""
import glob
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from app.constants import APP_VERSION, GITHUB_REPO
from app.core.logger import log_exception_throttled
from app.core.net_utils import create_secure_ssl_context
from app.core.packaging import is_msix_packaged
from app.core.update_signature import (
    MANIFEST_MAX_BYTES,
    MANIFEST_NAME,
    UpdateSignatureError,
    has_update_public_key,
    parse_and_verify_manifest,
)
from app.services.update_service import UpdateManager

TEMP_PREFIX = "FloatingClock-update-"
# Link tải asset hợp lệ phải bắt đầu bằng đây (GitHub sẽ chuyển hướng sang *.githubusercontent.com)
DOWNLOAD_PREFIX = f"https://github.com/{GITHUB_REPO}/releases/download/"


class UpdateCancelled(Exception):
    """Người dùng bấm Hủy giữa chừng."""


def _is_allowed_url(url):
    """Chỉ HTTPS tới github.com hoặc *.githubusercontent.com (nơi GitHub thật sự lưu file)."""
    try:
        parts = urlsplit(str(url))
    except ValueError:
        return False
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host:
        return False
    return host == "github.com" or host.endswith(".githubusercontent.com")


class _SafeRedirectHandler(urllib.request.HTTPRedirectHandler):
    """Theo chuyển hướng của GitHub nhưng chặn mọi chỗ nhảy sang HTTP thường / tên miền lạ."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not _is_allowed_url(newurl):
            raise urllib.error.URLError(f"Chuyển hướng tới địa chỉ không tin cậy: {newurl}")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class UpdateInstaller:
    """Tải + xác minh + chạy bộ cài bản mới. Mỗi lúc chỉ chạy 1 lượt."""

    MAX_SETUP_BYTES = 400 * 1024 * 1024
    CHUNK = 64 * 1024
    TIMEOUT = 30
    STALE_TEMP_SEC = 24 * 3600
    INSTALLER_ARGS = ("/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS", "/relaunch=1")

    def __init__(self):
        self._cancel = threading.Event()
        self._thread = None
        self.temp_dir = None

    # ---------------- Có tự cập nhật được không? ----------------
    @staticmethod
    def install_dir():
        return os.path.dirname(os.path.abspath(sys.executable))

    @classmethod
    def is_installed_build(cls):
        """Bản đóng gói exe cài bằng Setup (cạnh exe có trình gỡ unins000.exe của Inno Setup)."""
        if not getattr(sys, "frozen", False) or is_msix_packaged():
            return False
        try:
            return bool(glob.glob(os.path.join(cls.install_dir(), "unins*.exe")))
        except OSError:
            return False

    @staticmethod
    def find_asset(update_info, name):
        for a in (update_info or {}).get("assets") or []:
            if isinstance(a, dict) and a.get("name") == name:
                return a
        return None

    @classmethod
    def can_self_update(cls, update_info):
        """True nếu bản này tự cài được bản mới (bản cài Setup + app có khóa + release có manifest)."""
        return (
            cls.is_installed_build()
            and has_update_public_key()
            and cls.find_asset(update_info, MANIFEST_NAME) is not None
        )

    @property
    def running(self):
        return self._thread is not None and self._thread.is_alive()

    # ---------------- Tải & xác minh (luồng ngầm) ----------------
    def start(self, update_info, on_progress=None, on_done=None, dispatcher=None):
        """
        Bắt đầu tải ở luồng ngầm.

        :param on_progress: fn(stage, done_bytes, total_bytes) — stage: "manifest" | "download" | "verify"
        :param on_done: fn(result) — {"ok": True, "path", "version"} hoặc {"ok": False, "error", "cancelled"}
        :param dispatcher: đưa callback về luồng Tkinter (vd: lambda fn: root.after(0, fn))
        """
        if self.running:
            return False
        self._cancel.clear()

        def _call(fn, *args):
            if fn is None:
                return
            if dispatcher:
                dispatcher(lambda: fn(*args))
            else:
                fn(*args)

        def _worker():
            try:
                path, version = self._download_and_verify(update_info, lambda *a: _call(on_progress, *a))
                _call(on_done, {"ok": True, "path": path, "version": version})
            except UpdateCancelled:
                self.cleanup()
                _call(on_done, {"ok": False, "cancelled": True, "error": "Đã hủy"})
            except Exception as e:  # noqa: BLE001 — mọi lỗi đều báo lại cho người dùng, không cài
                log_exception_throttled(source="UpdateInstall")
                self.cleanup()
                _call(on_done, {"ok": False, "cancelled": False, "error": str(e) or e.__class__.__name__})

        self._thread = threading.Thread(target=_worker, name="UpdateInstaller", daemon=True)
        self._thread.start()
        return True

    def cancel(self):
        self._cancel.set()

    def _check_cancel(self):
        if self._cancel.is_set():
            raise UpdateCancelled()

    def _opener(self):
        return urllib.request.build_opener(
            urllib.request.HTTPSHandler(context=create_secure_ssl_context()),
            _SafeRedirectHandler(),
        )

    def _open(self, url):
        if not str(url).startswith(DOWNLOAD_PREFIX):
            raise UpdateSignatureError("Link tải không phải từ trang Release của Floating Clock")
        req = urllib.request.Request(url, headers={"User-Agent": f"TopFloatingClock/{APP_VERSION}"})
        return self._opener().open(req, timeout=self.TIMEOUT)

    def _download_and_verify(self, update_info, progress):
        self.cleanup_stale_temp()
        latest = (update_info or {}).get("latest_version", "")

        # 1. Manifest đã ký
        progress("manifest", 0, 0)
        m_asset = self.find_asset(update_info, MANIFEST_NAME)
        if m_asset is None:
            raise UpdateSignatureError("Bản phát hành này chưa có file xác minh (update-manifest.json)")
        with self._open(m_asset.get("download_url", "")) as res:
            raw = res.read(MANIFEST_MAX_BYTES + 1)
        self._check_cancel()
        manifest = parse_and_verify_manifest(raw)

        # 2. Đúng bản vừa phát hiện + mới hơn bản đang chạy
        if UpdateManager.parse_version(manifest["version"]) != UpdateManager.parse_version(latest):
            raise UpdateSignatureError(f"Manifest ghi phiên bản {manifest['version']}, không khớp bản {latest}")
        if not UpdateManager.is_newer_version(manifest["version"], APP_VERSION):
            raise UpdateSignatureError("Bản trong manifest không mới hơn bản đang dùng")
        if manifest["size"] > self.MAX_SETUP_BYTES:
            raise UpdateSignatureError("File cài đặt lớn bất thường")
        s_asset = self.find_asset(update_info, manifest["file"])
        if s_asset is None:
            raise UpdateSignatureError(f"Không thấy file {manifest['file']} trong bản phát hành")

        # 3. Tải Setup, vừa tải vừa băm
        self.temp_dir = tempfile.mkdtemp(prefix=TEMP_PREFIX)
        path = os.path.join(self.temp_dir, manifest["file"])
        total = manifest["size"]
        done = 0
        sha = hashlib.sha256()
        last_report = 0.0
        progress("download", 0, total)
        with self._open(s_asset.get("download_url", "")) as res, open(path, "wb") as f:
            while True:
                self._check_cancel()
                chunk = res.read(self.CHUNK)
                if not chunk:
                    break
                done += len(chunk)
                if done > total:
                    raise UpdateSignatureError("File tải về lớn hơn kích thước đã ký")
                sha.update(chunk)
                f.write(chunk)
                now = time.monotonic()
                if now - last_report >= 0.1:
                    last_report = now
                    progress("download", done, total)
        progress("download", done, total)

        # 4. Khớp kích thước + SHA256 đã ký
        progress("verify", done, total)
        if done != total:
            raise UpdateSignatureError("File tải về bị thiếu (mạng chập chờn?), thử lại nha")
        if sha.hexdigest() != manifest["sha256"]:
            raise UpdateSignatureError("SHA256 của file tải về KHÔNG khớp chữ ký — đã hủy cài đặt")
        self._check_cancel()
        return path, manifest["version"]

    # ---------------- Chạy bộ cài ----------------
    @classmethod
    def launch_installer(cls, path):
        """
        Chạy Setup ở chế độ im lặng (tiến trình tách rời app). Trả True nếu khởi chạy được.
        Gọi xong thì app phải tự thoát ngay để Setup ghi đè được file exe.
        """
        log_path = os.path.join(os.path.dirname(path), "install.log")
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        try:
            subprocess.Popen(
                [path, *cls.INSTALLER_ARGS, f"/LOG={log_path}"],
                cwd=os.path.dirname(path),
                creationflags=flags,
                close_fds=True,
            )
            return True
        except OSError:
            return False

    # ---------------- Dọn file tạm ----------------
    def cleanup(self):
        """Xóa thư mục tạm của lượt tải này (khi lỗi / hủy)."""
        if self.temp_dir:
            shutil.rmtree(self.temp_dir, ignore_errors=True)
            self.temp_dir = None

    @classmethod
    def cleanup_stale_temp(cls, base=None):
        """Xóa thư mục tải của các lần cập nhật trước (Setup đã chạy xong từ lâu)."""
        base = base or tempfile.gettempdir()
        now = time.time()
        try:
            names = os.listdir(base)
        except OSError:
            return
        for name in names:
            if not name.startswith(TEMP_PREFIX):
                continue
            full = os.path.join(base, name)
            try:
                if os.path.isdir(full) and now - os.path.getmtime(full) > cls.STALE_TEMP_SEC:
                    shutil.rmtree(full, ignore_errors=True)
            except OSError:
                pass
