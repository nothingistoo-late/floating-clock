"""Mèo trên đồng hồ: đổi hoạt ảnh theo ngữ cảnh, bong bóng lời thoại và nhắc mẹo sử dụng."""
import time
import tkinter as tk
from datetime import datetime

from app.core import shortcuts
from app.core.logger import log_exception_throttled
from app.core.win32_utils import get_monitor_work_area, hide_from_taskbar, is_any_mouse_button_down
from app.core.work_schedule import is_near_departure
from app.messages import TIP_PREFIX, TIPS
from app.services.sound_service import sound_mgr
from app.ui import theme
from app.ui.dpi import px


class MascotController:
    CLICK_DEBOUNCE_SEC = 0.35
    HAPPY_SEC = 3.0             # được cưng nựng thì nhảy nhót (đúng 2 chu kỳ hoạt ảnh)
    TIP_BUBBLE_MS = 10000
    TIP_WRAP = 300

    def __init__(self, app):
        self.app = app
        self.root = app.root
        self.config = app.config
        self.sprites = app.mascot_mgr
        self.bubble = None
        self._bubble_timer = None
        self._happy_until = 0.0
        self._last_click = 0.0
        self._image = None

    # ---------------- Hoạt ảnh ----------------
    @property
    def on_clock(self):
        return bool(self.config.get("show_mascot", True)) and not self.config.get("mini_mode", False)

    def _state(self):
        if self._happy_until > time.time():
            return "leaving"
        chosen = self.config.get("mascot_action", "auto")
        if chosen in self.sprites.frames:
            return chosen
        now, pomo = datetime.now(), self.app.pomodoro
        return self.sprites.get_state(
            current_mode=self.app.current_mode, pomo_running=pomo.running, pomo_stage=pomo.stage,
            is_leaving_soon=is_near_departure(self.config, now), now=now,
        )

    def update_sprite(self, force=False):
        if not self.on_clock:
            return
        image = self.sprites.get_animated_sprite(self._state(), time.time())
        if image and (force or image is not self._image):
            self._image = image
            self.app.view.mascot_label.configure(image=image)

    def ms_to_next_frame(self):
        """Bao lâu nữa phải đổi khung hình (None nếu mèo đang ẩn)."""
        return self.sprites.ms_to_next_frame(time.time()) if self.on_clock else None

    def on_click(self):
        # Chống click dồn dập
        if time.time() - self._last_click < self.CLICK_DEBOUNCE_SEC:
            return
        self._last_click = time.time()
        sound_mgr.play_tick()
        self._happy_until = time.time() + self.HAPPY_SEC
        self.say(self.sprites.get_random_meow())
        self.app.wake()

    # ---------------- Bong bóng lời thoại ----------------
    def close_bubble(self):
        if self._bubble_timer is not None:
            self.root.after_cancel(self._bubble_timer)
            self._bubble_timer = None
        bubble, self.bubble = self.bubble, None
        if bubble is not None and bubble.winfo_exists():
            bubble.destroy()

    def say(self, text, duration_ms=3000, wraplength=0):
        """
        Bong bóng thoại phía trên mèo (mèo đang ẩn → bám theo đồng hồ). Bấm vào bong bóng để tắt sớm.
        :param wraplength: > 0 → tự xuống dòng khi rộng quá ngần này px (câu dài như mẹo sử dụng)
        :return: True nếu bong bóng đã hiện
        """
        self.close_bubble()
        window = self.app.window
        if window.hidden_for_dialog or window.hidden_for_video:
            return False     # đồng hồ đang tạm ẩn → không hiện bong bóng lơ lửng
        try:
            p = theme.palette()
            bubble = tk.Toplevel(self.root, bg=p["surface"])
            bubble.withdraw()
            bubble.overrideredirect(True)
            bubble.attributes("-topmost", True, "-alpha", 0.95)
            label = tk.Label(bubble, text=text, font=theme.font(bubble, 10, "bold"), bg=p["surface"], fg=p["text"],
                             wraplength=wraplength, justify="left", padx=12, pady=6)
            label.pack(fill="both", expand=True)
            label.bind("<Button-1>", lambda e: self.close_bubble())
            self._place(bubble)
            bubble.deiconify()
            self.bubble = bubble
            bubble.after(0, lambda: self._decorate(bubble))
            self._bubble_timer = self.root.after(duration_ms, self.close_bubble)
            return True
        except tk.TclError:
            log_exception_throttled(source="MascotBubble")
            return False

    def _decorate(self, bubble):
        hide_from_taskbar(bubble)
        theme.round_corners(bubble)
        self.app.window.apply_capture_privacy(bubble)

    def _place(self, bubble):
        bubble.update_idletasks()
        w, h = bubble.winfo_reqwidth(), bubble.winfo_reqheight()
        cat = self.app.view.mascot_label
        anchor = cat if cat.winfo_ismapped() else self.root
        ax, ay = anchor.winfo_rootx(), anchor.winfo_rooty()
        # Giữ bong bóng trong màn hình đang chứa đồng hồ (câu dài dễ tràn mép phải)
        left, top, right, _bottom = get_monitor_work_area(ax, ay)
        margin, gap = px(10), px(6)
        x = max(left + margin, min(ax - w // 3, right - w - margin))
        y = ay - h - gap
        if y < top + margin:       # sát mép trên màn hình → hiện phía dưới
            y = ay + anchor.winfo_height() + gap
        bubble.geometry(f"{w}x{h}+{x}+{y}")

    # ---------------- Mẹo sử dụng ----------------
    def _tip_context(self):
        """Ảnh chụp trạng thái đồng hồ cho TipService chọn mẹo (xem app/services/tip_service.py)."""
        cfg, view = self.config, self.app.view
        return {
            "mode": self.app.current_mode,
            "mini_mode": view.mini,
            "click_through": bool(cfg.get("click_through", False)),
            "auto_hide": bool(cfg.get("auto_hide", False)),
            # Dòng nào đang không hiện trên đồng hồ thì đừng nhắc mẹo về nó
            "salary_on": view.row_visible("salary_day") or view.row_visible("salary_month"),
            "ot_button": view.row_visible("overtime"),
            "youtube": self.app.youtube.is_active(),
            "focus_sound": bool(self.app.focus_sound_mgr.is_playing),
            "has_alarm": any(isinstance(a, dict) and a.get("enabled") for a in cfg.get("alarms", [])),
            "mascot": self.on_clock,
            "quote": view.row_visible("quote"),
        }

    def _quiet_moment(self):
        """Chỉ nhắc mẹo lúc yên ổn: không chuông, không menu / video / bảng, không đang kéo, không bong bóng khác."""
        window = self.app.window
        busy = (sound_mgr.is_ringing() or window.menu_is_open() or window.hidden_for_dialog or window.hidden_for_video
                or self.bubble is not None or self.app.youtube.shown or is_any_mouse_button_down())
        return not busy and self.root.state() != "withdrawn"

    def tick_tips(self):
        tips = self.app.tips
        if not tips.enabled or not self._quiet_moment():
            return
        tip_id = tips.next_tip(self._tip_context())
        if tip_id and self.say(TIP_PREFIX + shortcuts.fill(TIPS[tip_id], self.config), self.TIP_BUBBLE_MS, self.TIP_WRAP):
            tips.mark_seen(tip_id)
            self.app.save_config()
