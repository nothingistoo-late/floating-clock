"""
Profile Dialog — "Hồ sơ công sở": tổng kết đi làm (ngày công, tăng ca, lương, giờ đến / về, chuỗi tan làm
đúng giờ, giờ lướt web) + tường huy hiệu.

- Bản miễn phí: xem Tháng này; huy hiệu vẫn mở được (có bong bóng chúc mừng) nhưng tường huy hiệu bị khóa.
- Bản Pro: Năm nay / Tất cả, tường huy hiệu (bấm vào huy hiệu để xem cách mở), nút "Chép ảnh để khoe".
"""
import tkinter as tk
from datetime import date
from tkinter import messagebox

from app.core.app_usage import fmt_duration, fmt_money
from app.core.savings_goals import today_earned
from app.core.screen_privacy import copy_widget_to_clipboard
from app.core.work_calendar import fmt_minutes
from app.core.work_profile import BADGES, collect_stats, period_bounds, unlocked_badges
from app.messages import PROFILE_TEXTS
from app.ui import theme
from app.ui.dpi import px
from app.ui.widgets import RoundedButton, Segmented, ThemedDialog, ToggleSwitch, header, label

WRAP = 440
BADGE_COLS = 3
BADGE_W = (WRAP - 36 - 2 * 8) // BADGE_COLS
HIDDEN_MONEY = "••••••đ"


def _fmt_day(iso):
    try:
        return date.fromisoformat(iso).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return iso


