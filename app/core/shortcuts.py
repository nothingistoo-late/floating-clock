"""
Phím tắt trên đồng hồ: danh sách thao tác, phím mặc định, đọc / kiểm tra phím người dùng tự đổi.

Lưu trong config["shortcuts"] = {mã thao tác: phím}, chỉ ghi những phím KHÁC mặc định.
Dạng chữ của phím: "M", "F2", "Space", "Ctrl+V", "Ctrl+Shift+K".
"""
import re

# (mã thao tác, phím mặc định, tác dụng)
ACTIONS = (
    ("next_mode", "F2", "Đổi chế độ: Đồng hồ → Tan làm → Đếm ngược → Bấm giờ → Pomodoro"),
    ("click_through", "F8", "Bật / tắt xuyên chuột (dùng được ở mọi nơi)"),
    ("focus_sound", "F9", "Bật / tắt âm thanh tập trung"),
    ("start_pause", "Space", "Bắt đầu / tạm dừng Đếm ngược, Bấm giờ, Pomodoro"),
    ("paste_youtube", "Ctrl+V", "Dán link YouTube để xem trên đồng hồ"),
    ("mini_mode", "M", "Thu nhỏ / phóng to"),
    ("hide_salary", "S", "Che / hiện số tiền lương"),
    ("focus_task", "T", "Việc quan trọng hôm nay"),
    ("weather", "W", "Dự báo thời tiết"),
    ("auto_hide", "H", "Tự làm mờ khi rời chuột"),
    ("dynamic_color", "D", "Màu số giờ theo giờ tan làm"),
    ("mascot", "P", "Ẩn / hiện mèo"),
)
DEFAULTS = {action: key for action, key, _ in ACTIONS}
LABELS = {action: text for action, _, text in ACTIONS}
# Phím toàn hệ thống: chiếm phím của mọi app khác nên chỉ cho dùng phím chức năng
# (F12 bị Windows giữ cho trình gỡ lỗi)
GLOBAL_ACTIONS = frozenset(("click_through",))
GLOBAL_KEYS = tuple(f"F{i}" for i in range(1, 12))

_CTRL, _SHIFT, _ALT = 0x0004, 0x0001, 0x20000      # bit trong event.state của Tk trên Windows
_KEY_RE = re.compile(r"^(?:[A-Z0-9]|F(?:[1-9]|1[0-2])|Space)$")
_PLACEHOLDER_RE = re.compile(r"\{key_([a-z_]+)\}")


def normalize(text):
    """Chuỗi phím bất kỳ → dạng chuẩn ("ctrl + v" → "Ctrl+V"). Không hợp lệ → None."""
    parts = [p.strip() for p in str(text or "").split("+")]
    key = parts.pop()
    key = "Space" if key.lower() == "space" else key.upper()
    mods = {p.lower() for p in parts}
    if not _KEY_RE.match(key) or not mods <= {"ctrl", "shift"}:
        return None
    if mods == {"shift"}:
        return None      # Shift+chữ trùng với gõ chữ hoa của chính phím đó
    return "+".join([m.capitalize() for m in ("ctrl", "shift") if m in mods] + [key])


def from_event(keysym, state):
    """Phím vừa bấm (event.keysym, event.state của Tk) → dạng chuẩn, hoặc None nếu không dùng được."""
    if state & _ALT:
        return None
    mods = ""
    if state & _CTRL:
        mods = "Ctrl+Shift+" if state & _SHIFT else "Ctrl+"
    return normalize(mods + keysym)


def tk_sequences(key):
    """Phím dạng chuẩn → các chuỗi bind của Tk (chữ cái gắn cả thường lẫn hoa vì có thể đang bật Caps Lock)."""
    *mods, name = key.split("+")
    prefix = "".join({"Ctrl": "Control-", "Shift": "Shift-"}[m] for m in mods)
    if name == "Space":
        return [f"<{prefix}space>"]
    if name.isalpha():
        return [f"<{prefix}Key-{name.lower()}>", f"<{prefix}Key-{name}>"]
    return [f"<{prefix}Key-{name}>"]


def resolve(config):
    """
    {mã thao tác: phím} đang dùng. Config sửa tay bị sai / trùng phím → thao tác đó về mặc định;
    mặc định cũng bị chiếm thì để trống ("").
    """
    saved = config.get("shortcuts")
    saved = saved if isinstance(saved, dict) else {}
    custom, used = {}, set()
    for action in DEFAULTS:
        key = normalize(saved.get(action)) if saved.get(action) else None
        if key and key not in used and (action not in GLOBAL_ACTIONS or key in GLOBAL_KEYS):
            custom[action] = key
            used.add(key)
    result = {}
    for action, default in DEFAULTS.items():
        key = custom.get(action)
        if key is None:
            key = "" if default in used else default
            used.add(key)
        result[action] = key
    return result


def check(config, action, key):
    """Kiểm tra đổi `action` sang `key`. Trả câu báo lỗi, hoặc None nếu dùng được."""
    if normalize(key) != key or not key:
        return "Phím này không dùng được. Hãy chọn chữ, số, F1–F12, Space, có thể kèm Ctrl."
    if action in GLOBAL_ACTIONS and key not in GLOBAL_KEYS:
        return "Phím này dùng ở mọi nơi trên máy nên chỉ chọn được F1–F11."
    for other, used in resolve(config).items():
        if other != action and used == key:
            return f"Phím {key} đang dùng cho \"{LABELS[other].split(':')[0]}\"."
    return None


def assign(config, action, key):
    """Lưu phím mới (đã qua check). Trùng mặc định thì xóa khỏi config cho gọn."""
    saved = config.get("shortcuts")
    if not isinstance(saved, dict):
        saved = config["shortcuts"] = {}
    if key == DEFAULTS[action]:
        saved.pop(action, None)
    else:
        saved[action] = key


def reset(config):
    config["shortcuts"] = {}


def fill(text, config):
    """Thay {key_mini_mode}... trong câu hướng dẫn bằng phím đang dùng thật."""
    keys = resolve(config)
    return _PLACEHOLDER_RE.sub(lambda m: keys.get(m.group(1)) or "(chưa đặt phím)", text)
