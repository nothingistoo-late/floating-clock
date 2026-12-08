"""
Kiểm thử bản quyền Pro: Ed25519 (vector chuẩn RFC 8032) + key FC1- (tạo / kiểm tra / chống sửa) + LicenseManager.
"""
import unittest

from app.core import ed25519
from app.core import license as lic

TEST_SEED = bytes(range(32))           # khóa bí mật CHỈ DÙNG TRONG TEST
TEST_PUB = ed25519.public_key(TEST_SEED)


class Ed25519VectorTest(unittest.TestCase):
    """RFC 8032 mục 7.1 — test 1 & 2."""

    def test_rfc8032_test1(self):
        sk = bytes.fromhex("9d61b19deffd5a60ba844af492ec2cc44449c5697b326919703bac031cae7f60")
        pk = bytes.fromhex("d75a980182b10ab7d54bfed3c964073a0ee172f3daa62325af021a68f707511a")
        sig = bytes.fromhex("e5564300c360ac729086e2cc806e828a84877f1eb8e5d974d873e065224901555f"
                            "b8821590a33bacc61e39701cf9b46bd25bf5f0595bbe24655141438e7a100b")
        self.assertEqual(ed25519.public_key(sk), pk)
        self.assertEqual(ed25519.sign(sk, b""), sig)
        self.assertTrue(ed25519.verify(pk, b"", sig))

    def test_rfc8032_test2(self):
        sk = bytes.fromhex("4ccd089b28ff96da9db6c346ec114e0f5b8a319f35aba624da8cf6ed4fb8a6fb")
        pk = bytes.fromhex("3d4017c3e843895a92b70aa74d1b7ebc9c982ccf2ec4968cc0cd55f12af4660c")
        sig = bytes.fromhex("92a009a9f0d4cab8720e820b5f642540a2b27b5416503f8fb3762223ebdb69da"
                            "085ac1e43e15996e458f3613d0f11d8c387b2eaeb4302aeeb00d291612bb0c00")
        self.assertEqual(ed25519.public_key(sk), pk)
        self.assertEqual(ed25519.sign(sk, b"\x72"), sig)
        self.assertTrue(ed25519.verify(pk, b"\x72", sig))

    def test_rejects_tampering(self):
        sig = ed25519.sign(TEST_SEED, b"hello")
        self.assertFalse(ed25519.verify(TEST_PUB, b"hellO", sig))
        bad = bytearray(sig)
        bad[5] ^= 1
        self.assertFalse(ed25519.verify(TEST_PUB, b"hello", bytes(bad)))
        self.assertFalse(ed25519.verify(TEST_PUB, b"hello", sig[:63]))
        self.assertFalse(ed25519.verify(b"\x00" * 31, b"hello", sig))


class LicenseKeyTest(unittest.TestCase):
    def make(self, name="Nguyễn Văn A", email="a@gmail.com"):
        return lic.make_key(TEST_SEED, name, email, issued="2026-12-08")

    def test_roundtrip_with_vietnamese_name(self):
        info = lic.parse_key(self.make(), TEST_PUB)
        self.assertEqual(info, lic.LicenseInfo("Nguyễn Văn A", "a@gmail.com", "pro", "2026-12-08"))

    def test_whitespace_from_email_wrapping_is_ignored(self):
        key = self.make()
        wrapped = "  " + key[:40] + "\r\n" + key[40:90] + "\n " + key[90:] + "\n"
        self.assertEqual(lic.parse_key(wrapped, TEST_PUB).email, "a@gmail.com")

    def test_tampered_payload_rejected(self):
        key = self.make()
        data, sig = key[len(lic.KEY_PREFIX):].split(".")
        forged = lic.KEY_PREFIX + lic._b64url_encode(
            lic._b64url_decode(data).replace(b"Nguy", b"Ngoc")) + "." + sig
        with self.assertRaises(lic.LicenseError):
            lic.parse_key(forged, TEST_PUB)

    def test_key_from_other_signer_rejected(self):
        other = lic.make_key(bytes(32), "X", "x@x.com")
        with self.assertRaises(lic.LicenseError):
            lic.parse_key(other, TEST_PUB)

    def test_test_keys_do_not_work_in_real_app(self):
        """Khóa công khai thật trong app ≠ khóa test → key ký bằng khóa test bị từ chối."""
        self.assertNotEqual(lic.PUBLIC_KEY_HEX, "0" * 64, "Chưa chạy tools/make_key.py genkey")
        with self.assertRaises(lic.LicenseError):
            lic.parse_key(self.make())

    def test_garbage_inputs(self):
        for bad in ("", "   ", "abc", "FC1-", "FC1-abc", "FC1-a.b.c", "FC2-aaaa.bbbb", "FC1-!!!!.@@@@",
                    "FC1-" + "A" * 2000 + ".B"):
            with self.assertRaises(lic.LicenseError, msg=bad):
                lic.parse_key(bad, TEST_PUB)

    def test_non_pro_plan_rejected(self):
        key = lic.make_key(TEST_SEED, "A", "a@a.com", plan="trial")
        with self.assertRaises(lic.LicenseError):
            lic.parse_key(key, TEST_PUB)


class LicenseManagerTest(unittest.TestCase):
    def test_activate_persist_deactivate(self):
        cfg = {"license": {"key": ""}}
        saves, notes = [], []
        mgr = lic.LicenseManager(cfg, public_key=TEST_PUB, save_callback=lambda: saves.append(1))
        mgr.subscribe(lambda: notes.append(mgr.is_pro))
        self.assertFalse(mgr.is_pro)
        key = lic.make_key(TEST_SEED, "B", "b@b.com")
        mgr.activate("\n" + key + "\n")
        self.assertTrue(mgr.is_pro)
        self.assertEqual(cfg["license"]["key"], key)
        # Mở lại app: key trong config được kiểm tra lại
        self.assertTrue(lic.LicenseManager(cfg, public_key=TEST_PUB).is_pro)
        mgr.deactivate()
        self.assertFalse(mgr.is_pro)
        self.assertEqual(cfg["license"]["key"], "")
        self.assertEqual((len(saves), notes), (2, [True, False]))

    def test_invalid_key_does_not_activate(self):
        cfg = {}
        mgr = lic.LicenseManager(cfg, public_key=TEST_PUB)
        with self.assertRaises(lic.LicenseError):
            mgr.activate("FC1-xxxx.yyyy")
        self.assertFalse(mgr.is_pro)
        self.assertNotIn("license", cfg)

    def test_corrupted_stored_key_means_free(self):
        self.assertFalse(lic.LicenseManager({"license": {"key": "FC1-broken.key"}}, public_key=TEST_PUB).is_pro)


if __name__ == "__main__":
    unittest.main()
