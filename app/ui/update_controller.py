"""
Cập nhật: kiểm tra bản app mới (GitHub Releases) + cập nhật yt-dlp cùng lúc, rồi tự tải & cài nếu người dùng bấm.
Bản Microsoft Store không dùng tới (Store tự cập nhật).
"""
from datetime import datetime

from app.constants import APP_VERSION
from app.core.packaging import is_msix_packaged
from app.messages import STORE_TEXTS, UPDATE_TEXTS
from app.services.update_installer import UpdateInstaller
from app.services.update_service import UpdateManager
from app.services.ytdlp_updater import YtDlpUpdater
from app.ui.dialogs.update_dialog import UpdateNotificationDialog
from app.ui.dialogs.update_install_dialog import UpdateInstallDialog
from app.ui.dialogs.update_progress_dialog import UpdateProgressDialog


def ytdlp_result_text(res):
    """Một dòng tóm tắt kết quả cập nhật yt-dlp để ghép vào thông báo."""
    name = "yt-dlp (trình lấy video YouTube)"
    if res.get("skipped"):
        return f"{name}: đang cập nhật ở nền, thử lại sau ít phút."
    if res.get("updated"):
        return f"{name}: đã cập nhật {res.get('before')} → {res.get('after')} ✓"
    if res.get("ok"):
        return f"{name}: đang là bản mới nhất ({res.get('after')})."
    if res.get("error"):
        return f"{name}: chưa cập nhật được (｡•́︿•̀｡)\n{res.get('error')}"
    return ""


class UpdateController:
    STARTUP_DELAY_MS = 4000
    TIMEOUT_MS = 5 * 60 * 1000      # 1 trong 2 kết quả không bao giờ về → đừng khóa lượt kiểm tra sau

    def __init__(self, app):
        self.app = app
        self.manager = UpdateManager(app.config)
        self.ytdlp = YtDlpUpdater()
        self.installer = UpdateInstaller()
        self._run = None        # lượt kiểm tra đang chạy

    def schedule_startup_check(self):
        if self.app.config.get("check_updates_on_startup", True) and not is_msix_packaged():
            self.app.root.after(self.STARTUP_DELAY_MS, self.check)

    def check(self, interactive=False):
        """interactive: người dùng tự bấm (có cửa sổ tiến trình). Tự chạy ngầm thì tối đa 1 lần / ngày."""
        dialogs = self.app.dialogs
        if is_msix_packaged():
            if interactive:
                dialogs.message("showinfo", STORE_TEXTS["update_title"], STORE_TEXTS["update_body"])
            return
        today = f"{datetime.now():%Y-%m-%d}"
        if not interactive and self.app.config.get("last_update_check_date", "") == today:
            return
        if self._run is not None:       # bấm 2 lần / lượt tự kiểm tra lúc khởi động chưa xong
            if interactive and dialogs.get("update_progress") is not None:
                dialogs.get("update_progress").lift()
            elif interactive:
                dialogs.message("showinfo", "Kiểm tra cập nhật",
                                "App đang kiểm tra cập nhật ở nền, chờ chút rồi thử lại nha (・ω・)ノ")
            return

        progress = None
        if interactive:
            progress = dialogs.open("update_progress", lambda: UpdateProgressDialog(self.app), stack=False)
        self._run = run = _UpdateRun(self, today, progress)
        if not self.ytdlp.update_async(callback=run.on_ytdlp, dispatcher=self.app.run_on_ui,
                                       on_progress=run.on_ytdlp_progress):
            run.ytdlp = {"skipped": True}   # đang cập nhật dở từ lượt trước
        self.app.root.after(self.TIMEOUT_MS, run.on_timeout)
        self.manager.check_for_updates(callback=run.on_app, dispatcher=self.app.run_on_ui)

    def finish(self, run):
        """Đủ kết quả của app lẫn yt-dlp → báo 1 lần."""
        self._run = None
        has_update, info, error = run.app_result
        if run.progress is not None:
            run.progress.close()
        if not error:
            self.app.config["last_update_check_date"] = run.today
            self.app.save_config()

        note = ytdlp_result_text(run.ytdlp)
        if has_update and info:
            auto = self.install if UpdateInstaller.can_self_update(info) else None
            self.app.dialogs.open("update", lambda: UpdateNotificationDialog(
                self.app, info, extra_note=note, on_auto_update=auto), stack=False)
        elif run.progress is not None:
            if error:
                line = f"Ứng dụng: không thể kết nối đến máy chủ GitHub:\n{error}"
            else:
                line = f"Ứng dụng: bạn đang dùng phiên bản mới nhất ({APP_VERSION}) rồi nha! (づ｡◕‿‿◕｡)づ"
            self.app.dialogs.message("showwarning" if error or run.ytdlp.get("error") else "showinfo",
                                     "Kiểm tra cập nhật", f"{line}\n\n{note}" if note else line)

    # ---------------- Tự tải & cài ----------------
    def install(self, info):
        """Bấm "Cập nhật ngay": mở cửa sổ tải + xác minh bộ cài (bản cài bằng Setup từ GitHub)."""
        self.app.dialogs.open("update_install", lambda: UpdateInstallDialog(
            self.app, info, self.installer, on_install=self._launch_and_quit), stack=False)

    def _launch_and_quit(self, setup_path):
        """Chạy bộ cài đã xác minh (im lặng, cài xong tự mở lại app) rồi thoát để nhường file exe."""
        if UpdateInstaller.launch_installer(setup_path):
            self.app.quit_app()
        else:
            self.app.dialogs.message("showerror", UPDATE_TEXTS["dlg_title"], UPDATE_TEXTS["launch_failed"])
            UpdateManager.open_release_page()


class _UpdateRun:
    """Một lượt kiểm tra: gom kết quả của app và yt-dlp (về không theo thứ tự)."""

    def __init__(self, controller, today, progress):
        self.controller = controller
        self.today = today
        self.progress = progress
        self.app_result = None
        self.ytdlp = None
        self._finished = False

    def _finish_if_ready(self):
        if not self._finished and self.app_result is not None and self.ytdlp is not None:
            self._finished = True
            self.controller.finish(self)

    def _progress_alive(self):
        return self.progress is not None and self.progress.winfo_exists()

    def on_app(self, has_update, info, error):
        self.app_result = (has_update, info, error)
        if self._progress_alive():
            if error:
                text = "không kết nối được GitHub"
            elif has_update:
                text = f"có bản mới {(info or {}).get('latest_version', '')}!"
            else:
                text = f"đang là bản mới nhất ({APP_VERSION})"
            self.progress.set_app_status(f"Ứng dụng: {text}", done=True)
        self._finish_if_ready()

    def on_ytdlp_progress(self, text):
        if self._progress_alive():
            self.progress.set_ytdlp_status(f"yt-dlp: {text.rstrip(' ✓')}", done=text.endswith("✓"))

    def on_ytdlp(self, result):
        self.ytdlp = result or {}
        if self._progress_alive():
            self.progress.set_ytdlp_status("yt-dlp: xong", done=True)
        self._finish_if_ready()

    def on_timeout(self):
        if self.app_result is None:
            self.app_result = (False, None, "Hết thời gian chờ phản hồi từ GitHub")
        if self.ytdlp is None:
            self.ytdlp = {"error": "Hết thời gian chờ cập nhật"}
        self._finish_if_ready()
