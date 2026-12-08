"""
Kiểm thử Heo đất mục tiêu (lương kiếm được theo kỳ, tiến độ, ước tính) và Hồ sơ công sở
(sổ giờ đến / về, chuỗi tan làm đúng giờ, huy hiệu).
"""
import copy
import os
import shutil
import tempfile
import unittest
from datetime import date, datetime, timedelta

from app.config import DEFAULT_CONFIG
from app.core import savings_goals as sg
from app.core import work_journal as wj
from app.core import work_profile as wp
from app.core.app_usage import CAT_FUN, CAT_WORK, UsageStore
from app.core.work_calendar import (
    STATUS_OFF, STATUS_WORK, estimate_period_pay, get_salary_period, set_day_bonus, set_day_status,
    set_day_work_hours, set_ot_minutes, summarize_days,
)
from app.services.journal_tracker import JournalTracker


def make_config(monthly=22_000_000):
    cfg = copy.deepcopy(DEFAULT_CONFIG)
    cfg["salary"]["enabled"] = True
    cfg["salary"]["monthly"] = monthly
    cfg["salary"]["work_weekdays"] = [0, 1, 2, 3, 4]
    cfg["salary"]["calc_cycle"] = "calendar_month"
    return cfg


def prev_month(today):
    end = today.replace(day=1) - timedelta(days=1)
    return end.replace(day=1), end


def workdays_before(today, n):
    """n ngày làm (T2–T6) gần nhất trước hôm nay, cũ → mới."""
    out, d = [], today - timedelta(days=1)
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return list(reversed(out))


class TempDirTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


# ====================================================================
# Heo đất mục tiêu
# ====================================================================
class GoalCleanTest(unittest.TestCase):
    def test_new_goal_and_clean(self):
        g = sg.new_goal("  iPhone   17  ", 25_000_000, pct=150, saved=-5, today=date(2026, 1, 2))
        self.assertEqual(g["name"], "iPhone 17")
        self.assertEqual(g["pct"], 100)            # kẹp 1..100
        self.assertEqual(g["saved"], 0)
        self.assertEqual(g["start"], "2026-01-02")
        self.assertEqual(g["done"], "")

    def test_invalid_goal(self):
        with self.assertRaises(ValueError):
            sg.new_goal("", 1000)
        with self.assertRaises(ValueError):
            sg.new_goal("Xe", 0)
        self.assertIsNone(sg.clean_goal("rác"))
        self.assertIsNone(sg.clean_goal({"name": "A", "price": 5, "start": "hỏng"}))

    def test_get_save_goals_skip_garbage(self):
        cfg = make_config()
        cfg["goals"]["items"] = [{"name": "A", "price": 100, "start": "2026-01-01"}, 5, {"name": ""}]
        goals = sg.get_goals(cfg)
        self.assertEqual(len(goals), 1)
        sg.save_goals(cfg, goals + ["x"])
        self.assertEqual(len(cfg["goals"]["items"]), 1)

    def test_limits(self):
        self.assertEqual(sg.max_goals(False), 1)
        self.assertEqual(sg.max_goals(True), 5)


