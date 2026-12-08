"""
Work Journal — sổ giờ đến / về mỗi ngày cho "Hồ sơ công sở".

- Chỉ lưu giờ dùng máy đầu tiên & cuối cùng trong ngày (HH:MM) + giờ vào làm / tan làm theo lịch hôm đó.
  Không lưu app, cửa sổ hay nội dung gì khác. File nằm trên máy, không gửi đi đâu.
- "Về" = lần dùng máy cuối của buổi làm: sau giờ tan làm mà máy nghỉ liền GAP_CLOSE_MIN phút
  (tắt máy, ngủ, rời bàn) thì chốt giờ về — tối về nhà mở máy lại không bị tính là ở lại công ty.
- Dùng máy trước DAY_START_HOUR giờ sáng không tính là "đến" (thức khuya làm việc riêng).

Module thuần logic (không Tk) — dễ test.
"""
import json
import os
from datetime import date, timedelta

LEAVE_EARLY_MIN = 10      # về trước giờ tan làm tối đa 10 phút vẫn tính là "đúng giờ"
LEAVE_GRACE_MIN = 20      # về sau giờ tan làm tối đa 20 phút vẫn tính là "đúng giờ"
EARLY_BIRD_MIN = 15       # đến trước giờ vào làm ít nhất 15 phút = "đến sớm"
GAP_CLOSE_MIN = 45        # sau giờ tan làm, máy nghỉ liền 45 phút → chốt giờ về
DAY_START_HOUR = 5

LEAVE_ON_TIME = "on_time"
LEAVE_LATE = "late"
LEAVE_EARLY = "early"


def _hm(text, default=None):
    """'HH:MM' → số phút trong ngày; hỏng → default."""
    try:
        h, m = str(text).split(":")[:2]
        h, m = int(h), int(m)
    except (TypeError, ValueError):
        return default
    if 0 <= h < 24 and 0 <= m < 60:
        return h * 60 + m
    return default


def _fmt_hm(minutes):
    minutes = int(minutes) % (24 * 60)
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def shift_hm(text, minutes):
    """'17:45' lùi / tiến `minutes` phút → 'HH:MM' (kẹp trong ngày); giờ hỏng → giữ nguyên."""
    value = _hm(text)
    if value is None:
        return text
    return _fmt_hm(max(0, min(24 * 60 - 1, value + int(round(minutes)))))


class WorkJournal:
    VERSION = 1

    def __init__(self, path, keep_days=400):
        self.path = path
        self.keep_days = keep_days
        self.days = {}      # "YYYY-MM-DD" → {"first", "last", "start", "dep", "work", "closed"}
        self.dirty = False
        self.load()

    # ---------------- Đọc / ghi ----------------
    def load(self):
        self.days = {}
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            return
        raw = data.get("days") if isinstance(data, dict) else None
        if not isinstance(raw, dict):
            return
        for key, rec in raw.items():
            try:
                date.fromisoformat(key)
            except (TypeError, ValueError):
                continue
            if not isinstance(rec, dict):
                continue
            first, last = _hm(rec.get("first")), _hm(rec.get("last"))
            if first is None or last is None:
                continue
            self.days[key] = {
                "first": _fmt_hm(first), "last": _fmt_hm(max(first, last)),
                "start": _fmt_hm(_hm(rec.get("start"), 8 * 60 + 30)),
                "dep": _fmt_hm(_hm(rec.get("dep"), 17 * 60 + 45)),
                "work": bool(rec.get("work", True)),
                "closed": bool(rec.get("closed", False)),
            }
        self._prune()

    def save(self):
        self._prune()
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump({"version": self.VERSION, "days": self.days}, f, ensure_ascii=False)
            os.replace(tmp, self.path)
            self.dirty = False
        except OSError:
            pass

    def _prune(self, today=None):
        cutoff = ((today or date.today()) - timedelta(days=self.keep_days)).isoformat()
        for key in [k for k in self.days if k < cutoff]:
            del self.days[key]

    def clear(self):
        self.days.clear()
        self.dirty = True

    # ---------------- Ghi nhận ----------------
    def record(self, now, start="08:30", dep="17:45", workday=True):
        """Ghi 1 lần thấy người dùng đang dùng máy lúc `now` (datetime)."""
        if now.hour < DAY_START_HOUR:
            return
        key = now.date().isoformat()
        cur = now.hour * 60 + now.minute
        rec = self.days.get(key)
        if rec is None:
            self.days[key] = {"first": _fmt_hm(cur), "last": _fmt_hm(cur), "start": str(start)[:5],
                              "dep": str(dep)[:5], "work": bool(workday), "closed": False}
            self.dirty = True
            return
        if rec.get("closed"):
            return
        last = _hm(rec["last"], cur)
        dep_min = _hm(rec.get("dep"), 17 * 60 + 45)
        # Máy nghỉ liền lâu rồi mới dùng lại khi đã quá giờ tan làm → buổi làm đã kết thúc từ lần trước,
        # lần dùng này là việc riêng (tối về nhà mở máy). Họp lâu rồi quay lại ngay giờ tan làm thì vẫn tính.
        if cur - last >= GAP_CLOSE_MIN and cur >= dep_min + LEAVE_GRACE_MIN:
            rec["closed"] = True
            self.dirty = True
            return
        if cur > last:
            rec["last"] = _fmt_hm(cur)
            self.dirty = True
        # Lịch hôm nay đổi (đổi giờ tan làm, đánh dấu ngày làm) → cập nhật theo
        if rec.get("dep") != str(dep)[:5] or rec.get("start") != str(start)[:5] or rec.get("work") != bool(workday):
            rec["dep"], rec["start"], rec["work"] = str(dep)[:5], str(start)[:5], bool(workday)
            self.dirty = True

    def get(self, day):
        return self.days.get(day.isoformat() if isinstance(day, date) else str(day))

    def items(self, start=None, end=None):
        """[(date, rec)] sắp theo ngày, lọc trong [start, end] nếu có."""
        out = []
        for key in sorted(self.days):
            d = date.fromisoformat(key)
            if (start is None or d >= start) and (end is None or d <= end):
                out.append((d, self.days[key]))
        return out


