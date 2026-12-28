"""
Usage Report Dialog — "Lương của tôi đi đâu?": thời gian dùng từng app / trang web trong giờ làm, quy ra tiền.

- Bản miễn phí: xem Hôm nay, có tổng tiền & thời lượng từng dòng nhưng TÊN app bị che (thấy mà muốn (¬‿¬)).
- Bản Pro: hiện tên, xem 7 ngày / tháng này, nút "Chép ảnh để khoe" (chụp thẻ kết quả vào clipboard).
- Tự làm mới mỗi 5 giây khi đang mở.
"""
import tkinter as tk
from datetime import date, datetime
from tkinter import messagebox

from app.core.app_usage import (
    CAT_CHAT, CAT_FUN, CAT_NEWS, CAT_SHOP, CAT_WORK, fmt_duration, fmt_money, money_for, period_range, top_slack,
)
from app.core.logger import log_exception_throttled
from app.core.screen_privacy import copy_widget_to_clipboard
from app.messages import USAGE_TEXTS
from app.ui import theme
from app.ui.dpi import px
from app.ui.widgets import RoundedButton, Segmented, ThemedDialog, ToggleSwitch, Tooltip, header, label

WRAP = 420
MAX_ROWS = 8
BAR_W = 120
MASK = "▒▒▒▒▒▒▒"
REFRESH_MS = 5000
TIP_MAX_ROWS = 15   # tooltip dòng "Khác" liệt kê tối đa bấy nhiêu mục

CAT_COLORS = {CAT_WORK: "accent", CAT_CHAT: "extra", CAT_FUN: "danger", CAT_SHOP: "warn", CAT_NEWS: "warn"}


