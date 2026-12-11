"""
Kiểm thử tự cập nhật: chữ ký manifest, chặn link lạ, tải + so SHA256, chạy bộ cài.
Không gọi mạng thật — _open được thay bằng dữ liệu giả trong bộ nhớ.
"""
import hashlib
import io
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

from app.core import ed25519, update_signature
from app.core.update_signature import (
    MANIFEST_NAME,
    UpdateSignatureError,
    has_update_public_key,
    parse_and_verify_manifest,
    sign_manifest,
)
from app.services import update_installer as ui_mod
from app.services.update_installer import DOWNLOAD_PREFIX, UpdateInstaller, _is_allowed_url

SEED = bytes(range(32))
PUB_HEX = ed25519.public_key(SEED).hex()
OTHER_SEED = bytes(range(1, 33))
SETUP_BYTES = b"MZ fake installer payload " * 500
SETUP_NAME = "FloatingClock_Setup_v9.0.0.exe"


def _manifest(version="v9.0.0", name=SETUP_NAME, payload=SETUP_BYTES, seed=SEED):
    return sign_manifest(seed, version, name, len(payload), hashlib.sha256(payload).hexdigest())


def _update_info(latest="v9.0.0", names=(MANIFEST_NAME, SETUP_NAME)):
    return {
        "latest_version": latest,
        "assets": [{"name": n, "download_url": DOWNLOAD_PREFIX + latest + "/" + n, "size": 1} for n in names],
    }


