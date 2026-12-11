"""
Context Menu Builder for Top Floating Clock
Menu chuột phải gọn, phần chi tiết nằm trong menu con: Chế độ · Tiện ích · Hiển thị · Hệ thống.
Nhóm "Floating Clock Pro" (các tính năng Pro) đặt riêng giữa menu, tiêu đề đậm màu nhấn cho dễ thấy.
Màu & font theo giao diện Sáng / Tối, không dùng emoji; mục bật/tắt dùng ô tick của menu.
"""
from datetime import date, datetime
import tkinter as tk

from app.core.app_usage import fmt_duration, fmt_money, money_for, slack_seconds
from app.core.autostart import is_start_with_windows
from app.core.packaging import is_msix_packaged
from app.core.work_profile import BADGES, unlocked_badges
from app.messages import CAPTURE_TEXTS, GOALS_TEXTS, HELP_TEXTS, PRO_TEXTS, PROFILE_TEXTS, STORE_TEXTS, USAGE_TEXTS
from app.core.salary_calculator import get_payday_countdown_info
from app.ui import theme
from app.ui.youtube_overlay import HOVER_DELAY_PRESETS, LOOP_LABELS, OPACITY_PRESETS, SIZE_PRESETS

# Màu số giờ cố định (rỗng = theo màu chữ của giao diện)
CLOCK_COLORS = [
    ("Xanh dương", "#3B6FE0"),
    ("Xanh lá", "#1E9E6A"),
    ("Xanh ngọc", "#0E9AA7"),
    ("Cam", "#D9692B"),
    ("Hồng", "#D6457A"),
    ("Tím", "#7A5AF8"),
]


