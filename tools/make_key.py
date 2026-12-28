"""
Công cụ của TÁC GIẢ: tạo khóa ký và tạo key Floating Clock Pro cho người mua (gửi mail thủ công).

    python tools/make_key.py genkey                       # 1 lần duy nhất: tạo cặp khóa + ghi khóa công khai vào app
    python tools/make_key.py make "Nguyễn Văn A" a@gmail.com   # mỗi đơn hàng: in ra key + mẫu email để gửi
    python tools/make_key.py check FC1-xxxx.yyyy          # kiểm tra 1 key (vd: khách báo key lỗi)
    python tools/make_key.py list                         # xem lại các key đã bán (khách mất mail thì gửi lại)

Khóa BÍ MẬT mặc định lưu ở:  %USERPROFILE%\\.floating-clock-license\\private_key.txt
- TUYỆT ĐỐI không commit / gửi file này cho ai. Hãy sao lưu nó (trình quản lý mật khẩu, USB...).
- Mất khóa bí mật = không tạo được key mới khớp với các bản app đã phát hành.
"""
import argparse
import csv
import os
import re
import secrets
import sys
from datetime import date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from app.core import ed25519  # noqa: E402
from app.core.license import LicenseError, make_key, parse_key  # noqa: E402

LICENSE_PY = os.path.join(ROOT, "app", "core", "license.py")
DEFAULT_DIR = os.path.join(os.path.expanduser("~"), ".floating-clock-license")
DEFAULT_KEY_FILE = os.path.join(DEFAULT_DIR, "private_key.txt")
SALES_FILE_NAME = "sales.csv"

EMAIL_TEMPLATE = """Tiêu đề: Key bản quyền Floating Clock Pro

Chào {name},

Cảm ơn bạn đã ủng hộ Floating Clock (◕‿◕)

Key Pro của bạn (chép NGUYÊN dòng dưới đây):

{key}

Cách kích hoạt: chuột phải vào đồng hồ → "Floating Clock Pro..." → dán key → bấm "Kích hoạt".
Đổi máy / cài lại Windows thì cứ dán lại key này là xong. Giữ email này cẩn thận nha!

Chúc bạn đi làm vui vẻ, tan làm đúng giờ (｀・ω・´)ゞ
"""


def _read_seed(path):
    try:
        with open(path, encoding="utf-8") as f:
            seed = bytes.fromhex(f.read().strip())
    except FileNotFoundError:
        raise SystemExit(f"Chưa có khóa bí mật ở {path} — chạy: python tools/make_key.py genkey") from None
    if len(seed) != 32:
        raise SystemExit(f"File khóa bí mật {path} bị hỏng (phải là 64 ký tự hex)")
    return seed


def cmd_genkey(args):
    if os.path.exists(args.key):
        raise SystemExit(f"Đã có khóa bí mật ở {args.key} — không ghi đè (tạo khóa mới sẽ làm mọi key đã bán mất hiệu lực).")
    os.makedirs(os.path.dirname(args.key), exist_ok=True)
    seed = secrets.token_bytes(32)
    with open(args.key, "w", encoding="utf-8") as f:
        f.write(seed.hex() + "\n")
    pub_hex = ed25519.public_key(seed).hex()
    print("Đã tạo khóa bí mật:", args.key)
    print("  → SAO LƯU file này ngay, và không bao giờ commit / gửi cho ai.")
    print("Khóa công khai:", pub_hex)
    if args.no_write_app:
        print("Hãy dán khóa công khai vào PUBLIC_KEY_HEX trong app/core/license.py")
        return
    with open(LICENSE_PY, encoding="utf-8") as f:
        text = f.read()
    new_text, n = re.subn(r'^PUBLIC_KEY_HEX = "[0-9a-f]{64}"$', f'PUBLIC_KEY_HEX = "{pub_hex}"', text, flags=re.M)
    if n != 1:
        raise SystemExit("Không tìm thấy dòng PUBLIC_KEY_HEX trong app/core/license.py — hãy tự dán khóa công khai vào.")
    with open(LICENSE_PY, "w", encoding="utf-8", newline="\n") as f:
        f.write(new_text)
    print("Đã ghi khóa công khai vào app/core/license.py")


def cmd_make(args):
    seed = _read_seed(args.key)
    email = args.email.strip()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
        raise SystemExit(f"Email không hợp lệ: {email}")
    key = make_key(seed, args.name, email, issued=date.today().isoformat())
    parse_key(key, ed25519.public_key(seed))   # tự kiểm tra lại trước khi gửi
    sales = os.path.join(os.path.dirname(args.key), SALES_FILE_NAME)
    new_file = not os.path.exists(sales)
    with open(sales, "a", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        if new_file:
            w.writerow(["ngay", "ten", "email", "key"])
        w.writerow([date.today().isoformat(), args.name.strip(), email, key])
    print(EMAIL_TEMPLATE.format(name=args.name.strip(), key=key))
    print(f"(đã lưu vào {sales})")


def cmd_check(args):
    try:
        info = parse_key(args.license_key)
    except LicenseError as e:
        raise SystemExit(f"KHÔNG hợp lệ: {e}") from None
    print(f"Hợp lệ  ·  {info.name} <{info.email}>  ·  gói {info.plan}  ·  ngày {info.issued}")


def cmd_list(args):
    sales = os.path.join(os.path.dirname(args.key), SALES_FILE_NAME)
    if not os.path.exists(sales):
        print("Chưa bán key nào.")
        return
    with open(sales, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))[1:]
    q = (args.query or "").lower()
    for row in rows:
        if not q or any(q in cell.lower() for cell in row[:3]):
            print("  ·  ".join(row))
    print(f"Tổng: {len(rows)} key")


def main():
    parser = argparse.ArgumentParser(description="Tạo key Floating Clock Pro")
    parser.add_argument("--key", default=DEFAULT_KEY_FILE, help="đường dẫn file khóa bí mật")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("genkey", help="tạo cặp khóa (1 lần duy nhất)")
    p.add_argument("--no-write-app", action="store_true", help="không tự ghi khóa công khai vào app")
    p.set_defaults(func=cmd_genkey)
    p = sub.add_parser("make", help="tạo key cho 1 người mua")
    p.add_argument("name")
    p.add_argument("email")
    p.set_defaults(func=cmd_make)
    p = sub.add_parser("check", help="kiểm tra 1 key")
    p.add_argument("license_key")
    p.set_defaults(func=cmd_check)
    p = sub.add_parser("list", help="xem các key đã bán")
    p.add_argument("query", nargs="?")
    p.set_defaults(func=cmd_list)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
