"""
Nhóm tính năng: người dùng chọn cái mình cần, nhóm nào tắt thì ẩn khỏi menu chuột phải, Bảng điều khiển
và đồng hồ. Dữ liệu của nhóm bị tắt vẫn giữ nguyên, bật lại là có như cũ.

Lưu trong config["features"] = {mã nhóm: bool}; thiếu thì coi như đang bật.
"""

# (mã nhóm, tên, mô tả)
FEATURES = (
    ("salary", "Tiền lương & ngày công", "Đếm lương từng giây, lịch đi làm, tăng ca, phiếu lương."),
    ("focus", "Hẹn giờ & tập trung", "Đếm ngược, bấm giờ, Pomodoro, việc quan trọng, âm thanh nền."),
    ("weather", "Thời tiết", "Nhiệt độ hiện ngay trên đồng hồ."),
    ("youtube", "Xem YouTube trên đồng hồ", "Dán link rồi giữ chuột trên đồng hồ để xem."),
)
FEATURE_KEYS = tuple(key for key, _, _ in FEATURES)

FOCUS_MODES = ("timer", "stopwatch", "pomodoro")
ALL_MODES = ("clock", "target_time") + FOCUS_MODES

# Tắt nhóm nào thì tắt luôn phần đang hiện trên đồng hồ của nhóm đó
_CLOCK_SECTIONS = {"salary": "salary", "weather": "weather", "focus": "focus_task"}
# Phím tắt nào thuộc nhóm nào (mã thao tác trong shortcuts.py); nhóm đang tắt thì phím cũng thôi tác dụng
SHORTCUT_FEATURES = {
    "hide_salary": "salary", "focus_sound": "focus", "start_pause": "focus", "focus_task": "focus",
    "weather": "weather", "paste_youtube": "youtube",
}


def is_on(config, key):
    features = config.get("features")
    return bool(features.get(key, True)) if isinstance(features, dict) else True


def set_on(config, key, value):
    features = config.get("features")
    if not isinstance(features, dict):
        features = config["features"] = {}
    features[key] = bool(value)
    if key in _CLOCK_SECTIONS:
        section = config.setdefault(_CLOCK_SECTIONS[key], {})
        if not value and section.get("enabled"):
            section.update(enabled=False, paused=True)      # nhớ lại để bật nhóm lên thì hiện lại như cũ
        elif value and section.pop("paused", False):
            section["enabled"] = True


def shortcut_active(config, action):
    return action not in SHORTCUT_FEATURES or is_on(config, SHORTCUT_FEATURES[action])


def visible_modes(config):
    """Các chế độ hiển thị được chọn (menu Chế độ, phím đổi chế độ)."""
    return ALL_MODES if is_on(config, "focus") else ALL_MODES[:2]