class UsageReportDialog(ThemedDialog):
    def __init__(self, app):
        super().__init__(app, USAGE_TEXTS["title"], width=480)
        self.app = app
        self.tracker = app.usage
        self.period = tk.StringVar(master=self, value="today")
        self._card_host = None
        self._card = None
        self._copy_btn = None
        self._card_ready = False
        self._status = None
        self._refresh_job = None
        self._other_tip = None
        self.show()
        self._schedule_refresh()

    @property
    def is_pro(self):
        return self.app.license.is_pro

    # ---------------- Dựng nội dung ----------------
    def build(self, body):
        self._copy_btn = None   # dựng lại (đổi Sáng / Tối) → nút cũ đã bị hủy
        header(body, USAGE_TEXTS["header"], USAGE_TEXTS["subtitle"], wrap=WRAP).pack(anchor="w", fill="x")

        top = tk.Frame(body, bg=self.p["surface"])
        top.pack(fill="x", pady=(14, 0))
        self._enabled_var = tk.BooleanVar(master=self, value=self.tracker.enabled)
        ToggleSwitch(top, USAGE_TEXTS["enable"], variable=self._enabled_var, command=self._toggle_enabled).pack(side="left")
        Segmented(top, USAGE_TEXTS["periods"], self.period, command=self._on_period).pack(side="right")
        self._slack_alert_var = tk.BooleanVar(master=self, value=self.tracker.slack_alert_enabled)
        ToggleSwitch(body, USAGE_TEXTS["slack_alert_toggle"].format(min=self.tracker.slack_alert_minutes()),
                     variable=self._slack_alert_var, command=self._toggle_slack_alert, font_size=9,
                     text_color="text2").pack(anchor="w", pady=(6, 0))

        self._status = label(body, "", size=9, color="text3", wraplength=WRAP, justify="left")
        self._status.pack(anchor="w", pady=(8, 0))

        self._card_host = tk.Frame(body, bg=self.p["surface"])
        self._card_host.pack(fill="x", pady=(10, 0))
        self._render_card()

        foot = self.footer()
        RoundedButton(foot, USAGE_TEXTS["close"], command=self.close, variant="secondary", height=38).pack(side="right")
        self._copy_btn = RoundedButton(foot, USAGE_TEXTS["copy_card"], variant="primary", height=38, command=self._copy_card)
        self._copy_btn.pack(side="right", padx=(0, 8))
        self._copy_btn.set_enabled(self._card_ready)
        RoundedButton(foot, USAGE_TEXTS["clear"], variant="ghost", height=38, command=self._clear).pack(side="left")

    def _salary_minute_rate(self):
        if not self.app.config.get("salary", {}).get("enabled", False):
            return None
        rate = self.app.view.salary.get("minute_rate")
        return rate if rate and rate > 0 else None

    def _update_status(self):
        wd = self.app.config.get("work_departure", {})
        try:
            dep, _ = self.app.get_today_departure_info(datetime.now())
        except Exception:
            dep = wd.get("mon_fri_time", "17:45")
        hours = USAGE_TEXTS["only_work_hours"].format(start=wd.get("start_time", "08:30"), end=str(dep)[:5])
        if not self.tracker.enabled:
            now_txt = ""
        elif self.tracker.current:
            label_txt = self.tracker.current[0] if self.is_pro else MASK
            now_txt = USAGE_TEXTS["now_using"].format(label=label_txt) + "  ·  "
        else:
            now_txt = USAGE_TEXTS["now_paused"] + "  ·  "
        self._status.configure(text=now_txt + hours)

    def _render_card(self):
        """Dựng lại thẻ kết quả (vùng được chép thành ảnh)."""
        for w in self._card_host.winfo_children():
            w.destroy()
        self._update_status()
        p = self.p
        bg = p["surface2"]
        card = tk.Frame(self._card_host, bg=bg, padx=18, pady=14)
        card.pack(fill="x")
        self._card = card

        kind = self.period.get()
        if kind != "today" and not self.is_pro:
            self._render_locked(card, USAGE_TEXTS["locked_period"])
            return

        start, end = period_range(kind, date.today())
        rows = self.tracker.store.summarize(start, end)
        total = sum(sec for _, _, sec in rows)
        rate = self._salary_minute_rate()
        period_name = USAGE_TEXTS["period_names"][kind]

        label(card, USAGE_TEXTS["title"], size=9, weight="bold", color="accent", bg=bg).pack(anchor="w")
        if not rows:
            msg = USAGE_TEXTS["no_data"] if self.tracker.enabled else USAGE_TEXTS["intro_off"]
            label(card, msg, size=10, color="text2", bg=bg, wraplength=WRAP - 36, justify="left").pack(anchor="w", pady=(6, 0))
            if not self.tracker.enabled:
                RoundedButton(card, USAGE_TEXTS["enable"], variant="primary", height=34, bg=bg,
                              command=lambda: self._set_enabled(True)).pack(anchor="w", pady=(10, 0))
            self._set_card_ready(False)
            return

        if rate:
            head = USAGE_TEXTS["paid_head_money"].format(period=period_name, money=fmt_money(money_for(total, rate)))
        else:
            head = USAGE_TEXTS["paid_head_time"].format(period=period_name, time=fmt_duration(total))
        label(card, head, size=13, weight="bold", kind="display", bg=bg, wraplength=WRAP - 36,
              justify="left").pack(anchor="w", pady=(2, 10))

        grid = tk.Frame(card, bg=bg)
        grid.pack(fill="x")
        grid.columnconfigure(0, weight=1)
        shown = rows[:MAX_ROWS]
        rest = rows[MAX_ROWS:]
        if rest:
            shown = shown + [(None, "other", sum(r[2] for r in rest))]   # None = dòng gộp "Khác"
        self._other_tip = None
        top_sec = max(r[2] for r in shown) or 1
        for r, (name, cat, sec) in enumerate(shown):
            if name is None:
                name_lbl = label(grid, USAGE_TEXTS["other_row"].format(n=len(rest)), size=10, weight="bold",
                                 bg=bg, cursor="question_arrow")
                self._other_tip = self._attach_other_tip(name_lbl, rest, rate)
            else:
                name_lbl = label(grid, name if self.is_pro else MASK, size=10, weight="bold", bg=bg)
            name_lbl.grid(row=r, column=0, sticky="w", pady=3)
            bar_w, bar_top, bar_bottom = px(BAR_W), px(2), px(8)
            bar = tk.Canvas(grid, width=bar_w, height=px(10), bg=bg, highlightthickness=0, bd=0)
            bar.grid(row=r, column=1, padx=(8, 10))
            bar.create_rectangle(0, bar_top, bar_w, bar_bottom, fill=p["border"], outline="")
            fill_w = max(px(3), int(bar_w * sec / top_sec))
            bar.create_rectangle(0, bar_top, fill_w, bar_bottom, fill=p[CAT_COLORS.get(cat, "text3")], outline="")
            value = fmt_duration(sec)
            if rate:
                value += f"   {fmt_money(money_for(sec, rate))}"
            label(grid, value, size=10, color="text2", bg=bg).grid(row=r, column=2, sticky="e", pady=3)

        slack = top_slack(rows)
        if slack:
            slack_name = slack[0] if self.is_pro else MASK
            if rate:
                punch = USAGE_TEXTS["punch_slack"].format(period=period_name, money=fmt_money(money_for(slack[1], rate)),
                                                          label=slack_name)
            else:
                punch = USAGE_TEXTS["punch_slack_time"].format(period=period_name, label=slack_name,
                                                               time=fmt_duration(slack[1]))
        else:
            punch = USAGE_TEXTS["punch_clean"]
        label(card, punch, size=11, weight="bold", color="danger" if slack else "success", bg=bg,
              wraplength=WRAP - 36, justify="left").pack(anchor="w", pady=(12, 0))
        if not rate:
            label(card, USAGE_TEXTS["no_salary"], size=9, color="text3", bg=bg).pack(anchor="w", pady=(6, 0))
        label(card, USAGE_TEXTS["card_footer"], size=9, color="text3", bg=bg).pack(anchor="e", pady=(10, 0))

        if not self.is_pro:
            self._render_lock_bar(card)
        self._set_card_ready(True)

    def _attach_other_tip(self, widget, rest, rate):
        """Rê chuột vào dòng "Khác" → hiện danh sách app / trang web đã gộp vào (bản miễn phí: che tên)."""
        rows = []
        for name, _cat, sec in rest[:TIP_MAX_ROWS]:
            value = fmt_duration(sec)
            if rate:
                value += f"   {fmt_money(money_for(sec, rate))}"
            rows.append((name if self.is_pro else MASK, value))
        if len(rest) > TIP_MAX_ROWS:
            rows.append((USAGE_TEXTS["other_tip_more"].format(n=len(rest) - TIP_MAX_ROWS), ""))
        if not self.is_pro:
            rows.append((USAGE_TEXTS["other_tip_locked"], ""))
        return Tooltip(widget, rows, title=USAGE_TEXTS["other_tip_title"].format(n=len(rest)),
                       on_show=self._protect_popup)

    def _protect_popup(self, win):
        """Khung nổi cũng tàng hình khi chia sẻ màn hình (nếu đang bật chế độ đó)."""
        apply = getattr(self.app, "apply_capture_privacy", None)
        if apply is not None:
            try:
                apply(win)
            except Exception:
                log_exception_throttled(source="TooltipPrivacy")

    def _render_locked(self, card, text):
        bg = self.p["surface2"]
        label(card, text, size=11, weight="bold", bg=bg, wraplength=WRAP - 36, justify="left").pack(anchor="w")
        RoundedButton(card, USAGE_TEXTS["unlock"], variant="primary", height=34, bg=bg,
                      command=lambda: self.app.open_pro_dialog(USAGE_TEXTS["title"])).pack(anchor="w", pady=(10, 0))
        self._set_card_ready(False)

    def _set_card_ready(self, ready):
        self._card_ready = ready
        if self._copy_btn is not None:
            self._copy_btn.set_enabled(ready)

    def _render_lock_bar(self, card):
        row = tk.Frame(card, bg=theme.tint("accent", 0.12, on="surface2"), padx=10, pady=8)
        row.pack(fill="x", pady=(10, 0))
        lb_bg = row.cget("bg")
        label(row, USAGE_TEXTS["locked_rows"], size=9, weight="bold", bg=lb_bg).pack(side="left")
        RoundedButton(row, USAGE_TEXTS["unlock"], variant="primary", height=28, font_size=9, bg=lb_bg,
                      command=lambda: self.app.open_pro_dialog(USAGE_TEXTS["title"])).pack(side="right")

    # ---------------- Hành động ----------------
    def _on_period(self):
        self._render_card()
        self.refit()

    def _toggle_enabled(self):
        self._set_enabled(self._enabled_var.get())

    def _toggle_slack_alert(self):
        self.tracker.set_slack_alert(self._slack_alert_var.get())
        self.app.save_config()

    def _set_enabled(self, value):
        self.tracker.set_enabled(value)
        self.app.save_config()
        if self._enabled_var.get() != value:
            self._enabled_var.set(value)
        self._render_card()
        self.refit()

    def _copy_card(self):
        if not self.is_pro:
            self.app.open_pro_dialog(USAGE_TEXTS["copy_card"])
            return
        if self._card is None:
            return
        ok = copy_widget_to_clipboard(self._card)
        self._copy_btn.set_text(USAGE_TEXTS["copied_card"] if ok else USAGE_TEXTS["copy_failed"])
        self.after(2500, lambda: self._copy_btn.winfo_exists() and self._copy_btn.set_text(USAGE_TEXTS["copy_card"]))

    def _clear(self):
        if messagebox.askyesno(USAGE_TEXTS["title"], USAGE_TEXTS["clear_confirm"], parent=self):
            self.tracker.clear_all()
            self._render_card()
            self.refit()

    def _schedule_refresh(self):
        def _tick():
            try:
                if not self.winfo_exists():
                    return
                # Đang rê chuột xem tooltip "Khác" → hoãn làm mới để khung không bị chớp mất
                if not (self._other_tip and self._other_tip.visible):
                    self._render_card()
                    self.refit()
            except tk.TclError:
                return
            self._refresh_job = self.after(REFRESH_MS, _tick)
        self._refresh_job = self.after(REFRESH_MS, _tick)

    def close(self):
        if self._refresh_job:
            try:
                self.after_cancel(self._refresh_job)
            except Exception:
                pass
        super().close()
