"""
Goals Dialog — "Heo đất mục tiêu": danh sách mục tiêu + thanh tiến độ đầy dần theo lương, form thêm mục tiêu.

- Bản miễn phí: 1 mục tiêu (vẫn hiện trên đồng hồ).
- Bản Pro: tới 5 mục tiêu (đồng hồ xoay vòng), nút "Chép ảnh để khoe".
- Danh sách tự làm mới mỗi 3 giây (số tiền nhích theo lương); ô nhập nằm riêng nên gõ không bị mất chữ.
- Tổng % lương các mục tiêu đang chạy không quá 100%.
- "Sửa": đổi tên / số tiền cần / % lương / số đang có trong heo, bỏ heo thêm (thưởng...). Lúc sửa,
  danh sách chỉ hiện mục tiêu đang sửa cho hộp thoại gọn.
"""
import tkinter as tk
from datetime import date, datetime
from tkinter import messagebox

from app.core.app_usage import fmt_money
from app.core.savings_goals import (
    DEFAULT_PCT, get_goals, goals_settings, max_goals, new_goal, pct_in_use, pct_left, running_goals,
    save_goals, update_goal,
)
from app.core.screen_privacy import copy_widget_to_clipboard
from app.messages import GOALS_TEXTS
from app.ui import theme
from app.ui.dpi import px
from app.ui.widgets import (
    RoundedButton, ThemedDialog, ToggleSwitch, entry, header, label, money_entry, parse_thousands, spinbox,
)

WRAP = 460
BAR_H = 10
REFRESH_MS = 3000


def _fmt_day(iso):
    try:
        return date.fromisoformat(iso).strftime("%d/%m/%Y")
    except (TypeError, ValueError):
        return iso