class _Resp(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()


class ManifestSignatureTests(unittest.TestCase):
    def test_roundtrip(self):
        m = _manifest()
        got = parse_and_verify_manifest(json.dumps(m).encode(), PUB_HEX)
        self.assertEqual(got["version"], "v9.0.0")
        self.assertEqual(got["file"], SETUP_NAME)
        self.assertEqual(got["size"], len(SETUP_BYTES))

    def test_tampered_fields_rejected(self):
        for field, value in (("version", "v9.0.1"), ("file", "Evil_Setup.exe"),
                             ("size", len(SETUP_BYTES) + 1), ("sha256", "0" * 64)):
            m = _manifest()
            m[field] = value
            with self.subTest(field=field), self.assertRaises(UpdateSignatureError):
                parse_and_verify_manifest(json.dumps(m), PUB_HEX)

    def test_wrong_key_rejected(self):
        m = _manifest(seed=OTHER_SEED)
        with self.assertRaises(UpdateSignatureError):
            parse_and_verify_manifest(json.dumps(m), PUB_HEX)

    def test_missing_public_key_rejected(self):
        with self.assertRaises(UpdateSignatureError):
            parse_and_verify_manifest(json.dumps(_manifest()), "")
        self.assertFalse(has_update_public_key(""))
        self.assertTrue(has_update_public_key(PUB_HEX))

    def test_unsafe_file_names_rejected(self):
        for name in ("..\\evil.exe", "a/b.exe", "setup.zip", "setup.exe.bat", ""):
            m = _manifest(name=name or "x.exe")
            m["file"] = name
            with self.subTest(name=name), self.assertRaises(UpdateSignatureError):
                parse_and_verify_manifest(json.dumps(m), PUB_HEX)

    def test_garbage_rejected(self):
        for raw in (b"", b"not json", b"[]", b"\xff\xfe", b"{" + b" " * (update_signature.MANIFEST_MAX_BYTES + 1)):
            with self.subTest(raw=raw[:10]), self.assertRaises(UpdateSignatureError):
                parse_and_verify_manifest(raw, PUB_HEX)

    def test_bool_size_rejected(self):
        m = _manifest()
        m["size"] = True
        with self.assertRaises(UpdateSignatureError):
            parse_and_verify_manifest(json.dumps(m), PUB_HEX)


class AllowedUrlTests(unittest.TestCase):
    def test_hosts(self):
        self.assertTrue(_is_allowed_url("https://github.com/x/y/releases/download/v1/a.exe"))
        self.assertTrue(_is_allowed_url("https://objects.githubusercontent.com/abc"))
        self.assertTrue(_is_allowed_url("https://release-assets.githubusercontent.com/abc"))
        self.assertFalse(_is_allowed_url("http://github.com/x"))
        self.assertFalse(_is_allowed_url("https://github.com.evil.com/x"))
        self.assertFalse(_is_allowed_url("https://evilgithubusercontent.com/x"))
        self.assertFalse(_is_allowed_url("file:///C:/x.exe"))
        self.assertFalse(_is_allowed_url(None))


class DownloadAndVerifyTests(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(update_signature, "UPDATE_PUBLIC_KEY_HEX", PUB_HEX)
        p.start()
        self.addCleanup(p.stop)
        p2 = mock.patch.object(ui_mod, "APP_VERSION", "v3.1.0")
        p2.start()
        self.addCleanup(p2.stop)
        self.inst = UpdateInstaller()
        self.addCleanup(self.inst.cleanup)
        self.progress = []

    def _serve(self, manifest, payload=SETUP_BYTES):
        raw_manifest = json.dumps(manifest).encode() if isinstance(manifest, dict) else manifest

        def fake_open(url):
            self.assertTrue(url.startswith(DOWNLOAD_PREFIX))
            return _Resp(raw_manifest if url.endswith(MANIFEST_NAME) else payload)
        self.inst._open = fake_open

    def _run(self, info=None):
        return self.inst._download_and_verify(info or _update_info(), lambda *a: self.progress.append(a))

    def test_success(self):
        self._serve(_manifest())
        path, version = self._run()
        self.assertEqual(version, "v9.0.0")
        self.assertEqual(os.path.basename(path), SETUP_NAME)
        with open(path, "rb") as f:
            self.assertEqual(f.read(), SETUP_BYTES)
        self.assertEqual(self.progress[-1][0], "verify")

    def test_hash_mismatch(self):
        self._serve(_manifest(), payload=SETUP_BYTES[:-1] + b"X")
        with self.assertRaises(UpdateSignatureError):
            self._run()

    def test_short_download(self):
        self._serve(_manifest(), payload=SETUP_BYTES[:100])
        with self.assertRaises(UpdateSignatureError):
            self._run()

    def test_oversized_download(self):
        self._serve(_manifest(), payload=SETUP_BYTES + b"extra")
        with self.assertRaises(UpdateSignatureError):
            self._run()

    def test_manifest_version_must_match_release(self):
        self._serve(_manifest(version="v8.0.0"))
        with self.assertRaises(UpdateSignatureError):
            self._run()

    def test_downgrade_rejected(self):
        old = "FloatingClock_Setup_v3.0.0.exe"
        self._serve(_manifest(version="v3.0.0", name=old))
        with self.assertRaises(UpdateSignatureError):
            self._run(_update_info(latest="v3.0.0", names=(MANIFEST_NAME, old)))

    def test_missing_setup_asset(self):
        self._serve(_manifest())
        with self.assertRaises(UpdateSignatureError):
            self._run(_update_info(names=(MANIFEST_NAME,)))

    def test_missing_manifest(self):
        self._serve(_manifest())
        with self.assertRaises(UpdateSignatureError):
            self._run(_update_info(names=(SETUP_NAME,)))

    def test_foreign_link_rejected(self):
        info = _update_info()
        info["assets"][0]["download_url"] = "https://evil.example/update-manifest.json"
        with self.assertRaises(UpdateSignatureError):
            UpdateInstaller()._download_and_verify(info, lambda *a: None)

    def test_start_reports_result_and_cleans_up_on_error(self):
        self._serve(_manifest(), payload=b"tampered")
        done = threading.Event()
        results = []
        self.assertTrue(self.inst.start(_update_info(), on_done=lambda r: (results.append(r), done.set())))
        self.assertTrue(done.wait(10))
        self.assertFalse(results[0]["ok"])
        self.assertIsNone(self.inst.temp_dir)

    def test_cancel(self):
        self._serve(_manifest())
        self.inst.cancel()
        with self.assertRaises(ui_mod.UpdateCancelled):
            self._run()


class EnvironmentTests(unittest.TestCase):
    def test_not_self_updatable_from_source(self):
        with mock.patch.object(update_signature, "UPDATE_PUBLIC_KEY_HEX", PUB_HEX):
            self.assertFalse(UpdateInstaller.can_self_update(_update_info()))

    def test_installed_build_detection(self):
        d = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, d, True)
        exe = os.path.join(d, "FloatingClock.exe")
        with mock.patch.object(ui_mod.sys, "frozen", True, create=True), \
                mock.patch.object(ui_mod.sys, "executable", exe), \
                mock.patch.object(ui_mod, "is_msix_packaged", return_value=False), \
                mock.patch.object(update_signature, "UPDATE_PUBLIC_KEY_HEX", PUB_HEX):
            self.assertFalse(UpdateInstaller.can_self_update(_update_info()))   # bản Portable: không có trình gỡ
            open(os.path.join(d, "unins000.exe"), "wb").close()
            self.assertTrue(UpdateInstaller.can_self_update(_update_info()))
            self.assertFalse(UpdateInstaller.can_self_update(_update_info(names=(SETUP_NAME,))))
            with mock.patch.object(update_signature, "UPDATE_PUBLIC_KEY_HEX", ""):
                self.assertFalse(UpdateInstaller.can_self_update(_update_info()))
            with mock.patch.object(ui_mod, "is_msix_packaged", return_value=True):
                self.assertFalse(UpdateInstaller.can_self_update(_update_info()))

    def test_launch_installer_args(self):
        with mock.patch.object(ui_mod.subprocess, "Popen") as popen:
            self.assertTrue(UpdateInstaller.launch_installer(r"C:\tmp\x\Setup.exe"))
        argv = popen.call_args[0][0]
        self.assertEqual(argv[0], r"C:\tmp\x\Setup.exe")
        for flag in ("/SILENT", "/SUPPRESSMSGBOXES", "/CLOSEAPPLICATIONS", "/relaunch=1"):
            self.assertIn(flag, argv)
        with mock.patch.object(ui_mod.subprocess, "Popen", side_effect=OSError):
            self.assertFalse(UpdateInstaller.launch_installer(r"C:\tmp\x\Setup.exe"))

    def test_cleanup_stale_temp(self):
        base = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, base, True)
        old = os.path.join(base, ui_mod.TEMP_PREFIX + "old")
        new = os.path.join(base, ui_mod.TEMP_PREFIX + "new")
        other = os.path.join(base, "something-else")
        for d in (old, new, other):
            os.mkdir(d)
        past = time.time() - 3 * 24 * 3600
        os.utime(old, (past, past))
        os.utime(other, (past, past))
        UpdateInstaller.cleanup_stale_temp(base)
        self.assertFalse(os.path.exists(old))
        self.assertTrue(os.path.exists(new))
        self.assertTrue(os.path.exists(other))


if __name__ == "__main__":
    unittest.main()