class EarnedTest(unittest.TestCase):
    def setUp(self):
        self.cfg = make_config()
        self.today = date.today()

    def test_full_period_matches_estimate(self):
        start, end = prev_month(self.today)
        set_ot_minutes(self.cfg, start + timedelta(days=(7 - start.weekday()) % 7), 120)
        set_day_bonus(self.cfg, end, 500_000, "Thưởng")
        self.assertAlmostEqual(sg.earned_between(start, end, self.cfg),
                               estimate_period_pay(start, end, self.cfg)["total"], places=2)

    def test_partial_period_uses_full_period_daily_rate(self):
        start, end = prev_month(self.today)
        mid = start + timedelta(days=9)
        full_std = summarize_days(start, end, self.cfg)["standard"]
        paid = summarize_days(start, mid, self.cfg)["paid"]
        self.assertAlmostEqual(sg.earned_between(start, mid, self.cfg), 22_000_000 / full_std * paid, places=2)

    def test_across_periods_sums_each_period(self):
        p_start, p_end = prev_month(self.today)
        c_start = p_end + timedelta(days=1)
        mid = c_start + timedelta(days=3)
        both = sg.earned_between(p_start, mid, self.cfg)
        self.assertAlmostEqual(both, sg.earned_between(p_start, p_end, self.cfg)
                               + sg.earned_between(c_start, mid, self.cfg), places=2)
        self.assertAlmostEqual(sg.earned_between(p_start, p_end, self.cfg), 22_000_000, places=2)

    def test_day_off_reduces(self):
        start, end = prev_month(self.today)
        day = next(start + timedelta(days=i) for i in range(10) if (start + timedelta(days=i)).weekday() < 5)
        set_day_status(self.cfg, day, STATUS_OFF)
        self.assertLess(sg.earned_between(start, end, self.cfg), 22_000_000)

    def test_empty_range(self):
        self.assertEqual(sg.earned_between(self.today, self.today - timedelta(days=1), self.cfg), 0.0)


class GoalProgressTest(unittest.TestCase):
    def setUp(self):
        self.cfg = make_config()
        self.cfg["salary"]["deduct_bhxh"] = False   # tỷ lệ thực nhận = 1 → số tròn dễ kiểm
        self.today = date.today()
        self.clock_t = [0.0]
        self.gp = sg.GoalProgress(self.cfg, clock=lambda: self.clock_t[0])

    def test_offset_on_start_day(self):
        g = sg.new_goal("Đà Lạt", 5_000_000, pct=50, saved=1_000_000, today=self.today, offset=200_000)
        info = {"daily_gross": 500_000, "penalty_today": 0, "daily_rate": 1_000_000}
        p = self.gp.progress(g, self.today, info)
        # 1tr có sẵn + 50% × (500k − 200k đã chạy trước lúc đặt)
        self.assertAlmostEqual(p["amount"], 1_150_000)
        self.assertAlmostEqual(p["fraction"], 1_150_000 / 5_000_000)
        # còn 3.85tr, mỗi ngày 500k → 8 ngày (làm tròn lên)
        self.assertEqual(p["eta"], 8)

    def test_past_days_counted_and_capped(self):
        start, _end = prev_month(self.today)
        g = sg.new_goal("Xe", 1_000_000, pct=100, today=start)
        p = self.gp.progress(g, self.today, {"daily_gross": 0, "daily_rate": 1})
        self.assertEqual(p["fraction"], 1.0)
        self.assertEqual(p["amount"], 1_000_000)   # kẹp theo giá
        self.assertEqual(p["eta"], 0)

    def test_cache_refreshes_after_timeout(self):
        start, _end = prev_month(self.today)
        g = sg.new_goal("Xe", 10**9, pct=100, today=start)
        first = self.gp.progress(g, self.today, {})["amount"]
        set_day_bonus(self.cfg, start, 1_000_000, "Thưởng")
        self.assertEqual(self.gp.progress(g, self.today, {})["amount"], first)        # còn trong cache
        self.clock_t[0] += sg.GoalProgress.CACHE_SEC + 1
        self.assertAlmostEqual(self.gp.progress(g, self.today, {})["amount"], first + 1_000_000)

    def test_future_goal_and_no_rate(self):
        g = sg.new_goal("Sau", 100, today=self.today + timedelta(days=3))
        p = self.gp.progress(g, self.today, {"daily_gross": 999})
        self.assertEqual(p["amount"], 0)
        self.assertIsNone(sg.eta_workdays(sg.new_goal("A", 100), 0, 0))