# ---------------- Phân tích ----------------
def leave_status(rec, ot_minutes=0):
    """
    Hôm đó về thế nào: LEAVE_ON_TIME / LEAVE_LATE (ở lại muộn / tăng ca) / LEAVE_EARLY;
    ngày nghỉ / dữ liệu hỏng → None.
    """
    if not rec or not rec.get("work"):
        return None
    last, dep = _hm(rec.get("last")), _hm(rec.get("dep"))
    if last is None or dep is None:
        return None
    if ot_minutes and ot_minutes > 0:
        return LEAVE_LATE
    if last > dep + LEAVE_GRACE_MIN:
        return LEAVE_LATE
    if last < dep - LEAVE_EARLY_MIN:
        return LEAVE_EARLY
    return LEAVE_ON_TIME


def is_early_arrival(rec):
    if not rec or not rec.get("work"):
        return False
    first, start = _hm(rec.get("first")), _hm(rec.get("start"))
    return first is not None and start is not None and first <= start - EARLY_BIRD_MIN


def on_time_streaks(journal, ot_map, today):
    """
    (chuỗi hiện tại, kỷ lục) số ngày làm LIÊN TIẾP tan làm đúng giờ. Chỉ xét các ngày đã qua
    (hôm nay chưa xong). Ngày nghỉ / ngày không mở app thì bỏ qua, không làm đứt chuỗi.
    ot_map: {"YYYY-MM-DD": phút tăng ca} trong Lịch đi làm.
    """
    current = best = 0
    for d, rec in journal.items(end=today - timedelta(days=1)):
        status = leave_status(rec, (ot_map or {}).get(d.isoformat(), 0))
        if status is None:
            continue
        if status == LEAVE_ON_TIME:
            current += 1
            best = max(best, current)
        else:
            current = 0
    return current, best


def journal_summary(journal, ot_map, start, end):
    """Thống kê trong [start, end]: số ngày có mặt, đúng giờ, về muộn, về sớm, đến sớm, giờ đến sớm nhất,
    giờ về muộn nhất, giờ đến trung bình."""
    res = {"days": 0, "on_time": 0, "late": 0, "early_leave": 0, "early_arrival": 0,
           "earliest": None, "latest": None, "avg_arrival": None}
    arrivals = []
    for d, rec in journal.items(start, end):
        if not rec.get("work"):
            continue
        res["days"] += 1
        status = leave_status(rec, (ot_map or {}).get(d.isoformat(), 0))
        if status == LEAVE_ON_TIME:
            res["on_time"] += 1
        elif status == LEAVE_LATE:
            res["late"] += 1
        elif status == LEAVE_EARLY:
            res["early_leave"] += 1
        if is_early_arrival(rec):
            res["early_arrival"] += 1
        first, last = _hm(rec["first"]), _hm(rec["last"])
        arrivals.append(first)
        if res["earliest"] is None or first < _hm(res["earliest"]):
            res["earliest"] = rec["first"]
        if res["latest"] is None or last > _hm(res["latest"]):
            res["latest"] = rec["last"]
    if arrivals:
        res["avg_arrival"] = _fmt_hm(round(sum(arrivals) / len(arrivals)))
    return res
