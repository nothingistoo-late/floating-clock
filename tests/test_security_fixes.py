"""
Kiểm thử các bản vá bảo mật / độ bền:
- API key mã hóa DPAPI trong file config (app/core/secret_store.py, app/config.py)
- Địa chỉ API AI bắt buộc https:// (app/services/ai_service.py)
- Ô nhập số chặn inf / nan, lõi tính lương chịu được config bị sửa tay
"""
import copy
import json
import math
import os
import shutil
import tempfile
import unittest
from datetime import datetime
from unittest import mock

import app.config as config_mod
from app.core import secret_store
from app.core.salary_calculator import calculate_salary_info, get_bhxh_settings
from app.core.tax_calculator import get_tax_settings
from app.core.text_utils import parse_number
from app.core.work_calendar import get_ot_multiplier, get_work_hours
from app.services.ai_service import validate_api_base_url
from tests.helpers import departure, freeze_today, make_config

KEY = "sk-test-Floating-Clock-1234567890"


class SecretStoreTest(unittest.TestCase):
    def test_roundtrip(self):
        blob = secret_store.protect(KEY)
        self.assertTrue(blob.startswith(secret_store.PREFIX))
        self.assertNotIn(KEY, blob)
        self.assertEqual(secret_store.unprotect(blob), KEY)

    def test_garbage_is_rejected(self):
        with self.assertRaises((OSError, ValueError)):
            secret_store.unprotect("dpapi:QUJD")
        with self.assertRaises(ValueError):
            secret_store.unprotect("plain-text")


class ConfigSecretTest(unittest.TestCase):
    """load_config / save_config với file config tạm (không đụng config thật)."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.file = os.path.join(self.tmp, "clock_config.json")
        for name, value in (("CONFIG_FILE", self.file),
                            ("LEGACY_CONFIG_FILE", os.path.join(self.tmp, "legacy.json"))):
            patcher = mock.patch.object(config_mod, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def _raw(self):
        with open(self.file, encoding="utf-8") as f:
            return f.read()

    def test_key_is_encrypted_on_disk_but_plain_in_memory(self):
        cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
        cfg["ai_quotes"]["api_key"] = KEY
        self.assertTrue(config_mod.save_config(cfg))
        self.assertNotIn(KEY, self._raw())
        self.assertEqual(cfg["ai_quotes"]["api_key"], KEY)   # dict đang dùng không bị sửa
        loaded = config_mod.load_config()
        self.assertEqual(loaded["ai_quotes"]["api_key"], KEY)
        self.assertNotIn("api_key_protected", loaded["ai_quotes"])

    def test_legacy_plaintext_key_is_encrypted_on_load(self):
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump({"ai_quotes": {"api_key": KEY}}, f)
        loaded = config_mod.load_config()
        self.assertEqual(loaded["ai_quotes"]["api_key"], KEY)
        self.assertNotIn(KEY, self._raw())   # đã ghi lại dạng mã hóa ngay khi mở app

    def test_foreign_blob_gives_empty_key_not_crash(self):
        with open(self.file, "w", encoding="utf-8") as f:
            json.dump({"ai_quotes": {"api_key": "", "api_key_protected": "dpapi:QUJD"}}, f)
        self.assertEqual(config_mod.load_config()["ai_quotes"]["api_key"], "")

    def test_empty_key_writes_no_blob(self):
        cfg = copy.deepcopy(config_mod.DEFAULT_CONFIG)
        config_mod.save_config(cfg)
        self.assertNotIn("api_key_protected", self._raw())


class ApiBaseUrlTest(unittest.TestCase):
    def test_https_ok(self):
        self.assertEqual(validate_api_base_url("https://api.openai.com/v1/"), "https://api.openai.com/v1")

    def test_http_only_for_this_machine(self):
        self.assertEqual(validate_api_base_url("http://localhost:11434/v1"), "http://localhost:11434/v1")
        self.assertEqual(validate_api_base_url("http://127.0.0.1:1234/v1"), "http://127.0.0.1:1234/v1")
        for bad in ("http://api.example.com/v1", "http://192.168.1.5/v1", "ftp://x.com", "", "localhost"):
            with self.assertRaises(ValueError, msg=bad):
                validate_api_base_url(bad)

    def test_custom_provider_refuses_http_without_sending(self):
        from app.services.ai_service import AIManager
        with mock.patch("urllib.request.urlopen") as urlopen:
            with self.assertRaises(ValueError):
                AIManager({})._call_openai_compatible(
                    {"provider": "custom", "api_key": KEY, "base_url": "http://evil.example.com/v1"}, "morning")
            urlopen.assert_not_called()


class ParseNumberTest(unittest.TestCase):
    def test_accepts_valid(self):
        self.assertEqual(parse_number("8", "Giờ", 0, 24), 8.0)
        self.assertEqual(parse_number(" 7,5 ", "Giờ", 0, 24), 7.5)
        self.assertEqual(parse_number("0", "BHXH", 0, 100, allow_low=True), 0.0)

    def test_rejects_inf_nan_and_out_of_range(self):
        for bad in ("inf", "-inf", "nan", "Infinity", "0", "25", "-1", "abc", ""):
            with self.assertRaises(ValueError, msg=bad):
                parse_number(bad, "Giờ", 0, 24)


class HandEditedConfigTest(unittest.TestCase):
    """File config bị sửa tay thành giá trị vô lý → app vẫn tính được, không lỗi liên tục."""

    def setUp(self):
        freeze_today(self)

    def test_inf_nan_fall_back_to_defaults(self):
        cfg = make_config(work_hours=float("inf"), ot_multiplier_weekday=float("inf"),
                          ot_multiplier_sunday=float("nan"), bhxh_rate_pct=float("inf"))
        self.assertEqual(get_work_hours(cfg), 8.0)
        self.assertEqual(get_ot_multiplier(datetime(2026, 12, 7), cfg)[0], 1.5)
        self.assertEqual(get_ot_multiplier(datetime(2026, 12, 6), cfg)[0], 2.0)
        self.assertTrue(math.isfinite(get_bhxh_settings(cfg)[3]))

    def test_salary_info_survives_garbage(self):
        for monthly in ("abc", float("inf"), float("nan"), None, -5):
            cfg = make_config(monthly=monthly, work_hours="x")
            res = calculate_salary_info(datetime(2026, 12, 9, 10, 0), cfg, departure)
            self.assertTrue(math.isfinite(res["month_gross"]), msg=repr(monthly))

    def test_tax_settings_reject_inf(self):
        cfg = {"salary": {"tax": {"personal_deduction": float("inf"), "dependent_deduction": float("nan")}}}
        st = get_tax_settings(cfg)
        self.assertEqual((st["personal_deduction"], st["dependent_deduction"]), (15_500_000, 6_200_000))


if __name__ == "__main__":
    unittest.main()