class TakeHomeTest(unittest.TestCase):
    def setUp(self):
        self.cfg = make_config()
        self.today = date.today()
        self.gp = sg.GoalProgress(self.cfg, clock=lambda: 0.0)

    def test_ratio_follows_bhxh_and_tax_settings(self):
        start, end = prev_month(self.today)
        self.assertAlmostEqual(sg.take_home_ratio(start, end, self.cfg), 1 - 0.105, places=3)
        self.cfg["salary"]["tax"] = {"enabled": True}
        with_tax = sg.take_home_ratio(start, end, self.cfg)
        self.assertLess(with_tax, 1 - 0.105)          # 22tr có thuế TNCN
        self.cfg["salary"]["deduct_bhxh"] = False
        self.cfg["salary"]["tax"] = {"enabled": False}
        self.assertEqual(sg.take_home_ratio(start, end, self.cfg), 1.0)

    def test_net_breakdown_and_progress(self):
        start, end = prev_month(self.today)
        set_day_status(self.cfg, end if end.weekday() < 5 else end - timedelta(days=2), STATUS_OFF)
        money = sg.earned_breakdown(start, end, self.cfg, with_net=True)
        ratio = sg.take_home_ratio(start, end, self.cfg)
        self.assertAlmostEqual(money["net"], money["total"] * ratio, places=2)
        g = sg.new_goal("Xe", 10**9, pct=10, today=start)
        info = {"daily_gross": 1_000_000, "daily_rate": 1_000_000}
        p = self.gp.progress(g, self.today, info)
        today_part = 1_000_000 * self.gp.ratio(self.today)
        past = sg.earned_breakdown(start, self.today - timedelta(days=1), self.cfg, with_net=True)["net"]
        self.assertAlmostEqual(p["earned"], past + today_part, places=2)
        self.assertAlmostEqual(self.gp.today_take_home(self.today, info), today_part, places=2)

    def test_penalty_not_scaled(self):
        info = {"daily_gross": 1_000_000, "penalty_today": 100_000}
        self.assertAlmostEqual(sg.today_earned(info, 0.8), 700_000)
        self.assertEqual(sg.today_earned({"daily_gross": 50, "penalty_today": 100}), 0.0)


class GoalPctAndEditTest(unittest.TestCase):
    def setUp(self):
        self.today = date(2026, 12, 8)

    def goals(self, *pcts, done_first=False):
        out = [sg.new_goal(f"G{i}", 1_000_000, pct=p, today=self.today) for i, p in enumerate(pcts)]
        if done_first:
            out[0]["done"] = "2026-12-01"
        return out

    def test_pct_in_use_counts_running_only(self):
        gs = self.goals(30, 50, 40)
        self.assertEqual(sg.pct_in_use(gs, True), 120)           # dữ liệu cũ quá 100% vẫn đếm đúng
        self.assertEqual(sg.pct_left(gs, True), 0)
        self.assertEqual(sg.pct_in_use(gs, False), 30)           # bản miễn phí: chỉ mục tiêu đầu chạy
        self.assertEqual(sg.pct_left(gs, True, exclude_id=gs[1]["id"]), 30)
        gs = self.goals(60, 20, done_first=True)
        self.assertEqual(sg.pct_in_use(gs, True), 20)            # mục tiêu đã đầy không tính
        self.assertEqual([g["name"] for g in sg.running_goals(gs, False)], ["G1"])

    def test_update_name_price_keeps_progress(self):
        g = sg.new_goal("Xe", 5_000_000, pct=20, saved=100, today=date(2026, 11, 1), offset=50)
        new = sg.update_goal(g, "Xe máy", 6_000_000, 20, current_amount=1_234_567, in_heo=None,
                             today=self.today, offset=999)
        self.assertEqual((new["name"], new["price"]), ("Xe máy", 6_000_000))
        self.assertEqual((new["saved"], new["start"], new["offset"]), (100, "2026-11-01", 50))
        self.assertEqual(new["id"], g["id"])

    def test_change_pct_rebases_without_losing_money(self):
        g = sg.new_goal("Xe", 5_000_000, pct=20, saved=100, today=date(2026, 11, 1))
        new = sg.update_goal(g, "Xe", 5_000_000, 35, current_amount=1_234_567.4, today=self.today, offset=321)
        self.assertEqual(new["pct"], 35)
        self.assertEqual(new["saved"], 1_234_567)                # chốt sổ số đang có
        self.assertEqual((new["start"], new["offset"]), ("2026-12-08", 321))
        # Ngay lúc sửa, số trong heo không đổi
        self.assertAlmostEqual(sg.goal_amount(new, 0), 1_234_567)

    def test_edit_amount_and_extra(self):
        g = sg.new_goal("Xe", 9_000_000, pct=20, today=date(2026, 11, 1))
        new = sg.update_goal(g, "Xe", 9_000_000, 20, current_amount=2_000_000, in_heo=1_500_000, extra=500_000,
                             today=self.today)
        self.assertEqual((new["saved"], new["start"]), (2_000_000, "2026-12-08"))
        new = sg.update_goal(g, "Xe", 9_000_000, 20, current_amount=2_000_000, extra=3_000_000, today=self.today)
        self.assertEqual(new["saved"], 5_000_000)
        same = sg.update_goal(g, "Xe", 9_000_000, 20, current_amount=2_000_000.3, in_heo=2_000_000,
                              today=self.today)
        self.assertEqual(same["start"], "2026-11-01")            # gõ lại đúng số cũ → không chốt sổ
        with self.assertRaises(ValueError):
            sg.update_goal(g, "", 9_000_000, 20, current_amount=0)


