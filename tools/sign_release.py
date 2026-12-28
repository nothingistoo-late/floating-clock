"""
Công cụ của TÁC GIẢ: ký bộ cài để app tự cập nhật an toàn (tạo file update-manifest.json).

    python tools/sign_release.py genkey
        1 lần duy nhất: tạo khóa ký cập nhật + ghi khóa công khai vào app/core/update_signature.py.
        Sau đó đưa khóa bí mật lên GitHub Secrets (tên UPDATE_SIGNING_KEY), ví dụ:
            gh secret set UPDATE_SIGNING_KEY < "%USERPROFILE%\\.floating-clock-license\\update_signing_key.txt"

    python tools/sign_release.py sign dist/FloatingClock_Setup_v3.2.0.exe --version v3.2.0 --out dist/update-manifest.json
        Máy build (GitHub Actions) chạy lệnh này — khóa lấy từ biến môi trường UPDATE_SIGNING_KEY,
        không có thì đọc file --key.

    python tools/sign_release.py verify dist/update-manifest.json dist/FloatingClock_Setup_v3.2.0.exe
        Tự kiểm tra lại manifest bằng khóa công khai đang có trong app.

Khóa BÍ MẬT mặc định lưu ở:  %USERPROFILE%\\.floating-clock-license\\update_signing_key.txt
- TÁCH RIÊNG với khóa ký key Pro (private_key.txt) — đừng dùng chung.
- TUYỆT ĐỐI không commit / gửi file này cho ai; sao lưu cẩn thận.
- Mất khóa = các bản app đã phát hành không tự cập nhật được nữa (người dùng phải tải tay 1 lần
  bản có khóa mới). Lộ khóa = phải đổi khóa ngay và phát hành bản mới.
"""
import argparse
import hashlib
import json
import os
import re
import secrets
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.core import ed25519, update_signature  # noqa: E402
from app.core.update_signature import (  # noqa: E402
    UpdateSignatureError,
    has_update_public_key,
    parse_and_verify_manifest,
    sign_manifest,
)

SIGNATURE_PY = os.path.join(ROOT, "app", "core", "update_signature.py")
DEFAULT_KEY_FILE = os.path.join(os.path.expanduser("~"), ".floating-clock-license", "update_signing_key.txt")
ENV_KEY = "UPDATE_SIGNING_KEY"


def _parse_seed(text, where):
    try:
        seed = bytes.fromhex(str(text).strip())
    except ValueError:
        seed = b""
    if len(seed) != 32:
        raise SystemExit(f"Khóa ký ở {where} bị hỏng (phải là 64 ký tự hex)")
    return seed


def _load_seed(key_path):
    """Ưu tiên biến môi trường (CI), sau đó tới file. Không có → None."""
    env = os.environ.get(ENV_KEY, "").strip()
    if env:
        return _parse_seed(env, f"biến môi trường {ENV_KEY}")
    if os.path.exists(key_path):
        with open(key_path, encoding="utf-8") as f:
            return _parse_seed(f.read(), key_path)
    return None


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def cmd_genkey(args):
    if os.path.exists(args.key):
        raise SystemExit(f"Đã có khóa ký ở {args.key} — không ghi đè (đổi khóa làm các bản cũ không tự cập nhật được).")
    os.makedirs(os.path.dirname(args.key), exist_ok=True)
    seed = secrets.token_bytes(32)
    with open(args.key, "w", encoding="utf-8") as f:
        f.write(seed.hex() + "\n")
    pub_hex = ed25519.public_key(seed).hex()
    with open(SIGNATURE_PY, encoding="utf-8") as f:
        text = f.read()
    new_text, n = re.subn(r'^UPDATE_PUBLIC_KEY_HEX = "[0-9a-f]{0,64}"$',
                          f'UPDATE_PUBLIC_KEY_HEX = "{pub_hex}"', text, flags=re.M)
    if n != 1:
        raise SystemExit("Không tìm thấy dòng UPDATE_PUBLIC_KEY_HEX trong app/core/update_signature.py")
    with open(SIGNATURE_PY, "w", encoding="utf-8", newline="\n") as f:
        f.write(new_text)
    print("Đã tạo khóa ký cập nhật:", args.key)
    print("  → SAO LƯU file này, không commit / gửi cho ai.")
    print("Đã ghi khóa công khai vào app/core/update_signature.py:", pub_hex)
    print("Bước tiếp theo: đưa khóa bí mật lên GitHub Secrets tên", ENV_KEY)
    print(f'    gh secret set {ENV_KEY} < "{args.key}"')


