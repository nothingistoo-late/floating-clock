"""
Weather Forecast Dialog (Open-Meteo realtime)
"""
import tkinter as tk

from app.constants import CITY_COORDINATES
from app.ui.widgets import Dropdown, RoundedButton, ThemedDialog, header, label


class WeatherForecastDialog(ThemedDialog):
    def __init__(self, master_app):
        super().__init__(master_app, "Thời tiết", width=440)
        self.app = master_app
        self._data = dict(getattr(self.app.weather_mgr, "current_data", {}) or {})
        self.show()
        self.update_weather_data()

    def build(self, body):
        header(body, "Thời tiết hiện tại", "Dữ liệu thời gian thực từ Open-Meteo").pack(fill="x")

        row = tk.Frame(body, bg=self.p["surface"])
        row.pack(fill="x", pady=(16, 12))
        cities = list(CITY_COORDINATES.keys())
        curr_city = self.app.config.get("weather", {}).get("city_name", "Hà Nội")
        self.cmb_city = Dropdown(row, cities, width=18)
        self.cmb_city.current(cities.index(curr_city) if curr_city in cities else 0)
        self.cmb_city.pack(side="left")
        self.cmb_city.bind("<<ComboboxSelected>>", lambda e: self.update_weather_data())
        RoundedButton(row, "Cập nhật", command=self.update_weather_data, variant="secondary", height=34).pack(side="left", padx=(8, 0))

        panel = tk.Frame(body, bg=self.p["surface2"], padx=20, pady=16)
        panel.pack(fill="x")
        self.lbl_temp = label(panel, "--°C", size=30, weight="bold", kind="display", bg=self.p["surface2"])
        self.lbl_temp.pack(anchor="w")
        self.lbl_desc = label(panel, "Đang tải dữ liệu thời tiết...", size=12, color="text", bg=self.p["surface2"],
                              wraplength=360, justify="left")
        self.lbl_desc.pack(anchor="w", pady=(2, 0))
        self.lbl_wind = label(panel, "", size=10, color="text2", bg=self.p["surface2"], wraplength=360, justify="left")
        self.lbl_wind.pack(anchor="w", pady=(6, 0))
        self._render()

        foot = self.footer(pady=(16, 0))
        RoundedButton(foot, "Đóng", command=self.close, variant="secondary", height=36).pack(side="right")

    def _render(self):
        d = self._data
        if not d:
            return
        try:
            self.lbl_temp.configure(text=f"{float(d.get('temp', 0)):.1f}°C")
        except (TypeError, ValueError):
            pass
        self.lbl_desc.configure(text=f"{d.get('desc', '')} · {d.get('city', '')}")
        self.lbl_wind.configure(text=f"Gió {d.get('wind', 0)} km/h")

    def update_weather_data(self):
        sel_city = self.cmb_city.get()
        self.app.config.setdefault("weather", {})
        self.app.config["weather"]["city_name"] = sel_city
        if sel_city in CITY_COORDINATES:
            lat, lon = CITY_COORDINATES[sel_city]
            self.app.config["weather"]["lat"] = lat
            self.app.config["weather"]["lon"] = lon
        self.app.save_config()
        self.lbl_desc.configure(text="Đang tải dữ liệu thời tiết...")

        def _on_fetched(txt, data):
            try:
                if not self.winfo_exists():
                    return
            except Exception:
                return
            if data:
                self._data = dict(data)
                self._render()
            self.app.refresh_view()

        def _on_error(reason):
            try:
                if not self.winfo_exists():
                    return
            except Exception:
                return
            if reason == "disabled":
                msg = "Thời tiết đang tắt — bật lại ở Bảng điều khiển → Thời tiết nha"
            else:
                msg = "Chưa tải được thời tiết, kiểm tra mạng rồi bấm Cập nhật (｡•́︿•̀｡)"
            if self._data:
                self._render()          # vẫn giữ số liệu lần trước, chỉ báo thêm ở dòng dưới
                self.lbl_wind.configure(text=f"{self.lbl_wind.cget('text')}\n{msg}")
            else:
                self.lbl_desc.configure(text=msg)
            self.refit()                # câu báo dài xuống dòng → giãn cửa sổ, không che nút Đóng

        self.app.weather_mgr.fetch_weather(callback=_on_fetched, dispatcher=lambda fn: self.after(0, fn),
                                           on_error=_on_error)