# ====================================================================
# Sổ giờ đến / về
# ====================================================================
class JournalTest(TempDirTest):
    def setUp(self):
        super().setUp()
        self.path = os.path.join(self.tmp, "j.json")
        self.j = wj.WorkJournal(self.path)

    def rec(self, day, hm, dep="17:45", start="08:30", work=True):
        h, m = map(int, hm.split(":"))
        self.j.record(datetime.combine(day, datetime.min.time()).replace(hour=h, minute=m), start, dep, work)

    def test_first_last_and_night_ignored(self):
        d = date(2026, 3, 2)
        self.rec(d, "02:10")                  # thức khuya → không tính là đến
        self.rec(d, "08:12")
        self.rec(d, "12:00")
        self.rec(d, "13:20")                  # nghỉ trưa 80 phút trước giờ về → vẫn là 1 buổi
        self.rec(d, "17:50")
        r = self.j.get(d)
        self.assertEqual((r["first"], r["last"]), ("08:12", "17:50"))
        self.assertEqual(wj.leave_status(r), wj.LEAVE_ON_TIME)
        self.assertTrue(wj.is_early_arrival(r))

    def test_evening_home_use_closes_day(self):
        d = date(2026, 3, 3)
        self.rec(d, "08:40")
        self.rec(d, "17:52")
        self.rec(d, "21:30")                  # tối về nhà mở máy
        self.rec(d, "22:00")
        r = self.j.get(d)
        self.assertEqual(r["last"], "17:52")
        self.assertTrue(r["closed"])
        self.assertFalse(wj.is_early_arrival(r))

    def test_long_meeting_then_back_at_departure(self):
        d = date(2026, 3, 4)
        self.rec(d, "08:30")
        self.rec(d, "16:55")
        self.rec(d, "17:50")                  # họp 55 phút, quay lại ngay giờ về → không chốt sớm
        self.assertEqual(self.j.get(d)["last"], "17:50")

    def test_late_and_early_status(self):
        self.assertEqual(wj.leave_status({"work": True, "last": "19:00", "dep": "17:45"}), wj.LEAVE_LATE)
        self.assertEqual(wj.leave_status({"work": True, "last": "16:00", "dep": "17:45"}), wj.LEAVE_EARLY)
        self.assertEqual(wj.leave_status({"work": True, "last": "17:50", "dep": "17:45"}, ot_minutes=30),
                         wj.LEAVE_LATE)
        self.assertIsNone(wj.leave_status({"work": False, "last": "17:50", "dep": "17:45"}))

    def test_save_load_roundtrip_and_garbage(self):
        d = date.today()
        self.rec(d, "08:00")
        self.j.save()
        j2 = wj.WorkJournal(self.path)
        self.assertEqual(j2.get(d)["first"], "08:00")
        with open(self.path, "w", encoding="utf-8") as f:
            f.write('{"days": {"hỏng": {}, "2026-01-01": {"first": "25:00", "last": "x"}}}')
        self.assertEqual(wj.WorkJournal(self.path).days, {})

    def test_streaks_skip_missing_days(self):
        today = date.today()
        days = workdays_before(today, 8)
        for i, d in enumerate(days):
            if i == 3:
                continue                       # không mở app hôm đó → bỏ qua, không đứt chuỗi
            self.rec(d, "08:20")
            self.rec(d, "19:30" if i == 1 else "17:48")
        cur, best = wj.on_time_streaks(self.j, {}, today)
        self.assertEqual((cur, best), (5, 5))  # đứt ở ngày thứ 2 (về muộn), sau đó 5 ngày đúng giờ