def cmd_sign(args):
    seed = _load_seed(args.key)
    if seed is None:
        if args.skip_if_no_key and not has_update_public_key():
            print(f"Chưa có khóa ký ({ENV_KEY}) và app cũng chưa có khóa công khai → bỏ qua, "
                  "bản này người dùng cập nhật bằng cách tải tay như cũ.")
            return
        raise SystemExit(f"Thiếu khóa ký: đặt biến môi trường {ENV_KEY} hoặc tạo file {args.key}")
    if not os.path.isfile(args.setup):
        raise SystemExit(f"Không thấy file {args.setup}")
    file_name = os.path.basename(args.setup)
    manifest = sign_manifest(seed, args.version, file_name, os.path.getsize(args.setup), _sha256_file(args.setup))
    raw = json.dumps(manifest, ensure_ascii=False, indent=2)
    # Kiểm tra ngay bằng khóa công khai trong app — lệch khóa thì dừng build, đừng phát hành manifest hỏng
    try:
        parse_and_verify_manifest(raw, ed25519.public_key(seed).hex())
        if has_update_public_key():
            parse_and_verify_manifest(raw)
        else:
            print("Lưu ý: app chưa có UPDATE_PUBLIC_KEY_HEX → các bản cài từ bản này chưa tự cập nhật được.")
    except UpdateSignatureError as e:
        raise SystemExit(f"Manifest vừa ký KHÔNG khớp khóa công khai trong app ({e}) — kiểm tra lại {ENV_KEY}.") from None
    out = args.out or os.path.join(os.path.dirname(args.setup), update_signature.MANIFEST_NAME)
    with open(out, "w", encoding="utf-8", newline="\n") as f:
        f.write(raw + "\n")
    print(f"Đã ký {file_name} ({manifest['size']} byte, SHA256 {manifest['sha256']}) → {out}")


def cmd_verify(args):
    with open(args.manifest, "rb") as f:
        raw = f.read()
    try:
        m = parse_and_verify_manifest(raw)
    except UpdateSignatureError as e:
        raise SystemExit(f"KHÔNG hợp lệ: {e}") from None
    if args.setup:
        if os.path.basename(args.setup) != m["file"]:
            raise SystemExit(f"Tên file không khớp: manifest ghi {m['file']}")
        if os.path.getsize(args.setup) != m["size"] or _sha256_file(args.setup) != m["sha256"]:
            raise SystemExit("File cài đặt KHÔNG khớp manifest (kích thước / SHA256)")
    print(f"Hợp lệ  ·  {m['version']}  ·  {m['file']}  ·  {m['size']} byte")


def main():
    # console Windows / máy build có thể không phải UTF-8 → tránh lỗi in tiếng Việt
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    parser = argparse.ArgumentParser(description="Ký bộ cài Floating Clock cho tính năng tự cập nhật")
    parser.add_argument("--key", default=DEFAULT_KEY_FILE, help="đường dẫn file khóa ký bí mật")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("genkey", help="tạo khóa ký cập nhật (1 lần duy nhất)")
    p.set_defaults(func=cmd_genkey)
    p = sub.add_parser("sign", help="ký 1 file Setup → update-manifest.json")
    p.add_argument("setup")
    p.add_argument("--version", required=True, help="tag phát hành, vd: v3.2.0")
    p.add_argument("--out", help="nơi ghi manifest (mặc định: cạnh file Setup)")
    p.add_argument("--skip-if-no-key", action="store_true",
                   help="không có khóa và app chưa có khóa công khai thì bỏ qua thay vì báo lỗi")
    p.set_defaults(func=cmd_sign)
    p = sub.add_parser("verify", help="kiểm tra manifest (và file Setup nếu đưa vào)")
    p.add_argument("manifest")
    p.add_argument("setup", nargs="?")
    p.set_defaults(func=cmd_verify)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
