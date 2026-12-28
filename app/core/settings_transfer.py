"""
Xuất / nhập cài đặt để chuyển sang máy khác (lương, lịch đi làm, ngày lễ, báo thức, giao diện...).

Không xuất:
- API key & máy chủ AI: key đã mã hóa theo máy; còn địa chỉ máy chủ mà nhập từ file lạ thì key của
  người dùng có thể bị gửi tới máy chủ của kẻ xấu.
- Key bản quyền Pro: file cài đặt hay được gửi cho bạn bè.
- Vị trí đồng hồ và các trạng thái chỉ có nghĩa trên máy hiện tại.

Nhập: chỉ nhận khóa app biết, đúng kiểu dữ liệu; phần lạ hoặc sai kiểu bị bỏ qua.
"""
import copy
import json
import math
import re

from app.config import DEFAULT_CONFIG
from app.constants import APP_VERSION

FORMAT = "floating-clock-settings"
FORMAT_VERSION = 1
MAX_FILE_BYTES = 5 * 1024 * 1024
LOCAL_KEYS = frozenset((
    "x", "y", "pos_physical", "click_through", "timer_state", "timer_remaining", "ai_quotes", "license",
    "last_update_check_date", "hide_from_capture", "onboarded",
))
_COLOR_RE = re.compile(r"^(#[0-9A-Fa-f]{6})?$")


class SettingsFileError(ValueError):
    """File không đọc được / không phải file cài đặt của app (câu lỗi hiện thẳng cho người dùng)."""


def _reject_constant(name):
    raise ValueError(f"Số không hợp lệ: {name}")      # NaN / Infinity làm hỏng mọi phép tính lương


def _finite_float(text):
    value = float(text)
    if not math.isfinite(value):        # vd 1e999
        _reject_constant(text)
    return value


def export_settings(config, path):
    payload = {
        "format": FORMAT, "version": FORMAT_VERSION, "app_version": APP_VERSION,
        "settings": {k: v for k, v in config.items() if k not in LOCAL_KEYS},
    }
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)


def read_settings(path):
    """Đọc file đã xuất → dict cài đặt thô. Sai định dạng → SettingsFileError."""
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            raw = f.read(MAX_FILE_BYTES + 1)
        if len(raw) > MAX_FILE_BYTES:
            raise SettingsFileError("File quá lớn, không phải file cài đặt của Floating Clock.")
        data = json.loads(raw, parse_constant=_reject_constant, parse_float=_finite_float)
    except SettingsFileError:
        raise
    except (OSError, ValueError, RecursionError) as e:
        raise SettingsFileError("Không đọc được file này.") from e
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("settings"), dict):
        raise SettingsFileError("Đây không phải file cài đặt của Floating Clock.")
    if not isinstance(data.get("version"), int) or data["version"] > FORMAT_VERSION:
        raise SettingsFileError("File này được xuất từ phiên bản mới hơn, hãy cập nhật app trước.")
    return data["settings"]


def _same_kind(value, sample):
    if sample is None:
        return value is None or isinstance(value, (int, float, str))
    if isinstance(sample, bool) or isinstance(value, bool):
        return isinstance(sample, bool) and isinstance(value, bool)
    if isinstance(sample, (int, float)):
        return isinstance(value, (int, float))
    return isinstance(value, type(sample))


def _merge(current, incoming, sample):
    for key, value in incoming.items():
        if key not in sample or not _same_kind(value, sample[key]):
            continue
        if isinstance(value, dict) and sample[key]:
            # Dict mặc định rỗng ({} = khóa tự do theo ngày, theo mã...) thì chép nguyên ở nhánh cuối
            target = current.get(key)
            current[key] = target if isinstance(target, dict) else {}
            _merge(current[key], value, sample[key])
        elif isinstance(value, list) and sample[key] and isinstance(sample[key][0], dict):
            current[key] = [copy.deepcopy(v) for v in value if isinstance(v, dict)]
        else:
            current[key] = copy.deepcopy(value)


def apply_settings(config, settings):
    """Hòa cài đặt đã đọc vào config đang chạy (sửa tại chỗ vì các service giữ chung dict này)."""
    incoming = {k: v for k, v in settings.items() if k not in LOCAL_KEYS}
    if not _COLOR_RE.match(str(incoming.get("clock_text_color") or "")):
        del incoming["clock_text_color"]
    _merge(config, incoming, DEFAULT_CONFIG)