class ContextMenuBuilder:
    @staticmethod
    def build(app, parent=None):
        target = parent or app.root
        p = theme.palette()
        style = dict(
            tearoff=0, bg=p["surface"], fg=p["text"],
            activebackground=theme.tint("accent", 0.16), activeforeground=p["text"],
            disabledforeground=p["text3"], selectcolor=p["accent"],
            font=theme.font(target, 10), relief="flat", bd=0, activeborderwidth=0,
        )
        keep = []  # giữ tham chiếu BooleanVar / StringVar để ô tick hiện đúng

        def submenu(parent_menu):
            return tk.Menu(parent_menu, **style)

        def check(m, label, value, command, accel=None):
            var = tk.BooleanVar(value=bool(value))
            keep.append(var)
            m.add_checkbutton(label=label, variable=var, command=command, accelerator=accel or "")

        def radio(m, label, var, value, command):
            m.add_radiobutton(label=label, variable=var, value=value, command=command)

        menu = tk.Menu(target, **style)
        menu._vars = keep

        # ---------- Mở nhanh ----------
        menu.add_command(label="Bảng điều khiển...", font=theme.font(target, 10, "bold"), command=app.open_control_center)
        menu.add_separator()

        now = datetime.now()
        today_dep, today_tag = app.get_today_departure_info(now)
        menu.add_command(label=f"Đếm ngược tan làm  ·  {today_tag} {today_dep[:5]}", command=app.activate_today_departure)

        p_days, p_date = get_payday_countdown_info(now, app.config.get("payday_day", 5))
        pay_txt = "Hôm nay nhận lương" if p_days == 0 else f"Còn {p_days} ngày nhận lương  ·  {p_date[:5]}"
        menu.add_command(label=pay_txt, command=lambda: app.open_control_center(initial_tab=1))

        if app.config.get("salary", {}).get("enabled", False):
            menu.add_command(label="Thống kê lương...", command=app.open_salary_stats_dialog)
            menu.add_command(label="Lịch đi làm & ngày nghỉ...", command=app.open_work_calendar_dialog)
            menu.add_command(label="Xuất phiếu lương kỳ này...", command=app.export_payslip)

        menu.add_command(label="Việc quan trọng hôm nay...", accelerator="T", command=app.open_quick_task_dialog)

        w_data = app.weather_mgr.current_data
        w_city = app.config.get("weather", {}).get("city_name", "")
        if w_data and "temp" in w_data:
            try:
                w_label = f"Thời tiết  ·  {w_city} {float(w_data.get('temp', 0)):.0f}°C, {w_data.get('desc', '')}"
            except (TypeError, ValueError):
                w_label = f"Thời tiết  ·  {w_city}"
        else:
            w_label = "Thời tiết..."
        menu.add_command(label=w_label, accelerator="W", command=app.open_weather_dialog)
        menu.add_separator()

        # ---------- Floating Clock Pro: nhóm riêng giữa menu cho dễ thấy ----------
        ContextMenuBuilder._pro_section(app, menu, target, check)
        menu.add_separator()

        # ---------- Chế độ ----------
        mode_menu = submenu(menu)
        mode_var = tk.StringVar(value=app.current_mode)
        keep.append(mode_var)
        for label, m in [("Đồng hồ", "clock"), ("Đếm ngược tan làm", "target_time"), ("Đếm ngược", "timer"),
                         ("Bấm giờ", "stopwatch"), ("Pomodoro", "pomodoro")]:
            radio(mode_menu, label, mode_var, m, lambda mode_name=m: app.switch_mode(mode_name))
        mode_menu.add_separator()
        timer_sub = submenu(mode_menu)
        for name, sec in [("1 phút", 60), ("3 phút", 180), ("5 phút", 300), ("10 phút", 600), ("15 phút", 900),
                          ("25 phút", 1500), ("30 phút", 1800), ("1 giờ", 3600)]:
            timer_sub.add_command(label=name, command=lambda s=sec: app.start_quick_timer(s))
        mode_menu.add_cascade(label="Đếm ngược nhanh", menu=timer_sub)
        # Mục có menu con: không đặt accelerator (chữ phím tắt đè lên mũi tên) — F2 ghi trong tên chế độ đầu
        menu.add_cascade(label="Chế độ  (F2)", menu=mode_menu)

        # ---------- Tiện ích ----------
        util_menu = submenu(menu)
        focus_menu = submenu(util_menu)
        is_snd_playing = app.focus_sound_mgr.is_playing
        snd_var = tk.StringVar(value=app.config.get("focus_sound", {}).get("sound_type", "rain") if is_snd_playing else "")
        keep.append(snd_var)
        for s_key, s_data in app.focus_sound_mgr.SOUND_TYPES.items():
            radio(focus_menu, s_data["name"], snd_var, s_key, lambda k=s_key: app.select_and_play_sound(k))
        focus_menu.add_separator()
        focus_menu.add_command(label="Tắt âm thanh" if is_snd_playing else "Bật âm thanh",
                               accelerator="F9", command=app.toggle_focus_sound)
        util_menu.add_cascade(label="Âm thanh tập trung" + ("  ·  đang phát" if is_snd_playing else ""), menu=focus_menu)

        yt = getattr(app, "youtube", None)
        if yt is not None and yt.is_active():
            util_menu.add_cascade(label="YouTube  ·  đang mở", menu=ContextMenuBuilder._youtube_menu(app, yt, util_menu, style, keep))
        else:
            util_menu.add_command(label="Xem YouTube khi rê chuột...", accelerator="Ctrl+V", command=app.open_youtube_link_dialog)
        util_menu.add_command(label="Đổi câu động viên", command=app.request_next_quote)
        menu.add_cascade(label="Tiện ích", menu=util_menu)

        # ---------- Hiển thị ----------
        view_menu = submenu(menu)
        check(view_menu, "Thu nhỏ", app.config.get("mini_mode", False), app.toggle_mini_mode, "M")
        check(view_menu, "Màu động theo giờ tan làm", app.config.get("dynamic_time_color", True), app.toggle_dynamic_color, "D")
        check(view_menu, "Che số tiền lương", app.config.get("salary", {}).get("hidden", False), app.toggle_salary_hide, "S")
        check(view_menu, "Tự làm mờ khi rời chuột", app.config.get("auto_hide", False), app.toggle_autohide, "H")
        is_mascot = app.config.get("show_mascot", True)
        check(view_menu, "Mèo Pixel", is_mascot, app.toggle_mascot, "P")
        if is_mascot:
            act_menu = submenu(view_menu)
            act_var = tk.StringVar(value=app.config.get("mascot_action", "auto"))
            keep.append(act_var)
            for act_lbl, act_val in [("Tự động theo giờ & Pomodoro", "auto"), ("Luôn thư giãn", "idle"),
                                     ("Luôn gõ phím", "work"), ("Luôn nhảy mừng", "leaving"), ("Luôn ngủ", "sleep")]:
                radio(act_menu, act_lbl, act_var, act_val, lambda v=act_val: app.set_mascot_action(v))
            view_menu.add_cascade(label="Hành động của mèo", menu=act_menu)
        view_menu.add_separator()

        color_menu = submenu(view_menu)
        col_var = tk.StringVar(value=app.config.get("clock_text_color", "") or "")
        keep.append(col_var)
        radio(color_menu, "Theo giao diện", col_var, "", lambda: app.set_text_color(""))
        for name, col in CLOCK_COLORS:
            radio(color_menu, name, col_var, col, lambda c=col: app.set_text_color(c))
        color_menu.add_separator()
        color_menu.add_command(label="Màu khác...", command=app.pick_custom_color)
        view_menu.add_cascade(label="Màu số giờ", menu=color_menu)

        opacity_menu = submenu(view_menu)
        op_var = tk.DoubleVar(value=min([1.0, 0.9, 0.75, 0.6, 0.4], key=lambda v: abs(v - app.config.get("opacity", 0.9))))
        keep.append(op_var)
        for val in [1.0, 0.9, 0.75, 0.6, 0.4]:
            radio(opacity_menu, f"{int(val * 100)}%", op_var, val, lambda v=val: app.set_opacity(v))
        view_menu.add_cascade(label="Độ trong", menu=opacity_menu)

        size_menu = submenu(view_menu)
        sz_var = tk.IntVar(value=int(app.config.get("font_size", 20)))
        keep.append(sz_var)
        for sz in [14, 16, 18, 20, 24, 28, 32, 38]:
            radio(size_menu, f"Cỡ {sz}", sz_var, sz, lambda s=sz: app.set_font_size(s))
        view_menu.add_cascade(label="Cỡ chữ", menu=size_menu)

        pos_menu = submenu(view_menu)
        pos_menu.add_command(label="Giữa phía trên", command=app.reset_to_top_center)
        pos_menu.add_command(label="Góc trên bên phải", command=app.reset_to_top_right)
        pos_menu.add_command(label="Góc trên bên trái", command=app.reset_to_top_left)
        pos_menu.add_command(label="Giữa phía dưới", command=app.reset_to_bottom_center)
        view_menu.add_cascade(label="Đưa về vị trí", menu=pos_menu)
        menu.add_cascade(label="Hiển thị", menu=view_menu)

        menu.add_command(label="Chuyển sang giao diện tối" if not theme.is_dark() else "Chuyển sang giao diện sáng",
                         command=theme.toggle)
        menu.add_separator()

        # ---------- Hệ thống ----------
        sys_menu = submenu(menu)
        store_build = is_msix_packaged()
        if store_build:
            # Bản Microsoft Store: bật / tắt trong Cài đặt Windows, cập nhật do Store lo
            sys_menu.add_command(label=STORE_TEXTS["autostart_menu"], command=app.open_startup_settings)
        else:
            check(sys_menu, "Khởi động cùng Windows", is_start_with_windows(), app.toggle_windows_autostart)
        check(sys_menu, "Khoá vị trí", app.config.get("locked", False), app.toggle_lock)
        check(sys_menu, "Xuyên chuột", app.config.get("click_through", False), app.toggle_click_through, "F8")
        if not store_build:
            sys_menu.add_separator()
            sys_menu.add_command(label="Kiểm tra bản cập nhật...", command=lambda: app.check_for_updates(interactive=True))
        menu.add_cascade(label="Hệ thống", menu=sys_menu)

        menu.add_command(label=HELP_TEXTS["menu"], command=app.open_help)
        menu.add_command(label="Ủng hộ tác giả...", command=app.open_donate_dialog)
        menu.add_command(label="Thoát", command=app.quit_app)
        return menu

    @staticmethod
    def _pro_section(app, menu, target, check):
        """Nhóm "Floating Clock Pro": tiêu đề đậm màu nhấn (bấm → hộp thoại Pro) + 3 tính năng ngay dưới."""
        accent = theme.palette()["accent"]
        is_pro = app.license.is_pro
        menu.add_command(label=PRO_TEXTS["menu_active"] if is_pro else PRO_TEXTS["menu_section"],
                         font=theme.font(target, 10, "bold"), foreground=accent, activeforeground=accent,
                         command=app.open_pro_dialog)
        menu.add_command(label=ContextMenuBuilder._usage_label(app), command=app.open_usage_dialog)
        menu.add_command(label=ContextMenuBuilder._goals_label(app), command=app.open_goals_dialog)
        n_badges = len(unlocked_badges(app.config))
        menu.add_command(label=PROFILE_TEXTS["menu_badges"].format(n=n_badges, total=len(BADGES)) if n_badges
                         else PROFILE_TEXTS["menu"], command=app.open_profile_dialog)
        check(menu, CAPTURE_TEXTS["menu"] + ("" if is_pro else "  ·  Pro"),
              app.capture_privacy_active(), app.toggle_hide_from_capture)

    @staticmethod
    def _goals_label(app):
        """Nhãn mục Heo đất: đang có mục tiêu thì hiện luôn % của mục tiêu đầu."""
        try:
            goals = app.active_goals()
            if goals and app.config.get("salary", {}).get("enabled", False):
                pct = int(app.goal_progress_of(goals[0])["fraction"] * 100)
                return GOALS_TEXTS["menu_progress"].format(name=goals[0]["name"], pct=pct)
        except Exception:
            pass
        return GOALS_TEXTS["menu"]

    @staticmethod
    def _usage_label(app):
        """Nhãn mục "Lương của tôi đi đâu?": đang theo dõi thì nhá trước số tiền / thời gian "lướt" hôm nay.

        Đang bật "Che số tiền lương" thì chỉ hiện thời gian (menu có thể lọt vào lúc share màn hình).
        """
        usage = getattr(app, "usage", None)
        if usage is None or not usage.enabled:
            return USAGE_TEXTS["menu"]
        try:
            today = date.today()
            slack = slack_seconds(usage.store.summarize(today, today))
        except Exception:
            return USAGE_TEXTS["menu"]
        if slack < 60:
            return USAGE_TEXTS["menu_counting"]
        salary = app.config.get("salary", {})
        rate = (getattr(app, "_cached_salary_info", None) or {}).get("minute_rate")
        if salary.get("enabled", False) and not salary.get("hidden", False) and rate and rate > 0:
            return USAGE_TEXTS["menu_slack_money"].format(money=fmt_money(money_for(slack, rate)))
        return USAGE_TEXTS["menu_slack_time"].format(time=fmt_duration(slack))

    @staticmethod
    def _youtube_menu(app, yt, parent, style, keep):
        yt_menu = tk.Menu(parent, **style)
        yt_menu.add_command(label="Đổi link khác...", accelerator="Ctrl+V", command=app.open_youtube_link_dialog)
        yt_st = yt.player.status or {}
        if yt.is_playlist():
            yt_count = yt_st.get("playlist_count") or 0
            yt_pos = yt_st.get("playlist_pos")
            pos_txt = f"  ·  {yt_pos + 1}/{yt_count}" if isinstance(yt_pos, int) and yt_count > 1 else ""
            yt_menu.add_command(label=f"Video tiếp theo{pos_txt}", command=yt.next_video)
            yt_menu.add_command(label="Video trước", command=yt.prev_video)
        yt_menu.add_command(label="Xem lại từ đầu" + ("  ·  đã xem hết" if yt_st.get("eof") else ""), command=yt.replay)

        loop_menu = tk.Menu(yt_menu, **style)
        loop_var = tk.StringVar(value=app.config.get("youtube", {}).get("loop", "off"))
        keep.append(loop_var)
        for loop_key, loop_lbl in LOOP_LABELS:
            loop_menu.add_radiobutton(label=loop_lbl, variable=loop_var, value=loop_key, command=lambda m=loop_key: yt.set_loop(m))
        yt_menu.add_cascade(label="Lặp lại", menu=loop_menu)
        yt_menu.add_separator()

        hover_var = tk.BooleanVar(value=app.config.get("youtube", {}).get("hover_enabled", True))
        keep.append(hover_var)
        yt_menu.add_checkbutton(label="Hiện video khi rê chuột", variable=hover_var, command=app.toggle_youtube_hover)

        delay_menu = tk.Menu(yt_menu, **style)
        cur_delay = yt.get_hover_delay()
        delay_var = tk.DoubleVar(value=min(HOVER_DELAY_PRESETS, key=lambda v: abs(v - cur_delay)))
        keep.append(delay_var)
        for d_sec in HOVER_DELAY_PRESETS:
            delay_menu.add_radiobutton(label=f"{d_sec:g} giây", variable=delay_var, value=d_sec,
                                       command=lambda v=d_sec: yt.set_hover_delay(v))
        yt_menu.add_cascade(label=f"Giữ chuột bao lâu thì hiện  ·  {cur_delay:g}s", menu=delay_menu)

        size_menu = tk.Menu(yt_menu, **style)
        cur_w = int(app.config.get("youtube", {}).get("width", 480))
        size_var = tk.IntVar(value=min([w for _, w in SIZE_PRESETS], key=lambda v: abs(v - cur_w)))
        keep.append(size_var)
        for sz_name, sz_w in SIZE_PRESETS:
            size_menu.add_radiobutton(label=f"{sz_name}  ·  {sz_w}×{sz_w * 9 // 16}", variable=size_var, value=sz_w,
                                      command=lambda w=sz_w: app.youtube.set_width(w))
        yt_menu.add_cascade(label="Kích thước video", menu=size_menu)

        op_menu = tk.Menu(yt_menu, **style)
        cur_op = app.youtube.get_opacity()
        op_var = tk.DoubleVar(value=min(OPACITY_PRESETS, key=lambda v: abs(v - cur_op)))
        keep.append(op_var)
        for op in OPACITY_PRESETS:
            op_lbl = "rõ hẳn" if op >= 1.0 else f"mờ {int(round((1 - op) * 100))}%"
            op_menu.add_radiobutton(label=f"{int(op * 100)}%  ·  {op_lbl}", variable=op_var, value=op,
                                    command=lambda v=op: app.youtube.set_opacity(v))
        yt_menu.add_cascade(label="Độ mờ video", menu=op_menu)
        yt_menu.add_separator()
        yt_menu.add_command(label="Tắt video YouTube", command=app.stop_youtube)
        return yt_menu
