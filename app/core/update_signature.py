"""
Chữ ký bản cập nhật — xác minh file "update-manifest.json" đính kèm mỗi bản phát hành trên GitHub.

Vì sao cần: tự tải rồi tự chạy file Setup.exe là chỗ dễ bị lợi dụng nhất. Chỉ so SHA256 thì chưa đủ —
ai sửa được trang Release thì cũng sửa được luôn file hash. Nên tác giả KÝ manifest bằng khóa bí mật
(Ed25519, nằm trong GitHub Secrets), app chỉ giữ khóa CÔNG KHAI để kiểm tra:

    manifest = {"version": "v3.2.0", "file": "FloatingClock_Setup_v3.2.0.exe",
                "size": 41234567, "sha256": "<64 hex>", "sig": "<128 hex>"}

Chữ ký phủ cả phiên bản + tên file + kích thước + SHA256 → không lấy chữ ký bản cũ gắn sang bản khác
được (chống "hạ cấp" về bản cũ có lỗi).

Khóa ký cập nhật TÁCH RIÊNG với khóa ký key Pro (app/core/license.py): lộ khóa này không ảnh hưởng key
đã bán và ngược lại. Tạo khóa: python tools/sign_release.py genkey
"""
import json
import re

from app.core import ed25519

# Khóa công khai để kiểm tra bản cập nhật. Để trống = chưa thiết lập → app không tự cài,
# chỉ mở trang GitHub cho người dùng tự tải như trước. (tools/sign_release.py genkey tự điền dòng này)
UPDATE_PUBLIC_KEY_HEX = ""

MANIFEST_NAME = "update-manifest.json"
MANIFEST_MAX_BYTES = 16 * 1024
SIGN_DOMAIN = "floating-clock-update|v1"

_HEX64 = re.compile(r"^[0-9a-f]{64}$")
_HEX128 = re.compile(r"^[0-9a-f]{128}$")
# Tên file Setup hợp lệ: chỉ chữ / số / . _ - và phải là .exe (không cho "..\" hay đường dẫn lạ)
_SAFE_FILE = re.compile(r"^[A-Za-z0-9._-]{1,120}\.exe$")


class UpdateSignatureError(Exception):
    """Manifest hỏng / sai chữ ký / không khớp bản phát hành — KHÔNG được cài."""


def has_update_public_key(public_key_hex=None):
    key = UPDATE_PUBLIC_KEY_HEX if public_key_hex is None else public_key_hex
    return bool(_HEX64.match(str(key or "").strip().lower()))


def signing_message(version, file_name, size, sha256_hex):
    """Chuỗi byte được ký — app và tools/sign_release.py phải dựng y hệt nhau."""
    return f"{SIGN_DOMAIN}|{version}|{file_name}|{int(size)}|{sha256_hex.lower()}".encode("utf-8")


def sign_manifest(seed, version, file_name, size, sha256_hex):
    """(Dùng ở máy build) tạo dict manifest đã ký."""
    msg = signing_message(version, file_name, size, sha256_hex)
    return {
        "version": version,
        "file": file_name,
        "size": int(size),
        "sha256": sha256_hex.lower(),
        "sig": ed25519.sign(seed, msg).hex(),
    }


def parse_and_verify_manifest(raw, public_key_hex=None):
    """
    Đọc manifest (bytes / str JSON), kiểm tra định dạng + chữ ký.
    Trả dict {"version", "file", "size", "sha256"} hoặc ném UpdateSignatureError.
    """
    key_hex = (UPDATE_PUBLIC_KEY_HEX if public_key_hex is None else public_key_hex) or ""
    key_hex = key_hex.strip().lower()
    if not _HEX64.match(key_hex):
        raise UpdateSignatureError("App chưa có khóa kiểm tra bản cập nhật")
    if isinstance(raw, (bytes, bytearray)):
        if len(raw) > MANIFEST_MAX_BYTES:
            raise UpdateSignatureError("File manifest quá lớn")
        try:
            raw = bytes(raw).decode("utf-8")
        except UnicodeDecodeError:
            raise UpdateSignatureError("File manifest không đọc được") from None
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        raise UpdateSignatureError("File manifest không phải JSON hợp lệ") from None
    if not isinstance(data, dict):
        raise UpdateSignatureError("File manifest sai định dạng")

    version = data.get("version")
    file_name = data.get("file")
    size = data.get("size")
    sha = data.get("sha256")
    sig = data.get("sig")
    if not isinstance(version, str) or not re.match(r"^v?\d+(\.\d+){0,3}$", version):
        raise UpdateSignatureError("Phiên bản trong manifest không hợp lệ")
    if not isinstance(file_name, str) or not _SAFE_FILE.match(file_name):
        raise UpdateSignatureError("Tên file cài đặt trong manifest không hợp lệ")
    if isinstance(size, bool) or not isinstance(size, int) or size <= 0:
        raise UpdateSignatureError("Kích thước file trong manifest không hợp lệ")
    if not isinstance(sha, str) or not _HEX64.match(sha.lower()):
        raise UpdateSignatureError("SHA256 trong manifest không hợp lệ")
    if not isinstance(sig, str) or not _HEX128.match(sig.lower()):
        raise UpdateSignatureError("Chữ ký trong manifest không hợp lệ")

    msg = signing_message(version, file_name, size, sha)
    if not ed25519.verify(bytes.fromhex(key_hex), msg, bytes.fromhex(sig.lower())):
        raise UpdateSignatureError("Chữ ký bản cập nhật KHÔNG hợp lệ")
    return {"version": version, "file": file_name, "size": size, "sha256": sha.lower()}
