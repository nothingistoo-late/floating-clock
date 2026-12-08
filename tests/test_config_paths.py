"""Kiểm thử chỗ lưu dữ liệu (%LOCALAPPDATA%) & chuyển config đời cũ (app/config.py), nhận biết gói MSIX."""
import json
import os
import shutil
import tempfile
import unittest

from app.config import DATA_DIR_NAME, migrate_legacy_config, resolve_data_dir
from app.core.packaging import is_msix_packaged


class ResolveDataDirTest(unittest.TestCase):
    def test_exe_build_uses_localappdata(self):
        self.assertEqual(
            resolve_data_dir(True, r"C:\Program Files\Floating Clock", r"C:\Users\a\AppData\Local"),
            os.path.join(r"C:\Users\a\AppData\Local", DATA_DIR_NAME),
        )

    def test_source_run_keeps_project_dir(self):
        self.assertEqual(resolve_data_dir(False, r"D:\dev\clock", r"C:\Users\a\AppData\Local"), r"D:\dev\clock")

    def test_missing_localappdata_falls_back_to_app_dir(self):
        self.assertEqual(resolve_data_dir(True, r"D:\portable", None), r"D:\portable")


class MigrateLegacyConfigTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.legacy = os.path.join(self.tmp, "app", "clock_config.json")
        self.new = os.path.join(self.tmp, "data", "clock_config.json")
        os.makedirs(os.path.dirname(self.legacy))
        os.makedirs(os.path.dirname(self.new))

    def _write(self, path, data):
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)

    def _read(self, path):
        with open(path, encoding="utf-8") as f:
            return json.load(f)

    def test_copies_old_config_once_and_keeps_original(self):
        self._write(self.legacy, {"salary": {"monthly": 20_000_000}})
        self.assertTrue(migrate_legacy_config(self.legacy, self.new))
        self.assertEqual(self._read(self.new)["salary"]["monthly"], 20_000_000)
        self.assertTrue(os.path.exists(self.legacy))   # giữ file cũ để quay về bản cũ vẫn còn cấu hình
        # Lần sau không chép đè lên config mới
        self._write(self.legacy, {"salary": {"monthly": 1}})
        self.assertFalse(migrate_legacy_config(self.legacy, self.new))
        self.assertEqual(self._read(self.new)["salary"]["monthly"], 20_000_000)

    def test_nothing_to_migrate(self):
        self.assertFalse(migrate_legacy_config(self.legacy, self.new))
        self.assertFalse(os.path.exists(self.new))

    def test_same_file_is_noop(self):
        self._write(self.legacy, {})
        self.assertFalse(migrate_legacy_config(self.legacy, self.legacy))


class PackagingTest(unittest.TestCase):
    def test_not_packaged_when_running_tests(self):
        # Chạy bằng python thường → không có package identity
        self.assertFalse(is_msix_packaged())


if __name__ == "__main__":
    unittest.main()