class JournalTrackerTest(TempDirTest):
    def test_tick_samples_when_active(self):
        j = wj.WorkJournal(os.path.join(self.tmp, "j.json"))
        t = [0.0]
        idle = [5.0]
        tr = JournalTracker({}, journal=j, idle_probe=lambda: idle[0], clock=lambda: t[0])
        sched = lambda: ("08:30", "17:45", True)
        tr.tick(datetime(2026, 3, 2, 8, 5), sched)
        idle[0] = 600                           # rời máy → không ghi
        t[0] += 31
        tr.tick(datetime(2026, 3, 2, 9, 0), sched)
        self.assertEqual(j.get(date(2026, 3, 2))["last"], "08:05")
        tr.set_enabled(False)
        idle[0] = 1
        t[0] += 31
        tr.tick(datetime(2026, 3, 2, 10, 0), sched)
        self.assertEqual(j.get(date(2026, 3, 2))["last"], "08:05")
        self.assertTrue(os.path.exists(os.path.join(self.tmp, "j.json")))   # tắt → ghi file luôn


# ====================================================================
# Hồ sơ công sở & huy hiệu
# ====================================================================
class BadgeTest(TempDirTest):
    def setUp(self):
        super().setUp()
        self.cfg = make_config()
        self.today = date.today()
        self.j = wj.WorkJournal(os.path.join(self.tmp, "j.json"))

    def fill(self, days, first="08:20", last="17:50"):
        for d in days:
            for hm in (first, last):
                h, m = map(int, hm.split(":"))
                self.j.record(datetime.combine(d, datetime.min.time()).replace(hour=h, minute=m),
                              "08:30", "17:45", True)

    def test_fresh_install_has_no_badges(self):
        self.assertEqual(wp.evaluate_badges(self.cfg, self.j, None, self.today), set())

    def test_journal_badges(self):
        self.fill(workdays_before(self.today, 10), first="08:10")   # sớm 20 phút ≥ 15 phút
        got = wp.evaluate_badges(self.cfg, self.j, None, self.today)
        self.assertIn("early_bird", got)
        self.assertIn("on_time_5", got)
        self.assertNotIn("on_time_20", got)
        self.assertNotIn("loyal_30", got)

    def test_ot_and_money_badges(self):
        days = workdays_before(self.today, 6)
        for d in days[:5]:
            set_ot_minutes(self.cfg, d, 130)
        set_day_bonus(self.cfg, days[0], 300_000, "Thưởng nóng")
        got = wp.evaluate_badges(self.cfg, None, None, self.today)
        self.assertIn("bonus", got)
        self.assertNotIn("night_owl", got)     # chưa ngày nào ≥ 3 giờ
        set_ot_minutes(self.cfg, days[5], 200)
        got = wp.evaluate_badges(self.cfg, None, None, self.today)
        self.assertIn("night_owl", got)
        months = {d.strftime("%Y-%m") for d in days}
        if len(months) == 1:                   # 5×130 + 200 = 850 phút cùng 1 tháng
            self.assertIn("ot_10h", got)

    def test_night_owl_ignores_full_weekend_shift(self):
        # Đi làm cả ngày Chủ nhật 12 tiếng (lưu 720 phút tăng ca) → "Chiến binh cuối tuần", KHÔNG phải "Cú đêm"
        sun = self.today - timedelta(days=(self.today.weekday() + 1) % 7 or 7)
        set_day_status(self.cfg, sun, STATUS_WORK)
        set_ot_minutes(self.cfg, sun, 720)
        got = wp.evaluate_badges(self.cfg, None, None, self.today)
        self.assertIn("weekend", got)
        self.assertNotIn("night_owl", got)
        set_ot_minutes(self.cfg, workdays_before(self.today, 1)[0], 180)   # ở lại 3 tiếng ngày thường
        self.assertIn("night_owl", wp.evaluate_badges(self.cfg, None, None, self.today))

    def test_ot_month_counts_extra_days_like_payroll(self):
        start, end = prev_month(self.today)
        suns = [start + timedelta(days=i) for i in range((end - start).days + 1)
                if (start + timedelta(days=i)).weekday() == 6][:2]
        for d in suns:
            set_day_status(self.cfg, d, STATUS_WORK)      # làm thêm, chưa nhập phút → bảng lương tính cả ngày
        self.assertGreaterEqual(summarize_days(start, end, self.cfg)["ot_minutes"], 600)
        self.assertIn("ot_10h", wp.evaluate_badges(self.cfg, None, None, self.today))
        # Phút tăng ca còn lưu ở ngày đã sửa thành nghỉ → bảng lương không tính, huy hiệu cũng không
        cfg = make_config()
        off_day = workdays_before(self.today, 1)[0]
        set_ot_minutes(cfg, off_day, 700)
        set_day_status(cfg, off_day, STATUS_OFF)
        got = wp.evaluate_badges(cfg, None, None, self.today)
        self.assertNotIn("ot_10h", got)
        self.assertNotIn("night_owl", got)

    def test_journal_follows_current_calendar(self):
        days = workdays_before(self.today, 6)
        self.fill(days)
        rec = self.j.days[days[2].isoformat()]
        rec["last"] = "15:00"                              # hôm đó về sớm (nghỉ nửa ngày)
        self.assertNotIn("on_time_5", wp.evaluate_badges(self.cfg, self.j, None, self.today))
        set_day_status(self.cfg, days[2], STATUS_OFF)      # sau đó ghi nghỉ vào Lịch đi làm
        got = wp.evaluate_badges(self.cfg, self.j, None, self.today)
        self.assertIn("on_time_5", got)
        stats = wp.collect_stats(min(days), self.today, self.cfg, self.j, None, today=self.today)
        self.assertEqual(stats["journal"]["days"], 5)       # ngày nghỉ không tính "có mặt"

    def test_short_day_moves_departure(self):
        d = workdays_before(self.today, 1)[0]
        self.fill([d], last="16:50")
        view = wp.CalendarJournalView(self.j, self.cfg)
        self.assertEqual(wj.leave_status(view.items()[0][1]), wj.LEAVE_EARLY)
        set_day_work_hours(self.cfg, d, 7)                 # ngày đó chỉ làm 7 / 8 tiếng → tan làm 16:45
        rec = view.items()[0][1]
        self.assertEqual(rec["dep"], "16:45")
        self.assertEqual(wj.leave_status(rec), wj.LEAVE_ON_TIME)
        self.assertEqual(self.j.days[d.isoformat()]["dep"], "17:45")   # sổ gốc không bị sửa

    def test_view_keeps_raw_when_salary_off(self):
        d = workdays_before(self.today, 1)[0]
        self.fill([d])
        set_day_status(self.cfg, d, STATUS_OFF)
        self.cfg["salary"]["enabled"] = False
        self.assertTrue(wp.CalendarJournalView(self.j, self.cfg).items()[0][1]["work"])
        self.assertEqual(wj.shift_hm("17:45", -60), "16:45")
        self.assertEqual(wj.shift_hm("00:10", -60), "00:00")
        self.assertEqual(wj.shift_hm("hỏng", 5), "hỏng")

    def test_weekend_badge(self):
        sat = self.today - timedelta(days=(self.today.weekday() - 5) % 7 or 7)
        set_day_status(self.cfg, sat, STATUS_WORK)
        self.assertIn("weekend", wp.evaluate_badges(self.cfg, None, None, self.today))

    def test_full_attendance_needs_journal(self):
        p_start, p_end, _ = get_salary_period(self.today, self.cfg)
        prev_end = p_start - timedelta(days=1)
        prev_start = get_salary_period(prev_end, self.cfg)[0]
        self.assertNotIn("full_attendance", wp.evaluate_badges(self.cfg, self.j, None, self.today))
        workdays = [prev_start + timedelta(days=i) for i in range((prev_end - prev_start).days + 1)]
        self.fill([d for d in workdays if d.weekday() < 5])
        self.assertIn("full_attendance", wp.evaluate_badges(self.cfg, self.j, None, self.today))

    def test_usage_and_goal_badges(self):
        store = UsageStore(os.path.join(self.tmp, "u.json"))
        y = self.today - timedelta(days=1)
        store.add(y, "Excel", CAT_WORK, 5 * 3600)
        store.add(y - timedelta(days=1), "Facebook", CAT_FUN, 2.5 * 3600)
        store.add(self.today, "Excel", CAT_WORK, 6 * 3600)   # hôm nay chưa xong → không tính
        g = sg.new_goal("Xe", 100)
        g["done"] = self.today.isoformat()
        sg.save_goals(self.cfg, [g])
        got = wp.evaluate_badges(self.cfg, None, store, self.today)
        self.assertTrue({"focus", "slacker", "goal_done"} <= got)

    def test_unlock_persists_once(self):
        set_day_bonus(self.cfg, self.today - timedelta(days=2), 100_000)
        self.assertEqual(wp.unlock_new_badges(self.cfg, None, None, self.today), ["bonus"])
        self.assertEqual(wp.unlock_new_badges(self.cfg, None, None, self.today), [])
        self.assertEqual(wp.unlocked_badges(self.cfg), {"bonus": self.today.isoformat()})
        self.cfg["profile"]["badges"]["không_có"] = "x"
        self.assertNotIn("không_có", wp.unlocked_badges(self.cfg))

    def test_collect_stats(self):
        days = workdays_before(self.today, 3)
        self.fill(days)
        set_ot_minutes(self.cfg, days[0], 90)
        start = min(days)
        s = wp.collect_stats(start, self.today, self.cfg, self.j, None, today_earned=123.0, today=self.today)
        self.assertEqual(s["ot_minutes"], 90)
        self.assertGreater(s["ot_money"], 0)
        self.assertGreater(s["earned"], 123.0)
        self.assertEqual(s["journal"]["days"], 3)
        self.assertEqual(s["journal"]["on_time"], 2)   # ngày có tăng ca tính là về muộn
        self.assertEqual(s["journal"]["avg_arrival"], "08:20")

    def test_period_bounds(self):
        t = date(2026, 5, 17)
        self.assertEqual(wp.period_bounds("month", t), (date(2026, 5, 1), t))
        self.assertEqual(wp.period_bounds("year", t), (date(2026, 1, 1), t))
        self.assertEqual(wp.period_bounds("all", t)[0], t - timedelta(days=wp.HISTORY_DAYS))


if __name__ == "__main__":
    unittest.main()