class ProfileDialog(ThemedDialog):
    def __init__(self, app):
        super().__init__(app, PROFILE_TEXTS["title"], width=WRAP + 2 * ThemedDialog.PAD_X)
        self.app = app
        self.period = tk.StringVar(master=self, value="month")
        self._card_host = None
        self._card = None
        self._copy_btn = None
        self._badge_hint = None
        self.show()

    @property
    def is_pro(self):
        return self.app.license.is_pro

    # ---------------- Dựng nội dung ----------------
    def build(self, body):
        self._copy_btn = None
        header(body, PROFILE_TEXTS["header"], PROFILE_TEXTS["subtitle"], wrap=WRAP).pack(anchor="w", fill="x")

        top = tk.Frame(body, bg=self.p["surface"])
        top.pack(fill="x", pady=(12, 0))
        self._journal_var = tk.BooleanVar(master=self, value=self.app.journal.enabled)
        ToggleSwitch(top, PROFILE_TEXTS["journal_toggle"], variable=self._journal_var,
                     command=self._toggle_journal).pack(side="left")
        Segmented(top, PROFILE_TEXTS["periods"], self.period, command=self._on_period).pack(side="right")

        self._card_host = tk.Frame(body, bg=self.p["surface"])
        self._card_host.pack(fill="x", pady=(10, 0))
        self._render_card()

        foot = self.footer()
        RoundedButton(foot, PROFILE_TEXTS["close"], command=self.close, variant="secondary", height=38).pack(side="right")
        self._copy_btn = RoundedButton(foot, PROFILE_TEXTS["copy_card"], variant="primary", height=38,
                                       command=self._copy_card)
        self._copy_btn.pack(side="right", padx=(0, 8))
        self._copy_btn.set_enabled(self._card is not None)
        RoundedButton(foot, PROFILE_TEXTS["clear"], variant="ghost", height=38, command=self._clear).pack(side="left")

    def _render_card(self):
        for w in self._card_host.winfo_children():
            w.destroy()
        self._card = None
        p = self.p
        bg = p["surface2"]
        card = tk.Frame(self._card_host, bg=bg, padx=18, pady=14)
        card.pack(fill="x")

        kind = self.period.get()
        if kind != "month" and not self.is_pro:
            label(card, PROFILE_TEXTS["locked_period"], size=11, weight="bold", bg=bg, wraplength=WRAP - 36,
                  justify="left").pack(anchor="w")
            RoundedButton(card, PROFILE_TEXTS["unlock"], variant="primary", height=34, bg=bg,
                          command=lambda: self.app.open_pro_dialog(PROFILE_TEXTS["title"])).pack(anchor="w", pady=(10, 0))
            if self._copy_btn is not None:
                self._copy_btn.set_enabled(False)
            return
        self._card = card
        if self._copy_btn is not None:
            self._copy_btn.set_enabled(True)

        today = date.today()
        start, end = period_bounds(kind, today, self.app.journal.journal)
        stats = collect_stats(start, end, self.app.config, self.app.journal.journal, self.app.usage.store,
                              today_earned(self.app.view.salary), today)

        title = PROFILE_TEXTS["card_title"].format(period=PROFILE_TEXTS["period_names"][kind])
        label(card, title, size=9, weight="bold", color="accent", bg=bg).pack(anchor="w")

        grid = tk.Frame(card, bg=bg)
        grid.pack(fill="x", pady=(8, 0))
        grid.columnconfigure(1, weight=1)
        for r, (k, v, color) in enumerate(self._stat_rows(stats)):
            label(grid, k, size=10, color="text2", bg=bg).grid(row=r, column=0, sticky="w", pady=1)
            label(grid, v, size=10, weight="bold", color=color, bg=bg).grid(row=r, column=1, sticky="e", pady=1)

        jr = stats["journal"]
        if not (jr and jr["days"]):
            # Chưa có giờ đến / về: nhắc 1 dòng riêng (để trong ô giá trị thì bảng bị kéo giãn)
            label(card, PROFILE_TEXTS["no_journal"], size=9, color="text3", bg=bg, wraplength=WRAP - 36,
                  justify="left").pack(anchor="w", pady=(6, 0))
        self._render_badges(card)
        label(card, PROFILE_TEXTS["card_footer"], size=9, color="text3", bg=bg).pack(anchor="e", pady=(10, 0))

    def _stat_rows(self, s):
        """[(nhãn, giá trị, màu)] cho bảng số liệu."""
        sal = self.app.config.get("salary", {})
        rows = [(PROFILE_TEXTS["worked"], PROFILE_TEXTS["days_fmt"].format(n=s["worked"])
                 + (f"  ·  {PROFILE_TEXTS['off'].lower()} {s['off']}" if s["off"] else ""), "text")]
        if s["ot_minutes"]:
            ot = fmt_minutes(s["ot_minutes"])
            if sal.get("enabled", False) and not sal.get("hidden", False):
                ot += f"  ·  {fmt_money(s['ot_money'])}"
            rows.append((PROFILE_TEXTS["ot"], ot, "warn"))
        if sal.get("enabled", False):
            money = HIDDEN_MONEY if sal.get("hidden", False) else fmt_money(s["earned"])
            rows.append((PROFILE_TEXTS["earned"], money, "success"))
        jr = s["journal"]
        if jr and jr["days"]:
            judged = jr["on_time"] + jr["late"] + jr["early_leave"]
            rows.append((PROFILE_TEXTS["on_time"], PROFILE_TEXTS["on_time_fmt"].format(n=jr["on_time"], total=judged),
                         "text"))
            rows.append((PROFILE_TEXTS["streak"],
                         PROFILE_TEXTS["streak_value"].format(cur=s["streak"], best=s["best_streak"]), "accent"))
            rows.append((PROFILE_TEXTS["arrival"], f"{jr['avg_arrival']}  ·  {PROFILE_TEXTS['earliest'].lower()} "
                                                   f"{jr['earliest']}", "text"))
            rows.append((PROFILE_TEXTS["latest"], jr["latest"], "text"))
        if s["usage_total"]:
            rows.append((PROFILE_TEXTS["slack"], fmt_duration(s["usage_slack"]), "danger"))
        return rows

    def _render_badges(self, card):
        p = self.p
        bg = p["surface2"]
        have = unlocked_badges(self.app.config)
        total = len(BADGES)
        if not self.is_pro:
            row = tk.Frame(card, bg=theme.tint("accent", 0.12, on="surface2"), padx=10, pady=8)
            row.pack(fill="x", pady=(12, 0))
            lb_bg = row.cget("bg")
            label(row, PROFILE_TEXTS["badges_locked"].format(n=len(have), total=total), size=9, weight="bold",
                  bg=lb_bg, wraplength=WRAP - 170, justify="left").pack(side="left")
            RoundedButton(row, PROFILE_TEXTS["unlock"], variant="primary", height=28, font_size=9, bg=lb_bg,
                          command=lambda: self.app.open_pro_dialog(PROFILE_TEXTS["title"])).pack(side="right")
            return

        label(card, PROFILE_TEXTS["badges_title"].format(n=len(have), total=total), size=10, weight="bold",
              bg=bg).pack(anchor="w", pady=(12, 4))
        wall = tk.Frame(card, bg=bg)
        wall.pack(anchor="w")
        on_bg = theme.tint("accent", 0.16, on="surface2")
        off_bg = theme.tint("text3", 0.08, on="surface2")
        for i, (bid, name, how) in enumerate(BADGES):
            got = bid in have
            tile = tk.Frame(wall, bg=on_bg if got else off_bg, width=px(BADGE_W), height=px(26), cursor="hand2")
            tile.grid(row=i // BADGE_COLS, column=i % BADGE_COLS, padx=(0 if i % BADGE_COLS == 0 else 8, 0), pady=2)
            tile.pack_propagate(False)
            # Chưa mở: vẫn hiện tên (mờ) cho biết còn gì để săn — bấm vào xem cách mở
            lb = label(tile, name, size=9, weight="bold" if got else "normal",
                       color="accent" if got else "text3", bg=tile.cget("bg"))
            lb.pack(expand=True)
            hint = f"{name}: {how}" + (f"  ·  mở ngày {_fmt_day(have[bid])}" if got else "")
            for w in (tile, lb):
                w.bind("<Button-1>", lambda _e, h=hint: self._show_hint(h))
        self._badge_hint = label(card, PROFILE_TEXTS["badge_hint"], size=9, color="text3", bg=bg,
                                 wraplength=WRAP - 36, justify="left")
        self._badge_hint.pack(anchor="w", pady=(4, 0))

    def _show_hint(self, text):
        if self._badge_hint is not None and self._badge_hint.winfo_exists():
            self._badge_hint.configure(text=text, fg=self.p["text2"])

    # ---------------- Hành động ----------------
    def _on_period(self):
        self._render_card()
        self.refit()

    def _toggle_journal(self):
        self.app.journal.set_enabled(self._journal_var.get())
        self.app.save_config()

    def _copy_card(self):
        if not self.is_pro:
            self.app.open_pro_dialog(PROFILE_TEXTS["copy_card"])
            return
        if self._card is None:
            return
        ok = copy_widget_to_clipboard(self._card)
        self._copy_btn.set_text(PROFILE_TEXTS["copied_card"] if ok else PROFILE_TEXTS["copy_failed"])
        self.after(2500, lambda: self._copy_btn.winfo_exists() and self._copy_btn.set_text(PROFILE_TEXTS["copy_card"]))

    def _clear(self):
        if messagebox.askyesno(PROFILE_TEXTS["title"], PROFILE_TEXTS["clear_confirm"], parent=self):
            self.app.journal.clear_all()
            self._render_card()
            self.refit()
