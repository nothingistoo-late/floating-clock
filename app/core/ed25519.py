"""
Ed25519 thuần Python (RFC 8032) — dùng để KÝ và KIỂM TRA key bản quyền Floating Clock Pro.

- Không cần thư viện ngoài (app chỉ dùng thư viện chuẩn của Python).
- Tốc độ: kiểm tra 1 chữ ký mất vài chục mili-giây — chỉ chạy lúc mở app / nhập key nên thoải mái.
- KHÔNG dùng cho dữ liệu cần chống tấn công đo thời gian (timing attack): ở đây chỉ app tự kiểm tra
  key của chính nó, khóa bí mật nằm trên máy tác giả chứ không nằm trong app.
"""
import hashlib

_P = 2 ** 255 - 19
_L = 2 ** 252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _P - 2, _P) % _P
_SQRT_M1 = pow(2, (_P - 1) // 4, _P)

# Điểm gốc B (tọa độ mở rộng X, Y, Z, T)
_GY = 4 * pow(5, _P - 2, _P) % _P


def _recover_x(y, sign):
    if y >= _P:
        return None
    x2 = (y * y - 1) * pow(_D * y * y + 1, _P - 2, _P) % _P
    if x2 == 0:
        return None if sign else 0
    x = pow(x2, (_P + 3) // 8, _P)
    if (x * x - x2) % _P != 0:
        x = x * _SQRT_M1 % _P
    if (x * x - x2) % _P != 0:
        return None
    if (x & 1) != sign:
        x = _P - x
    return x


_GX = _recover_x(_GY, 0)
_G = (_GX, _GY, 1, _GX * _GY % _P)
_ZERO = (0, 1, 1, 0)


def _add(p, q):
    a = (p[1] - p[0]) * (q[1] - q[0]) % _P
    b = (p[1] + p[0]) * (q[1] + q[0]) % _P
    c = 2 * p[3] * q[3] * _D % _P
    d = 2 * p[2] * q[2] % _P
    e, f, g, h = b - a, d - c, d + c, b + a
    return (e * f % _P, g * h % _P, f * g % _P, e * h % _P)


def _mul(s, p):
    q = _ZERO
    while s > 0:
        if s & 1:
            q = _add(q, p)
        p = _add(p, p)
        s >>= 1
    return q


def _equal(p, q):
    if (p[0] * q[2] - q[0] * p[2]) % _P != 0:
        return False
    return (p[1] * q[2] - q[1] * p[2]) % _P == 0


def _compress(p):
    zinv = pow(p[2], _P - 2, _P)
    x = p[0] * zinv % _P
    y = p[1] * zinv % _P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _decompress(s):
    if len(s) != 32:
        return None
    y = int.from_bytes(s, "little")
    sign = y >> 255
    y &= (1 << 255) - 1
    x = _recover_x(y, sign)
    if x is None:
        return None
    return (x, y, 1, x * y % _P)


def _sha512_int(*parts):
    return int.from_bytes(hashlib.sha512(b"".join(parts)).digest(), "little")


def _expand_secret(seed):
    if len(seed) != 32:
        raise ValueError("Khóa bí mật Ed25519 phải dài đúng 32 byte")
    h = hashlib.sha512(seed).digest()
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a, h[32:]


def public_key(seed):
    """Khóa công khai (32 byte) từ khóa bí mật (seed 32 byte)."""
    a, _ = _expand_secret(seed)
    return _compress(_mul(a, _G))


def sign(seed, msg):
    """Ký msg (bytes) bằng khóa bí mật → chữ ký 64 byte."""
    a, prefix = _expand_secret(seed)
    pub = _compress(_mul(a, _G))
    r = _sha512_int(prefix, msg) % _L
    big_r = _compress(_mul(r, _G))
    h = _sha512_int(big_r, pub, msg) % _L
    s = (r + h * a) % _L
    return big_r + int.to_bytes(s, 32, "little")


def verify(pub, msg, signature):
    """True nếu signature (64 byte) đúng là chữ ký của msg với khóa công khai pub (32 byte)."""
    if len(pub) != 32 or len(signature) != 64:
        return False
    a_point = _decompress(pub)
    if a_point is None:
        return False
    r_bytes = signature[:32]
    r_point = _decompress(r_bytes)
    if r_point is None:
        return False
    s = int.from_bytes(signature[32:], "little")
    if s >= _L:
        return False
    h = _sha512_int(r_bytes, pub, msg) % _L
    return _equal(_mul(s, _G), _add(r_point, _mul(h, a_point)))