class GoalsDialog(ThemedDialog):
    def __init__(self, app):
        super().__init__(app, GOALS_TEXTS["title"], width=WRAP + 2 * ThemedDialog.PAD_X)
        self.app = app
        self._list_host = None
        self._card = None
        self._copy_btn = None
        self._error = None
        self._refresh_job = None
        self._form_open = False   # đã có mục tiêu thì form thêm mới gập lại sau 1 nút cho gọn
        self._editing = None      # id mục tiêu đang sửa
        self._edit_prefill = None # số "đang có trong heo" điền sẵn lúc mở form sửa
        self._fields = []         # các ô nhập của form đang mở (giữ chữ khi đổi Sáng / Tối)
        self._total_lbl = None
        self.show()
        self._schedule_refresh()

    @property
    def is_pro(self):
        return self.app.license.is_pro

    def _salary_on(self):
        return bool(self.app.config.get("salary", {}).get("enabled", False))

    # ---------------- Giữ chữ đang gõ khi đổi Sáng / Tối ----------------
    def get_state(self):
        try:
            return [f.get() for f in self._fields]
        except (AttributeError, tk.TclError):
            return None

    def set_state(self, state):
        if not state:
            return
        try:
            for field, value in zip(self._fields, state):
                field.set_value(value)
        except (AttributeError, tk.TclError):
            pass

    # ---------------- Dựng nội dung ----------------
    def build(self, body):
        self._copy_btn = None
        header(body, GOALS_TEXTS["header"], GOALS_TEXTS["subtitle"], wrap=WRAP).pack(anchor="w", fill="x")

        if not self._salary_on():
            label(body, GOALS_TEXTS["need_salary"], size=10, color="text2", wraplength=WRAP,
                  justify="left").pack(anchor="w", pady=(14, 0))
            RoundedButton(body, GOALS_TEXTS["open_salary"], variant="primary", height=36,
                          command=self._open_salary).pack(anchor="w", pady=(10, 0))
            foot = self.footer()
            RoundedButton(foot, GOALS_TEXTS["close"], command=self.close, variant="secondary", height=38).pack(side="right")
            return

        top = tk.Frame(body, bg=self.p["surface"])
        top.pack(fill="x", pady=(12, 0))
        self._show_var = tk.BooleanVar(master=self, value=goals_settings(self.app.config).get("show_on_clock", True))
        ToggleSwitch(top, GOALS_TEXTS["show_on_clock"], variable=self._show_var, command=self._toggle_show).pack(side="left")
        self._total_lbl = label(top, "", size=9, color="text3")
        self._total_lbl.pack(side="right")
        self._update_total()

        self._list_host = tk.Frame(body, bg=self.p["surface"])
        self._list_host.pack(fill="x", pady=(10, 0))
        self._render_list()

        self._form_host = tk.Frame(body, bg=self.p["surface"])
        self._form_host.pack(fill="x", pady=(12, 0))
        self._render_form()

        foot = self.footer()
        RoundedButton(foot, GOALS_TEXTS["close"], command=self.close, variant="secondary", height=38).pack(side="right")
        self._copy_btn = RoundedButton(foot, GOALS_TEXTS["copy_card"], variant="primary", height=38,
                                       command=self._copy_card)
        self._copy_btn.pack(side="right", padx=(0, 8))
        self._copy_btn.set_enabled(bool(get_goals(self.app.config)))

    def _render_list(self):
        """Thẻ danh sách mục tiêu (vùng được chép thành ảnh)."""
        for w in self._list_host.winfo_children():
            w.destroy()
        p = self.p
        bg = p["surface2"]
        goals = get_goals(self.app.config)
        card = tk.Frame(self._list_host, bg=bg, padx=18, pady=12)
        card.pack(fill="x")
        self._card = card
        label(card, GOALS_TEXTS["title"], size=9, weight="bold", color="accent", bg=bg).pack(anchor="w")
        if not goals:
            label(card, GOALS_TEXTS["empty"], size=10, color="text2", bg=bg, wraplength=WRAP - 36,
                  justify="left").pack(anchor="w", pady=(6, 0))
            return

        running = {g["id"] for g in running_goals(goals, self.is_pro)}
        now = datetime.now()
        if self._editing is not None:
            goals = [g for g in goals if g["id"] == self._editing]
        for i, g in enumerate(goals):
            # Mục tiêu đang chạy vượt giới hạn (vd: gỡ key Pro) → vẫn giữ nhưng tạm không tính
            locked = not g["done"] and g["id"] not in running
            prog = self.app.background.progress_of(g, now)
            pct = 100 if g["done"] else int(prog["fraction"] * 100)
            row = tk.Frame(card, bg=bg)
            row.pack(fill="x", pady=(8 if i else 6, 0))
            top = tk.Frame(row, bg=bg)
            top.pack(fill="x")
            label(top, g["name"], size=11, weight="bold", bg=bg, color="text3" if locked else "text").pack(side="left")
            if self._editing is None:
                RoundedButton(top, GOALS_TEXTS["remove"], variant="ghost", height=24, font_size=9, bg=bg,
                              command=lambda gid=g["id"], n=g["name"]: self._remove(gid, n)).pack(side="right")
                if not g["done"] and not locked:
                    RoundedButton(top, GOALS_TEXTS["edit"], variant="ghost", height=24, font_size=9, bg=bg,
                                  command=lambda gid=g["id"]: self._open_edit(gid)).pack(side="right")
            label(top, f"{pct}%", size=11, weight="bold", bg=bg,
                  color="success" if g["done"] else "accent").pack(side="right", padx=(0, 8))

            w, bar_h = px(WRAP - 36), px(BAR_H)
            bar = tk.Canvas(row, height=bar_h, width=w, bg=bg, highlightthickness=0, bd=0)
            bar.pack(fill="x", pady=(3, 0))
            r = bar_h // 2
            bar.create_line(r, r, w - r, r, width=bar_h, capstyle="round", fill=p["border"])
            if pct > 0:
                bar.create_line(r, r, max(r + 0.5, r + (w - 2 * r) * pct / 100.0), r, width=bar_h, capstyle="round",
                                fill=p["success" if g["done"] else "accent"])

            amount = g["price"] if g["done"] else prog["amount"]
            parts = [GOALS_TEXTS["amount_line"].format(amount=fmt_money(amount), price=fmt_money(g["price"]))]
            if g["done"]:
                parts.append(GOALS_TEXTS["done_line"].format(day=_fmt_day(g["done"])))
            elif locked:
                parts.append(GOALS_TEXTS["limit_free"])
            else:
                parts.append(f"{g['pct']}% lương")
                eta = prog["eta"]
                if eta is None:
                    parts.append(GOALS_TEXTS["eta_unknown"])
                elif eta > 0:
                    parts.append(GOALS_TEXTS["eta"].format(days=eta))
            label(row, "  ·  ".join(parts), size=9, color="text2", bg=bg, wraplength=WRAP - 36,
                  justify="left").pack(anchor="w", pady=(2, 0))
        label(card, GOALS_TEXTS["card_footer"], size=9, color="text3", bg=bg).pack(anchor="e", pady=(8, 0))

    def _render_form(self):
        for w in self._form_host.winfo_children():
            w.destroy()
        self._name_in = self._price_in = self._pct_in = self._saved_in = self._extra_in = None
        self._fields = []
        self._error = None
        if self._editing is not None:
            self._render_edit_form()
            return
        limit = max_goals(self.is_pro)
        if self._active_count() >= limit:
            if not self.is_pro:
                row = tk.Frame(self._form_host, bg=theme.tint("accent", 0.12), padx=12, pady=8)
                row.pack(fill="x")
                lb_bg = row.cget("bg")
                label(row, GOALS_TEXTS["limit_free"], size=9, weight="bold", bg=lb_bg, wraplength=WRAP - 150,
                      justify="left").pack(side="left")
                RoundedButton(row, GOALS_TEXTS["unlock"], variant="primary", height=28, font_size=9, bg=lb_bg,
                              command=lambda: self.app.open_pro_dialog(GOALS_TEXTS["title"])).pack(side="right")
            else:
                label(self._form_host, GOALS_TEXTS["limit_pro"].format(n=limit), size=9,
                      color="text3").pack(anchor="w")
            return

        left = pct_left(get_goals(self.app.config), self.is_pro)
        if left <= 0:
            label(self._form_host, GOALS_TEXTS["total_full"], size=9, color="text3", wraplength=WRAP,
                  justify="left").pack(anchor="w")
            return
        if get_goals(self.app.config) and not self._form_open:
            RoundedButton(self._form_host, GOALS_TEXTS["add_open"], variant="secondary", height=34,
                          command=self._open_form).pack(anchor="w")
            return

        label(self._form_host, GOALS_TEXTS["add_title"], size=11, weight="bold").pack(anchor="w")
        grid = tk.Frame(self._form_host, bg=self.p["surface"])
        grid.pack(fill="x", pady=(6, 0))
        grid.columnconfigure(1, weight=1)
        label(grid, GOALS_TEXTS["name"], size=9, color="text3").grid(row=0, column=0, sticky="w", pady=3)
        self._name_in = entry(grid, width=22)
        self._name_in.grid(row=0, column=1, sticky="we", padx=(10, 0), pady=3)
        label(grid, GOALS_TEXTS["price"], size=9, color="text3").grid(row=1, column=0, sticky="w", pady=3)
        price_row = tk.Frame(grid, bg=self.p["surface"])
        price_row.grid(row=1, column=1, sticky="we", padx=(10, 0), pady=3)
        self._price_in = money_entry(price_row, width=12)
        self._price_in.pack(side="left")
        label(price_row, "đ", size=10, color="text2").pack(side="left", padx=(4, 14))
        label(price_row, GOALS_TEXTS["saved"], size=9, color="text3").pack(side="left")
        self._saved_in = money_entry(price_row, width=10)
        self._saved_in.pack(side="left", padx=(8, 0))
        label(grid, GOALS_TEXTS["pct"], size=9, color="text3").grid(row=2, column=0, sticky="w", pady=3)
        pct_row = tk.Frame(grid, bg=self.p["surface"])
        pct_row.grid(row=2, column=1, sticky="w", padx=(10, 0), pady=3)
        self._pct_in = spinbox(pct_row, 1, left, width=4, value=min(DEFAULT_PCT, left), increment=5)
        self._pct_in.pack(side="left")
        label(pct_row, GOALS_TEXTS["pct_suffix"], size=10, color="text2").pack(side="left", padx=(6, 0))
        if left < 100:
            label(pct_row, GOALS_TEXTS["pct_left"].format(left=left), size=9,
                  color="text3").pack(side="left", padx=(6, 0))
        self._fields = [self._name_in, self._price_in, self._saved_in, self._pct_in]

        self._error = label(self._form_host, "", size=9, color="danger", wraplength=WRAP, justify="left")
        self._error.pack(anchor="w", pady=(4, 0))
        RoundedButton(self._form_host, GOALS_TEXTS["add"], variant="primary", height=36,
                      command=self._add).pack(anchor="w", pady=(2, 0))

    def _render_edit_form(self):
        g = self._goal(self._editing)
        if g is None:
            self._editing = None
            self._render_form()
            return
        left = pct_left(get_goals(self.app.config), self.is_pro, exclude_id=g["id"])
        label(self._form_host, GOALS_TEXTS["edit_title"].format(name=g["name"]), size=11,
              weight="bold").pack(anchor="w")
        grid = tk.Frame(self._form_host, bg=self.p["surface"])
        grid.pack(fill="x", pady=(6, 0))
        grid.columnconfigure(1, weight=1)

        def row_label(r, key):
            label(grid, GOALS_TEXTS[key], size=9, color="text3").grid(row=r, column=0, sticky="w", pady=3)

        def money_row(r, key, value):
            row_label(r, key)
            row = tk.Frame(grid, bg=self.p["surface"])
            row.grid(row=r, column=1, sticky="we", padx=(10, 0), pady=3)
            field = money_entry(row, width=12, value=value)
            field.pack(side="left")
            label(row, "đ", size=10, color="text2").pack(side="left", padx=(4, 0))
            return field, row

        row_label(0, "name")
        self._name_in = entry(grid, width=22)
        self._name_in.set_value(g["name"])
        self._name_in.grid(row=0, column=1, sticky="we", padx=(10, 0), pady=3)
        self._price_in, _row = money_row(1, "price", g["price"])
        self._saved_in, _row = money_row(2, "in_heo", self._edit_prefill or 0)
        self._extra_in, extra_row = money_row(3, "extra", None)
        label(extra_row, GOALS_TEXTS["extra_hint"], size=9, color="text3").pack(side="left", padx=(8, 0))
        row_label(4, "pct")
        pct_row = tk.Frame(grid, bg=self.p["surface"])
        pct_row.grid(row=4, column=1, sticky="w", padx=(10, 0), pady=3)
        top = max(left, g["pct"])   # dữ liệu cũ đã quá 100% vẫn giữ được % đang có
        self._pct_in = spinbox(pct_row, 1, max(1, top), width=4, value=g["pct"], increment=5)
        self._pct_in.pack(side="left")
        label(pct_row, GOALS_TEXTS["pct_suffix"], size=10, color="text2").pack(side="left", padx=(6, 0))
        label(pct_row, GOALS_TEXTS["pct_max"].format(left=top), size=9,
              color="text3").pack(side="left", padx=(6, 0))
        self._fields = [self._name_in, self._price_in, self._saved_in, self._extra_in, self._pct_in]

        label(self._form_host, GOALS_TEXTS["edit_note"], size=9, color="text3", wraplength=WRAP,
              justify="left").pack(anchor="w", pady=(4, 0))
        self._error = label(self._form_host, "", size=9, color="danger", wraplength=WRAP, justify="left")
        self._error.pack(anchor="w", pady=(2, 0))
        btns = tk.Frame(self._form_host, bg=self.p["surface"])
        btns.pack(anchor="w", pady=(2, 0))
        RoundedButton(btns, GOALS_TEXTS["save"], variant="primary", height=36,
                      command=self._save_edit).pack(side="left")
        RoundedButton(btns, GOALS_TEXTS["cancel"], variant="secondary", height=36,
                      command=self._close_edit).pack(side="left", padx=(8, 0))

    def _open_form(self):
        self._form_open = True
        self._render_form()
        self.refit()
        if self._name_in is not None:
            self._name_in.focus_set()

    def _goal(self, gid):
        return next((g for g in get_goals(self.app.config) if g["id"] == gid), None)

    def _update_total(self):
        if self._total_lbl is None or not self._total_lbl.winfo_exists():
            return
        goals = get_goals(self.app.config)
        used = pct_in_use(goals, self.is_pro)
        text = GOALS_TEXTS["total_pct"].format(pct=used) if running_goals(goals, self.is_pro) else ""
        self._total_lbl.configure(text=text)

    def _read_pct(self, goals, exclude_id=None, keep=None):
        """Đọc ô % → (pct, None) hoặc (None, câu báo lỗi) nếu vượt tổng 100%."""
        try:
            pct = max(1, min(100, int(float(self._pct_in.get()))))
        except (TypeError, ValueError):
            pct = keep or DEFAULT_PCT
        left = pct_left(goals, self.is_pro, exclude_id)
        if pct > left and pct != keep:
            used = pct_in_use(goals, self.is_pro, exclude_id)
            return None, GOALS_TEXTS["err_pct"].format(used=used, left=left)
        return pct, None

    def _read_name_price(self):
        """→ (tên, giá) hoặc None (đã hiện lỗi)."""
        name = (self._name_in.get() or "").strip()
        if not name:
            self._show_error(GOALS_TEXTS["err_name"])
            return None
        try:
            price = parse_thousands(self._price_in.get())
        except ValueError:
            price = 0
        if price <= 0:
            self._show_error(GOALS_TEXTS["err_price"])
            return None
        return name, price

    @staticmethod
    def _money_or(field, default):
        try:
            return parse_thousands(field.get())
        except ValueError:
            return default

    def _active_count(self):
        """Số mục tiêu chưa đầy heo — giới hạn 1 / 5 chỉ tính các mục tiêu này."""
        return sum(1 for g in get_goals(self.app.config) if not g["done"])

    # ---------------- Hành động ----------------
    def _add(self):
        got = self._read_name_price()
        if got is None:
            return
        name, price = got
        saved = self._money_or(self._saved_in, 0)
        goals = get_goals(self.app.config)
        if self._active_count() >= max_goals(self.is_pro):
            return
        pct, err = self._read_pct(goals)
        if err:
            self._show_error(err)
            return
        # Lương hôm nay đã chạy trước lúc đặt mục tiêu thì không tính vào heo
        offset = self.app.background.goal_progress.today_take_home(date.today(), self.app.view.salary)
        try:
            goals.append(new_goal(name, price, pct, saved, offset=offset))
        except ValueError as e:
            self._show_error(str(e))
            return
        save_goals(self.app.config, goals)
        self.app.save_config()
        self._form_open = False
        self._after_change()

    def _open_edit(self, gid):
        g = self._goal(gid)
        if g is None:
            return
        self._editing = gid
        self._edit_prefill = int(round(self.app.background.progress_of(g)["amount"]))
        self._form_open = False
        self._after_change()
        if self._name_in is not None:
            self._name_in.focus_set()

    def _close_edit(self):
        self._editing = None
        self._edit_prefill = None
        self._after_change()

    def _save_edit(self):
        goals = get_goals(self.app.config)
        g = next((x for x in goals if x["id"] == self._editing), None)
        if g is None:
            self._close_edit()
            return
        got = self._read_name_price()
        if got is None:
            return
        name, price = got
        pct, err = self._read_pct(goals, exclude_id=g["id"], keep=g["pct"])
        if err:
            self._show_error(err)
            return
        in_heo = self._money_or(self._saved_in, 0)
        if int(in_heo) == self._edit_prefill:
            in_heo = None   # không sửa ô này → giữ đúng số đang chạy tới lúc bấm Lưu
        extra = self._money_or(self._extra_in, 0)
        now = datetime.now()
        info = self.app.view.salary
        current = self.app.background.progress_of(g, now)["amount"]
        offset = self.app.background.goal_progress.today_take_home(now.date(), info)
        try:
            new = update_goal(g, name, price, pct, current, in_heo, extra, now.date(), offset)
        except ValueError as e:
            self._show_error(str(e))
            return
        save_goals(self.app.config, [new if x["id"] == g["id"] else x for x in goals])
        self.app.save_config()
        self._close_edit()

    def _remove(self, gid, name):
        if not messagebox.askyesno(GOALS_TEXTS["title"], GOALS_TEXTS["remove_confirm"].format(name=name), parent=self):
            return
        save_goals(self.app.config, [g for g in get_goals(self.app.config) if g["id"] != gid])
        self.app.save_config()
        self._after_change()

    def _after_change(self):
        self.app.background.goal_progress.invalidate()
        self._render_list()
        self._render_form()
        self._update_total()
        if self._copy_btn is not None:
            self._copy_btn.set_enabled(bool(get_goals(self.app.config)))
        self.refit()

    def _show_error(self, text):
        if self._error is not None:
            self._error.configure(text=text)
            self.refit()

    def _toggle_show(self):
        goals_settings(self.app.config)["show_on_clock"] = bool(self._show_var.get())
        self.app.save_config()

    def _open_salary(self):
        self.close()
        self.app.open_control_center("salary")

    def _copy_card(self):
        if not self.is_pro:
            self.app.open_pro_dialog(GOALS_TEXTS["copy_card"])
            return
        if self._card is None:
            return
        ok = copy_widget_to_clipboard(self._card)
        self._copy_btn.set_text(GOALS_TEXTS["copied_card"] if ok else GOALS_TEXTS["copy_failed"])
        self.after(2500, lambda: self._copy_btn.winfo_exists() and self._copy_btn.set_text(GOALS_TEXTS["copy_card"]))

    def _schedule_refresh(self):
        def _tick():
            try:
                if not self.winfo_exists():
                    return
                if self._list_host is not None and self._list_host.winfo_exists():
                    self._render_list()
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
