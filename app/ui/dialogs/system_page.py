"""Bảng điều khiển → trang Hệ thống & dữ liệu: chọn nhóm tính năng, nhắc nhở, khởi động, xuất / nhập cài đặt, báo lỗi."""
import tkinter as tk
from datetime import date
from tkinter import filedialog, messagebox

from app.constants import APP_VERSION
from app.core import diagnostics, features, settings_transfer
from app.core.autostart import is_start_with_windows, set_start_with_windows
from app.core.packaging import is_msix_packaged
from app.messages import STORE_TEXTS
from app.services.sound_service import sound_mgr
from app.ui import dpi
from app.ui.widgets import ToggleSwitch, label

FILE_TYPES = [("Cài đặt Floating Clock", "*.json")]


class SystemPage:
    """Phần trang Hệ thống & dữ liệu của ControlCenterDialog."""

    def _page_system(self, page):
        cfg = self.app.config
        c = self._card(page, "Tính năng đang dùng", "Tắt nhóm không cần cho gọn menu. Dữ liệu vẫn giữ nguyên, bật lại là có như cũ.")
        for key, name, note in features.FEATURES:
            row = self._row(c, (0, 6))
            var = tk.BooleanVar(value=features.is_on(cfg, key))
            ToggleSwitch(row, name, var, command=lambda k=key, v=var: self._set_feature(k, v.get())).pack(anchor="w")
            label(row, note, size=9, color="text3", bg=self.p["surface"], wraplength=500, justify="left").pack(
                anchor="w", padx=(54, 0))

        c = self._card(page, "Nhắc nhở")
        self._toggle_grid(c, [
            ("Âm thanh chuông báo", cfg.get("sound_enabled", True), self._toggle_sound_setting, None),
            (f"Nhắc uống nước mỗi {cfg.get('water_reminder', {}).get('interval_min', 45)} phút",
             cfg.get("water_reminder", {}).get("enabled", True), self._toggle_water_setting, None),
            ("Biểu tượng ở khay hệ thống", cfg.get("tray_icon", True), self._toggle_tray_setting, "tray_icon"),
            ("Gửi kèm thông báo Windows", cfg.get("windows_notify", False), self._toggle_notify_setting, "windows_notify"),
        ])

        c = self._card(page, "Khởi động & cập nhật")
        store_build = is_msix_packaged()
        if not store_build:
            self._toggle_grid(c, [
                ("Khởi động cùng Windows", is_start_with_windows(), self._toggle_autostart_setting, None),
                ("Tự kiểm tra bản mới khi mở app", cfg.get("check_updates_on_startup", True),
                 self._toggle_check_update_setting, None),
            ])
        row = self._row(c, (12, 0) if not store_build else 0)
        # Bản Microsoft Store: khởi động cùng Windows bật trong Cài đặt Windows, cập nhật do Store lo
        note = f"  ·  {STORE_TEXTS['update_note']}" if store_build else ""
        label(row, f"Phiên bản {APP_VERSION}{note}", color="text3", bg=self.p["surface"]).pack(side="left")
        if store_build:
            self._btn(row, STORE_TEXTS["autostart_menu"], self.app.open_startup_settings).pack(side="right")
        else:
            self._btn(row, "Kiểm tra bản mới", lambda: self.app.updates.check(interactive=True)).pack(side="right")

        c = self._card(page, "Chuyển sang máy khác",
                       "Xuất cài đặt, lịch đi làm, ngày lễ, báo thức... ra 1 file rồi nhập ở máy kia. "
                       "File có cả mức lương của bạn; không có API key và key Pro.")
        row = self._row(c, 0)
        self._btn(row, "Xuất cài đặt...", self._export_settings).pack(side="left")
        self._btn(row, "Nhập cài đặt...", self._import_settings).pack(side="left", padx=(8, 0))

        c = self._card(page, "Báo lỗi",
                       "App gặp lỗi? Bấm Sao chép rồi dán vào tin nhắn cho tác giả. "
                       "Nội dung gồm phiên bản app, phiên bản Windows và 50 dòng nhật ký lỗi cuối, không có lương hay API key.")
        row = self._row(c, 0)
        self._btn(row, "Sao chép thông tin lỗi", self._copy_report).pack(side="left")
        self._btn(row, "Mở thư mục dữ liệu", self._open_data_dir, "ghost").pack(side="left", padx=(8, 0))
        self.lbl_report_status = label(c, "", size=9, color="success", bg=self.p["surface"])
        self.lbl_report_status.pack(anchor="w", pady=(6, 0))

    # ---------------- Tính năng & nhắc nhở ----------------
    def _set_feature(self, key, value):
        features.set_on(self.app.config, key, value)
        self.app.features_changed()
        self.after(180, self.rebuild)       # đợi công tắc trượt xong rồi dựng lại danh sách trang

    def _toggle_tray_setting(self):
        self.app.config["tray_icon"] = self._var("_toggle_tray_setting").get()
        self.app.save_config()
        self.app.apply_tray_setting()

    def _toggle_notify_setting(self):
        want = self._var("_toggle_notify_setting").get()
        self.app.config["windows_notify"] = want
        if want and not self.app.config.get("tray_icon", True):
            self._var("_toggle_tray_setting").set(True)       # Windows gửi thông báo qua biểu tượng khay
            self._toggle_tray_setting()
        self.app.save_config()

    def _toggle_water_setting(self):
        self.app.config.setdefault("water_reminder", {})["enabled"] = self._var("_toggle_water_setting").get()
        self.app.save_config()

    def _toggle_sound_setting(self):
        self.app.config["sound_enabled"] = sound_mgr.sound_enabled = self._var("_toggle_sound_setting").get()
        self.app.save_config()

    # ---------------- Khởi động & cập nhật ----------------
    def _toggle_autostart_setting(self):
        var = self._var("_toggle_autostart_setting")
        want = var.get()
        success = set_start_with_windows(want)
        actual = is_start_with_windows()  # đồng bộ theo trạng thái thật (đường dẫn đổi / ghi registry lỗi)
        var.set(actual)
        if not success or actual != want:
            messagebox.showerror("Khởi động cùng Windows",
                                 "Không cập nhật được. Đường dẫn ứng dụng có thể đã đổi hoặc không ghi được Registry.",
                                 parent=self)

    def _toggle_check_update_setting(self):
        self.app.config["check_updates_on_startup"] = self._var("_toggle_check_update_setting").get()
        self.app.save_config()

    # ---------------- Xuất / nhập / báo lỗi ----------------
    def _export_settings(self):
        path = filedialog.asksaveasfilename(parent=self, title="Xuất cài đặt", filetypes=FILE_TYPES,
                                            defaultextension=".json",
                                            initialfile=f"FloatingClock-cai-dat-{date.today():%Y%m%d}.json")
        if not path:
            return
        try:
            settings_transfer.export_settings(self.app.config, path)
        except OSError as e:
            messagebox.showerror("Chưa xuất được", f"Không ghi được file:\n{e}", parent=self)
        else:
            messagebox.showinfo("Đã xuất", "Đã lưu file cài đặt. File có mức lương của bạn nên đừng gửi cho người lạ nha.",
                                parent=self)

    def _import_settings(self):
        path = filedialog.askopenfilename(parent=self, title="Nhập cài đặt", filetypes=FILE_TYPES)
        if not path:
            return
        try:
            settings = settings_transfer.read_settings(path)
        except settings_transfer.SettingsFileError as e:
            messagebox.showerror("Chưa nhập được", str(e), parent=self)
            return
        if messagebox.askyesno("Nhập cài đặt", "Cài đặt trong file sẽ thay cho cài đặt hiện tại trên máy này "
                               "(lương, lịch đi làm, ngày lễ, báo thức, giao diện...). Tiếp tục?", parent=self):
            settings_transfer.apply_settings(self.app.config, settings)
            self.app.reload_settings()       # vẽ lại mọi cửa sổ, kể cả bảng này

    def _copy_report(self):
        self.clipboard_clear()
        self.clipboard_append(diagnostics.build_report(dpi.scale()))
        self.lbl_report_status.configure(text="Đã sao chép, dán vào tin nhắn là gửi được.")

    def _open_data_dir(self):
        if not diagnostics.open_data_dir():
            messagebox.showerror("Báo lỗi", "Không mở được thư mục dữ liệu.", parent=self)
