"""
Tip Service — mèo nhắc mẹo sử dụng đúng lúc, mỗi mẹo chỉ một lần.

Cửa sổ chính mỗi giây đưa vào một "ảnh chụp trạng thái" (đang ở chế độ nào, có bật xuyên chuột,
bật lương...), service quyết định có nên nhắc mẹo nào không. Không móc vào từng nút bấm nên bật tính năng
từ đâu (menu, phím tắt, Bảng điều khiển) cũng được nhắc như nhau.

Hai loại mẹo:
- Mẹo ngữ cảnh: điều kiện đúng là nhắc ngay (vd vừa bật xuyên chuột → nhắc F8 để tắt), cách mẹo trước ≥ CONTEXT_GAP_SEC.
- Mẹo nhỏ giọt: mẹo chung, nhắc lần lượt theo thứ tự, mỗi mẹo cách nhau ≥ DRIP_GAP_SEC cho đỡ phiền.

Lưu trong config["tips"]: {"enabled": bool, "seen": [id, ...]} — câu chữ nằm ở app/messages.py (TIPS).
"""
import time

# (id mẹo, điều kiện trên ảnh chụp trạng thái) — xếp theo độ gấp: mẹo đứng trước nhắc trước
CONTEXT_TIPS = (
    ("click_through", lambda s: s.get("click_through")),
    ("mini_mode", lambda s: s.get("mini_mode")),
    ("mode_pomodoro", lambda s: s.get("mode") == "pomodoro"),
    ("mode_timer", lambda s: s.get("mode") == "timer"),
    ("mode_stopwatch", lambda s: s.get("mode") == "stopwatch"),
    ("mode_target", lambda s: s.get("mode") == "target_time"),
    ("ot_button", lambda s: s.get("ot_button")),
    ("salary_on", lambda s: s.get("salary_on")),
    ("youtube", lambda s: s.get("youtube")),
    ("focus_sound", lambda s: s.get("focus_sound")),
    ("alarm_on", lambda s: s.get("has_alarm")),
)

# Mẹo chung nhắc dần dần; điều kiện None = luôn hợp
DRIP_TIPS = (
    ("menu", None),
    ("drag", None),
    ("f2_modes", None),
    ("f8_click_through", None),
    ("auto_hide", lambda s: not s.get("auto_hide")),
    ("cat_click", lambda s: s.get("mascot")),
    ("quote_click", lambda s: s.get("quote")),
    ("focus_task", None),
    ("help_page", None),
)

ALL_TIP_IDS = tuple(tip_id for tip_id, _ in CONTEXT_TIPS + DRIP_TIPS)


class TipService:
    STARTUP_DELAY_SEC = 20      # mở app xong đợi chút rồi mới nhắc (đồng hồ còn đang dựng)
    CONTEXT_GAP_SEC = 60        # 2 mẹo ngữ cảnh liền nhau cách tối thiểu 1 phút
    DRIP_GAP_SEC = 20 * 60      # mẹo chung: tối đa 1 mẹo mỗi 20 phút

    def __init__(self, config, clock=time.monotonic):
        self.config = config
        self._clock = clock
        self._started = clock()
        self._last_shown = None

    # ---------- lưu trữ ----------
    def _store(self):
        tips = self.config.get("tips")
        if not isinstance(tips, dict):
            tips = self.config["tips"] = {}
        if not isinstance(tips.get("seen"), list):
            tips["seen"] = []
        return tips

    @property
    def enabled(self):
        return bool(self._store().get("enabled", True))

    def set_enabled(self, value):
        self._store()["enabled"] = bool(value)

    def seen_count(self):
        """Số mẹo đã nhắc (chỉ đếm mẹo còn tồn tại)."""
        seen = set(self._store()["seen"])
        return sum(1 for tip_id in ALL_TIP_IDS if tip_id in seen)

    @staticmethod
    def total_count():
        return len(ALL_TIP_IDS)

    def reset(self):
        """Cho mèo nhắc lại mọi mẹo từ đầu."""
        self._store()["seen"] = []
        self._last_shown = None

    def mark_seen(self, tip_id):
        seen = self._store()["seen"]
        if tip_id not in seen:
            seen.append(tip_id)
        self._last_shown = self._clock()

    # ---------- chọn mẹo ----------
    def _since_last(self, now):
        return float("inf") if self._last_shown is None else now - self._last_shown

    def next_tip(self, state):
        """
        Mẹo nên nhắc ngay lúc này (chưa đánh dấu đã xem — hiện được bong bóng thì gọi mark_seen).
        :param state: ảnh chụp trạng thái đồng hồ (dict, xem MascotController._tip_context)
        :return: id mẹo hoặc None
        """
        if not self.enabled:
            return None
        now = self._clock()
        if now - self._started < self.STARTUP_DELAY_SEC:
            return None
        seen = set(self._store()["seen"])
        since_last = self._since_last(now)

        if since_last >= self.CONTEXT_GAP_SEC:
            for tip_id, cond in CONTEXT_TIPS:
                if tip_id not in seen and cond(state):
                    return tip_id

        if since_last >= self.DRIP_GAP_SEC:
            for tip_id, cond in DRIP_TIPS:
                if tip_id not in seen and (cond is None or cond(state)):
                    return tip_id
        return None
