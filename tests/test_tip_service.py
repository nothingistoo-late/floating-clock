"""
Kiểm thử mẹo của mèo (app/services/tip_service.py):
- Đợi app mở xong mới nhắc; mẹo ngữ cảnh ưu tiên hơn mẹo chung; mỗi mẹo chỉ nhắc 1 lần
- Khoảng cách giữa các mẹo (ngữ cảnh 1 phút, mẹo chung 20 phút); tắt mẹo / nhắc lại từ đầu
- Mọi mẹo và chú thích (i) đều có câu chữ trong app/messages.py
"""
import unittest

from app.messages import HELP_TEXTS, TIPS
from app.services.tip_service import ALL_TIP_IDS, CONTEXT_TIPS, DRIP_TIPS, TipService
from app.ui.dialogs import control_center


class FakeClock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def advance(self, sec):
        self.now += sec


def _state(**kw):
    base = {"mode": "clock", "mini_mode": False, "click_through": False, "auto_hide": False, "salary_on": False,
            "ot_button": False, "youtube": False, "focus_sound": False, "has_alarm": False,
            "mascot": True, "quote": True}
    base.update(kw)
    return base


class TipServiceTests(unittest.TestCase):
    def setUp(self):
        self.config = {}
        self.clock = FakeClock()
        self.tips = TipService(self.config, clock=self.clock)

    def _show(self, state):
        """Giống cửa sổ chính: lấy mẹo kế tiếp, hiện được thì đánh dấu đã xem."""
        tip_id = self.tips.next_tip(state)
        if tip_id:
            self.tips.mark_seen(tip_id)
        return tip_id

    def test_waits_for_startup_delay(self):
        self.assertIsNone(self.tips.next_tip(_state(click_through=True)))
        self.clock.advance(TipService.STARTUP_DELAY_SEC)
        self.assertEqual(self.tips.next_tip(_state(click_through=True)), "click_through")

    def test_first_drip_tip_is_menu(self):
        self.clock.advance(TipService.STARTUP_DELAY_SEC)
        self.assertEqual(self._show(_state()), "menu")
        self.assertEqual(self.config["tips"]["seen"], ["menu"])

    def test_context_tip_beats_drip_and_respects_gap(self):
        self.clock.advance(TipService.STARTUP_DELAY_SEC)
        self.assertEqual(self._show(_state(mode="pomodoro")), "mode_pomodoro")
        # Vừa nhắc xong: mẹo ngữ cảnh khác phải đợi đủ 1 phút
        self.assertIsNone(self.tips.next_tip(_state(mode="timer")))
        self.clock.advance(TipService.CONTEXT_GAP_SEC)
        self.assertEqual(self._show(_state(mode="timer")), "mode_timer")

    def test_drip_tips_spaced_out(self):
        self.clock.advance(TipService.STARTUP_DELAY_SEC)
        self.assertEqual(self._show(_state()), "menu")
        self.clock.advance(TipService.DRIP_GAP_SEC - 1)
        self.assertIsNone(self.tips.next_tip(_state()))
        self.clock.advance(1)
        self.assertEqual(self._show(_state()), "drag")

    def test_each_tip_shown_once(self):
        self.clock.advance(TipService.STARTUP_DELAY_SEC)
        self.assertEqual(self._show(_state(click_through=True)), "click_through")
        self.clock.advance(TipService.DRIP_GAP_SEC)
        self.assertNotEqual(self.tips.next_tip(_state(click_through=True)), "click_through")

    def test_drip_tip_skipped_when_not_relevant(self):
        self.config["tips"] = {"seen": ["menu", "drag", "f2_modes", "f8_click_through"]}
        self.clock.advance(TipService.STARTUP_DELAY_SEC)
        # Đã bật Tự làm mờ, mèo đang ẩn → bỏ qua 2 mẹo đó, nhắc mẹo hợp kế tiếp
        self.assertEqual(self.tips.next_tip(_state(auto_hide=True, mascot=False)), "quote_click")

    def test_disable_and_reset(self):
        self.clock.advance(TipService.STARTUP_DELAY_SEC)
        self.tips.set_enabled(False)
        self.assertIsNone(self.tips.next_tip(_state(click_through=True)))
        self.tips.set_enabled(True)
        self._show(_state())
        self.assertEqual(self.tips.seen_count(), 1)
        self.tips.reset()
        self.assertEqual(self.tips.seen_count(), 0)
        self.assertEqual(self.tips.next_tip(_state()), "menu")   # nhắc lại ngay, không phải đợi

    def test_all_seen_returns_none(self):
        self.config["tips"] = {"seen": list(ALL_TIP_IDS)}
        self.clock.advance(TipService.STARTUP_DELAY_SEC)
        self.assertIsNone(self.tips.next_tip(_state(click_through=True, mode="pomodoro")))
        self.assertEqual(self.tips.seen_count(), TipService.total_count())

    def test_broken_config_is_healed(self):
        self.config["tips"] = "hỏng"
        self.clock.advance(TipService.STARTUP_DELAY_SEC)
        self.assertEqual(self._show(_state()), "menu")
        self.assertEqual(self.config["tips"]["seen"], ["menu"])


class TipTextsTests(unittest.TestCase):
    def test_every_tip_has_text_and_ids_unique(self):
        self.assertEqual(len(ALL_TIP_IDS), len(set(ALL_TIP_IDS)))
        self.assertEqual(set(ALL_TIP_IDS), set(TIPS))
        self.assertEqual(len(CONTEXT_TIPS) + len(DRIP_TIPS), len(TIPS))

    def test_info_keys_used_by_control_center_exist(self):
        import inspect
        import re
        src = inspect.getsource(control_center)
        used = set(re.findall(r'INFO\["(\w+)"\]', src)) | set(re.findall(r'_info\(\w+, "(\w+)"\)', src))
        self.assertTrue(used)
        self.assertLessEqual(used, set(HELP_TEXTS["info"]))


if __name__ == "__main__":
    unittest.main()
