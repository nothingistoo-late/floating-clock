"""
Bản quyền Floating Clock Pro — key ký số Ed25519, kiểm tra OFFLINE (không cần mạng, không cần server).

Định dạng key:  FC1-<dữ liệu>.<chữ ký>
- <dữ liệu>  = base64url của JSON gọn {"n": tên, "e": email, "p": "pro", "d": "YYYY-MM-DD"}
- <chữ ký>   = base64url chữ ký Ed25519 của đúng các byte JSON đó

Khóa BÍ MẬT chỉ nằm trên máy tác giả (tools/make_key.py) — app chỉ chứa khóa CÔNG KHAI
nên không ai tự tạo được key giả. Người mua đổi máy cứ dán lại key là xong.
"""
import base64
import json
from dataclasses import dataclass
from datetime import date

from app.core import ed25519
from app.core.logger import log_exception_throttled

KEY_PREFIX = "FC1-"
PLAN_PRO = "pro"
MAX_KEY_LENGTH = 1024

# Khóa công khai của tác giả (tạo bằng: python tools/make_key.py genkey)
PUBLIC_KEY_HEX = "57168988dc7e3eebfc2d6443138f7980251847c4f92e4fe7caa7430c429123e9"


class LicenseError(ValueError):
    """Key không hợp lệ — thông điệp tiếng Việt hiện thẳng cho người dùng."""


@dataclass(frozen=True)
class LicenseInfo:
    name: str
    email: str
    plan: str
    issued: str   # YYYY-MM-DD


def _b64url_encode(raw):
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64url_decode(text):
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def normalize_key(text):
    """Bỏ khoảng trắng / xuống dòng lẫn vào khi chép từ email (mail hay tự ngắt dòng key dài)."""
    return "".join(str(text or "").split())


def make_key(seed, name, email, plan=PLAN_PRO, issued=None):
    """Tạo key (chỉ dùng ở máy tác giả — cần khóa bí mật `seed` 32 byte)."""
    payload = {
        "n": str(name).strip(),
        "e": str(email).strip(),
        "p": plan,
        "d": issued or date.today().isoformat(),
    }
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return f"{KEY_PREFIX}{_b64url_encode(data)}.{_b64url_encode(ed25519.sign(seed, data))}"


def parse_key(text, public_key=None):
    """
    Kiểm tra key → LicenseInfo. Sai bất kỳ chỗ nào → LicenseError (thông điệp dễ hiểu).
    :param public_key: bytes 32 — mặc định là khóa công khai của tác giả (PUBLIC_KEY_HEX)
    """
    key = normalize_key(text)
    if not key:
        raise LicenseError("Fen chưa dán key vào ô nha (・_・;)")
    if len(key) > MAX_KEY_LENGTH or not key.startswith(KEY_PREFIX) or key.count(".") != 1:
        raise LicenseError("Key không đúng định dạng — key Floating Clock Pro bắt đầu bằng \"FC1-\" (・_・;)")
    data_part, sig_part = key[len(KEY_PREFIX):].split(".")
    try:
        data = _b64url_decode(data_part)
        sig = _b64url_decode(sig_part)
    except (ValueError, TypeError):
        raise LicenseError("Key bị thiếu hoặc sai ký tự — fen chép lại nguyên dòng key trong email thử nha (；￣Д￣)") from None
    pub = public_key if public_key is not None else bytes.fromhex(PUBLIC_KEY_HEX)
    if not ed25519.verify(pub, data, sig):
        raise LicenseError("Key không hợp lệ — có thể bị chép thiếu hoặc không phải key thật (；￣Д￣)")
    try:
        payload = json.loads(data.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        raise LicenseError("Key không hợp lệ (；￣Д￣)") from None
    if not isinstance(payload, dict) or payload.get("p") != PLAN_PRO:
        raise LicenseError("Key này không dành cho bản Pro (・_・;)")
    return LicenseInfo(
        name=str(payload.get("n") or "")[:80],
        email=str(payload.get("e") or "")[:120],
        plan=PLAN_PRO,
        issued=str(payload.get("d") or "")[:10],
    )


class LicenseManager:
    """
    Trạng thái bản quyền của app (key lưu ở config["license"]["key"]).
    - is_pro: đã kích hoạt Pro chưa (key được kiểm tra lại mỗi lần mở app)
    - activate(text) / deactivate(): nhập / gỡ key; báo cho các nơi đã subscribe() để vẽ lại
    """

    def __init__(self, config, public_key=None, save_callback=None):
        self.config = config
        self._public_key = public_key
        self._save = save_callback
        self._listeners = []
        self.info = None
        stored = (config.get("license") or {}).get("key", "")
        if stored:
            try:
                self.info = parse_key(stored, self._public_key)
            except LicenseError:
                self.info = None   # key cũ hỏng → coi như chưa kích hoạt, giữ nguyên chữ để người dùng xem lại

    @property
    def is_pro(self):
        return self.info is not None

    def subscribe(self, callback):
        self._listeners.append(callback)

    def _notify(self):
        for cb in list(self._listeners):
            try:
                cb()
            except Exception:
                log_exception_throttled(source="LicenseNotify")

    def activate(self, text):
        info = parse_key(text, self._public_key)
        self.config.setdefault("license", {})["key"] = normalize_key(text)
        self.info = info
        self._persist()
        self._notify()
        return info

    def deactivate(self):
        self.config.setdefault("license", {})["key"] = ""
        self.info = None
        self._persist()
        self._notify()

    def _persist(self):
        if self._save:
            try:
                self._save()
            except Exception:
                log_exception_throttled(source="LicenseSave")
