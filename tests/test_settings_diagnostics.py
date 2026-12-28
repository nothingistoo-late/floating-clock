"""Kiểm thử xuất / nhập cài đặt, thông tin báo lỗi và giới hạn dung lượng log."""
import copy
import json
import os
import tempfile
import unittest
from unittest import mock

from app.config import DEFAULT_CONFIG
from app.core import diagnostics, logger, settings_transfer as st


class TempDirCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = os.path.join(folder.name, "file.json")

    def write(self, data):
        with open(self.path, "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))


class SettingsTransferTests(TempDirCase):
    def test_round_trip_moves_settings_but_not_secrets(self):
        source = copy.deepcopy(DEFAULT_CONFIG)
        source["salary"]["monthly"] = 23_000_000
        source["salary"]["day_overrides"] = {"2026-12-08": "off"}
        source["ai_quotes"]["api_key"] = "sk-bi-mat"
        source["license"] = {"key": "FC1-bi-mat"}
        source["alarms"] = [{"id": 1, "time": "07:00", "label": "Dậy", "enabled": True, "repeat": True}]
        st.export_settings(source, self.path)
        with open(self.path, encoding="utf-8") as f:
            self.assertNotIn("bi-mat", f.read())

        target = copy.deepcopy(DEFAULT_CONFIG)
        target["ai_quotes"]["api_key"] = "key-cua-may-nay"
        target["x"] = 321
        salary = target["salary"]
        st.apply_settings(target, st.read_settings(self.path))
        self.assertEqual(target["salary"]["monthly"], 23_000_000)
        self.assertEqual(target["alarms"][0]["label"], "Dậy")
        self.assertEqual((target["ai_quotes"]["api_key"], target["x"]), ("key-cua-may-nay", 321))
        self.assertIs(target["salary"], salary)      # sửa tại chỗ: các service đang giữ chung dict này

    def test_unknown_keys_and_wrong_types_are_dropped(self):
        config = copy.deepcopy(DEFAULT_CONFIG)
        before = copy.deepcopy(config)
        st.apply_settings(config, {
            "la_lam": 1, "opacity": "cao", "salary": {"monthly": "nhiều", "x": 1}, "alarms": "07:00",
            "mini_mode": 1, "clock_text_color": "red; hack", "ai_quotes": {"base_url": "http://evil"},
        })
        self.assertEqual(config, before)

    def test_rejects_bad_files(self):
        good = {"format": st.FORMAT, "version": 1, "settings": {}}
        cases = ("không phải json", "[]", {"format": "khac"}, {**good, "settings": []}, {**good, "version": 99},
                 json.dumps(good).replace("{}", '{"opacity": NaN}'), json.dumps(good).replace("{}", '{"opacity": 1e999}'))
        for data in cases:
            with self.subTest(data=data):
                self.write(data)
                with self.assertRaises(st.SettingsFileError):
                    st.read_settings(self.path)
        with self.assertRaises(st.SettingsFileError):
            st.read_settings(self.path + ".khong-co")


class DiagnosticsTests(TempDirCase):
    def test_report_hides_user_name_and_keeps_last_lines(self):
        self.write("\n".join(f"dòng {i}" for i in range(200)) + "\nFile \"C:\\Users\\nguyen van a\\app\\x.py\"\n")
        report = diagnostics.build_report(1.25, log_path=self.path)
        self.assertNotIn("nguyen", report)
        self.assertIn("app\\x.py", report)
        self.assertIn("dòng 199", report)
        self.assertNotIn("dòng 100\n", report)
        self.assertIn("125%", report)

    def test_report_without_log(self):
        self.assertIn("không có lỗi", diagnostics.build_report(log_path=self.path))


class LogRotationTests(TempDirCase):
    def test_big_log_is_rotated(self):
        with mock.patch.object(logger, "LOG_FILE", self.path), mock.patch.object(logger, "MAX_LOG_BYTES", 500):
            for i in range(30):
                logger.log_error(f"lỗi số {i} " + "x" * 50)
            self.assertLess(os.path.getsize(self.path), 1000)
            self.assertLess(os.path.getsize(self.path + ".1"), 1000)
            with open(self.path, encoding="utf-8") as f:
                self.assertIn("lỗi số 29", f.read())
        self.assertEqual(len(os.listdir(os.path.dirname(self.path))), 2)


if __name__ == "__main__":
    unittest.main()
