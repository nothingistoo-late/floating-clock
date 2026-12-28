"""Kiểm thử phím tắt tự đổi và nhóm tính năng (app/core/shortcuts.py, features.py)."""
import re
import unittest

from app.core import features, shortcuts


class ShortcutTests(unittest.TestCase):
    def test_normalize(self):
        cases = {"ctrl + v": "Ctrl+V", "SPACE": "Space", "f2": "F2", "shift+ctrl+k": "Ctrl+Shift+K",
                 "shift+k": None, "F13": None, "": None, None: None, "alt+x": None, "??": None}
        for raw, expected in cases.items():
            with self.subTest(raw=raw):
                self.assertEqual(shortcuts.normalize(raw), expected)

    def test_defaults_have_no_duplicates(self):
        self.assertEqual(len(set(shortcuts.DEFAULTS.values())), len(shortcuts.DEFAULTS))
        self.assertEqual(shortcuts.resolve({}), shortcuts.DEFAULTS)

    def test_hand_edited_config_never_yields_duplicates(self):
        for saved in ({"mini_mode": "S"}, {"mini_mode": "K", "weather": "K"}, {"click_through": "M"},
                      {"mini_mode": 5}, "hỏng", None):
            with self.subTest(saved=saved):
                keys = [k for k in shortcuts.resolve({"shortcuts": saved}).values() if k]
                self.assertEqual(len(keys), len(set(keys)))

    def test_check_reports_conflict_and_global_rule(self):
        self.assertIn("đang dùng", shortcuts.check({}, "mini_mode", "S"))
        self.assertIsNone(shortcuts.check({}, "mini_mode", "K"))
        self.assertIsNone(shortcuts.check({}, "mini_mode", "M"))           # chọn lại đúng phím đang dùng
        self.assertIsNotNone(shortcuts.check({}, "click_through", "K"))    # phím toàn máy chỉ nhận F1–F11
        self.assertIsNone(shortcuts.check({}, "click_through", "F7"))

    def test_assign_stores_only_differences(self):
        config = {}
        shortcuts.assign(config, "mini_mode", "K")
        self.assertEqual(config["shortcuts"], {"mini_mode": "K"})
        self.assertIsNone(shortcuts.check(config, "weather", "M"))         # M vừa được nhả ra
        shortcuts.assign(config, "mini_mode", "M")
        self.assertEqual(config["shortcuts"], {})

    def test_event_and_sequences(self):
        self.assertEqual(shortcuts.from_event("v", 0x4), "Ctrl+V")
        self.assertIsNone(shortcuts.from_event("v", 0x20000))              # đang giữ Alt
        self.assertEqual(shortcuts.tk_sequences("M"), ["<Key-m>", "<Key-M>"])
        self.assertEqual(shortcuts.tk_sequences("Space"), ["<space>"])

    def test_fill_uses_current_key(self):
        text = shortcuts.fill("Nhấn {key_mini_mode}", {"shortcuts": {"mini_mode": "K"}})
        self.assertEqual(text, "Nhấn K")

    def test_placeholders_in_messages_are_known_actions(self):
        with open("app/messages.py", encoding="utf-8") as f:
            used = set(re.findall(r"\{key_([a-z_]+)\}", f.read()))
        self.assertTrue(used)
        self.assertLessEqual(used, set(shortcuts.DEFAULTS))


class FeatureTests(unittest.TestCase):
    def test_missing_or_broken_config_means_on(self):
        for config in ({}, {"features": None}, {"features": {"focus": True}}):
            self.assertTrue(features.is_on(config, "salary"))

    def test_turning_off_hides_and_turning_on_restores(self):
        config = {"salary": {"enabled": True, "monthly": 1}, "weather": {"enabled": False}}
        for key in ("salary", "weather"):
            features.set_on(config, key, False)
            self.assertFalse(config[key]["enabled"])
            features.set_on(config, key, True)
        self.assertEqual(config["salary"], {"enabled": True, "monthly": 1})
        self.assertFalse(config["weather"]["enabled"])      # vốn đang tắt thì bật nhóm lên vẫn tắt

    def test_focus_off_hides_modes_and_shortcuts(self):
        config = {}
        features.set_on(config, "focus", False)
        self.assertEqual(features.visible_modes(config), ("clock", "target_time"))
        self.assertFalse(features.shortcut_active(config, "start_pause"))
        self.assertTrue(features.shortcut_active(config, "mini_mode"))
        self.assertLessEqual(set(features.SHORTCUT_FEATURES), set(shortcuts.DEFAULTS))


if __name__ == "__main__":
    unittest.main()
