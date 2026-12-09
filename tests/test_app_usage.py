"""
Kiểm thử "Lương của tôi đi đâu?": phân loại app / trang web, giờ được trả lương, lưu số liệu, bộ đếm nền.
"""
import json
import os
import shutil
import tempfile
import unittest
from datetime import date, datetime

from app.core import app_usage as au
from app.services.usage_tracker import UsageTracker


class ClassifyTest(unittest.TestCase):
    def test_browser_tabs(self):
        cases = {
            "(3) Facebook - Google Chrome": "Facebook",
            "Messenger | Facebook - Google Chrome": "Messenger",
            "Lofi beats - YouTube - Google Chrome": "YouTube",
            "Shopee Việt Nam | Mua và Bán - Cốc Cốc": "Shopee",
            "Tin mới - VnExpress": "Đọc báo",
            "Báo cáo tháng 11 - Google Trang tính": "Google Sheets",
            "ChatGPT": "ChatGPT",
            "Home / X": "X (Twitter)",
        }
        for title, label in cases.items():
            self.assertEqual(au.classify("C:/x/chrome.exe", title)[0], label, title)

    def test_vietnamese_sites(self):
        cases = {
            "Kết quả xổ số miền Bắc XSMB hôm nay - Google Chrome": ("Dò xổ số", au.CAT_FUN),
            "Tuyển dụng Kế toán | TopCV - Cốc Cốc": ("Tìm việc mới", au.CAT_FUN),
            "ShopeeFood - Đặt đồ ăn": ("Đặt đồ ăn", au.CAT_SHOP),
            "TikTok Shop | Mua sắm": ("TikTok Shop", au.CAT_SHOP),
            "Bảng giá | VNDIRECT": ("Xem chứng khoán", au.CAT_FUN),
            "Truyện tranh - TruyenQQ": ("Đọc truyện", au.CAT_FUN),
            "Ngoại hạng Anh | Bongdaplus": ("Xem bóng đá", au.CAT_FUN),
            "Nhà đất bán | Batdongsan.com.vn": ("Xem nhà đất", au.CAT_SHOP),
            "iPhone 17 | Thế Giới Di Động": ("Mua sắm", au.CAT_SHOP),
            "Báo Mới - Tin tức": ("Đọc báo", au.CAT_NEWS),
            "Thư Viện Pháp Luật": ("Tra cứu pháp luật", au.CAT_WORK),
            "Lương - MISA AMIS": ("MISA", au.CAT_WORK),
            "Vietcombank - Internet Banking": ("Ngân hàng", au.CAT_OTHER),
        }
        for title, expected in cases.items():
            self.assertEqual(au.classify("msedge.exe", title), expected, title)

    def test_site_name_at_end_wins(self):
        # Tên trang nằm cuối tiêu đề → tính theo trang đó, không theo chữ trong nội dung
        self.assertEqual(au.classify("chrome.exe", "Đơn Shopee tháng 11 - Google Trang tính")[0], "Google Sheets")
        self.assertEqual(au.classify("chrome.exe", "Học Google Sheets cơ bản - YouTube")[0], "YouTube")
        self.assertEqual(au.classify("chrome.exe", "Thế Giới Di Động báo lãi - VnExpress")[0], "Đọc báo")

    def test_whole_word_only(self):
        self.assertEqual(au.classify("chrome.exe", "HTML canvas tutorial"), au.UNKNOWN_WEB)
        self.assertEqual(au.classify("msedge.exe", "Thiết kế mới - Canva")[0], "Canva")

    def test_apps(self):
        self.assertEqual(au.classify(r"C:\Program Files\Microsoft Office\EXCEL.EXE", "Book1"), ("Excel", au.CAT_WORK))
        self.assertEqual(au.classify("Zalo.exe", "Zalo"), ("Zalo", au.CAT_CHAT))
        self.assertEqual(au.classify("misa.exe", "x"), ("Misa", au.CAT_OTHER))
        self.assertEqual(au.classify("ApplicationFrameHost.exe", "Cài đặt"), ("Cài đặt", au.CAT_OTHER))
        self.assertEqual(au.classify("", ""), au.UNKNOWN_APP)

    def test_lock_screen_not_counted(self):
        self.assertIsNone(au.classify("LockApp.exe", ""))

    def test_own_app_and_windows_shell_not_counted(self):
        self.assertIsNone(au.classify(au.SELF_EXE, ""))
        self.assertIsNone(au.classify(r"C:\Program Files\Floating Clock\FloatingClock.exe", "Floating Clock"))
        self.assertIsNone(au.classify("SearchHost.exe", "Tìm kiếm"))
        self.assertIsNone(au.classify("StartMenuExperienceHost.exe", "Start"))

    def test_common_tools_have_friendly_names(self):
        self.assertEqual(au.classify(r"C:\Windows\System32\mstsc.exe", "x - Remote Desktop Connection"),
                         ("Remote Desktop", au.CAT_WORK))
        self.assertEqual(au.classify("SnippingTool.exe", "Snipping Tool")[0], "Chụp màn hình")
        self.assertEqual(au.classify("PickerHost.exe", "Mở")[0], "File Explorer")

    def test_unknown_app_uses_exe_description(self):
        desc = {r"C:\x\abcxyz.exe": "Microsoft® Phần mềm Kế Toán ABC"}
        self.assertEqual(au.classify(r"C:\x\abcxyz.exe", "t", desc.get), ("Phần mềm Kế Toán ABC", au.CAT_OTHER))
        self.assertEqual(au.classify(r"C:\x\noinfo.exe", "t", desc.get), ("Noinfo", au.CAT_OTHER))
        self.assertEqual(au.classify(r"C:\x\boom.exe", "t", lambda _p: 1 / 0), ("Boom", au.CAT_OTHER))


class PaidMomentTest(unittest.TestCase):
    def at(self, hm, **kw):
        h, m = map(int, hm.split(":"))
        return au.is_paid_moment(datetime(2026, 12, 8, h, m), "08:30", "17:45:00", "12:00", "13:15", **kw)

    def test_work_hours_minus_lunch(self):
        self.assertFalse(self.at("08:29"))
        self.assertTrue(self.at("08:30"))
        self.assertTrue(self.at("11:59"))
        self.assertFalse(self.at("12:30"))
        self.assertTrue(self.at("13:15"))
        self.assertTrue(self.at("17:44"))
        self.assertFalse(self.at("17:45"))

    def test_day_off_and_overtime(self):
        self.assertFalse(self.at("10:00", workday=False))
        self.assertTrue(self.at("20:00", ot_active=True))
        self.assertTrue(self.at("10:00", workday=False, ot_active=True))

    def test_bad_times_fall_back(self):
        self.assertTrue(au.is_paid_moment(datetime(2026, 12, 8, 9, 0), "x", None, "", "25:00"))


class UsageStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.path = os.path.join(self.tmp, "usage.json")

    def test_add_summarize_save_load(self):
        st = au.UsageStore(self.path)
        st.add(date(2026, 12, 8), "Excel", au.CAT_WORK, 3600)
        st.add(date(2026, 12, 8), "Facebook", au.CAT_FUN, 900)
        st.add(date(2026, 12, 7), "Facebook", au.CAT_FUN, 600)
        st.add(date(2026, 12, 7), "Zalo", au.CAT_CHAT, 0)   # 0 giây → bỏ qua
        self.assertTrue(st.save())
        again = au.UsageStore(self.path)
        self.assertEqual(again.summarize(date(2026, 12, 8), date(2026, 12, 8)),
                         [("Excel", au.CAT_WORK, 3600), ("Facebook", au.CAT_FUN, 900)])
        self.assertEqual(again.summarize(date(2026, 12, 1), date(2026, 12, 8))[1], ("Facebook", au.CAT_FUN, 1500))

    def test_prune_old_days(self):
        st = au.UsageStore(self.path, keep_days=30)
        st.add("2026-01-01", "Old", au.CAT_OTHER, 100)
        st.add("2026-12-08", "New", au.CAT_OTHER, 100)
        st._prune(today=date(2026, 12, 8))
        self.assertEqual(list(st.days), ["2026-12-08"])
        self.assertNotIn("Old", st.cats)

    def test_garbage_file(self):
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump({"days": {"2026-12-08": {"A": "x", "B": -5, "C": 99999999, "D": 120}, "bad": 5}}, f)
        st = au.UsageStore(self.path)
        self.assertEqual(st.days, {"2026-12-08": {"D": 120.0}})
        with open(self.path, "w", encoding="utf-8") as f:
            f.write("{broken")
        self.assertEqual(au.UsageStore(self.path).days, {})

    def test_helpers(self):
        self.assertEqual(au.period_range("week", date(2026, 12, 8)), (date(2026, 12, 2), date(2026, 12, 8)))
        self.assertEqual(au.period_range("month", date(2026, 12, 8)), (date(2026, 12, 1), date(2026, 12, 8)))
        self.assertEqual(au.fmt_duration(3725), "1g02p")
        self.assertEqual(au.fmt_duration(45), "45 giây")
        self.assertEqual(au.fmt_money(au.money_for(3600, 2000)), "120.000đ")
        self.assertIsNone(au.money_for(60, 0))
        rows = [("Excel", au.CAT_WORK, 9000), ("Shopee", au.CAT_SHOP, 300), ("Facebook", au.CAT_FUN, 200)]
        self.assertEqual(au.top_slack(rows), ("Shopee", 300))
        self.assertIsNone(au.top_slack([("Excel", au.CAT_WORK, 9000)]))


class FakeClock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


class UsageTrackerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.store = au.UsageStore(os.path.join(self.tmp, "u.json"))
        self.clock = FakeClock()
        self.window = ("chrome.exe", "Facebook")
        self.idle = 0.0
        self.cfg = {"usage_tracking": {"enabled": True, "idle_min": 3}}
        self.tr = UsageTracker(self.cfg, store=self.store, probe=lambda: self.window,
                               idle_probe=lambda: self.idle, clock=self.clock)
        self.now = datetime(2026, 12, 8, 10, 0)

    def run_for(self, seconds, paid=True, step=1):
        for _ in range(int(seconds / step)):
            self.clock.t += step
            self.tr.tick(self.now, paid)

    def today(self):
        return dict((label, sec) for label, _, sec in self.store.summarize(self.now.date(), self.now.date()))

    def test_counts_paid_time_only(self):
        self.run_for(60)
        self.run_for(60, paid=False)
        self.assertAlmostEqual(self.today()["Facebook"], 60, delta=5)

    def test_disabled_counts_nothing(self):
        self.cfg["usage_tracking"]["enabled"] = False
        self.run_for(60)
        self.assertEqual(self.today(), {})

    def test_idle_stops_counting_except_video(self):
        self.idle = 600
        self.run_for(60)
        self.assertEqual(self.today(), {})
        self.window = ("chrome.exe", "Phim hay - YouTube")
        self.run_for(60)
        self.assertAlmostEqual(self.today()["YouTube"], 60, delta=5)

    def test_sleep_gap_counts_one_step(self):
        self.run_for(5, step=5)
        self.clock.t += 3600          # máy ngủ 1 tiếng
        self.tr.tick(self.now, True)
        self.assertLessEqual(self.today()["Facebook"], 15)

    def test_own_window_counts_only_playing_video(self):
        self.window = (au.SELF_EXE, "")
        self.run_for(30)
        self.assertEqual(self.today(), {})                     # bấm vào đồng hồ → không tính
        playing = [True]
        self.tr._self_activity = lambda: ("YouTube", au.CAT_FUN) if playing[0] else None
        self.run_for(30)
        playing[0] = False
        self.run_for(30)
        self.assertAlmostEqual(self.today()["YouTube"], 30, delta=5)

    def test_lazy_paid_check_and_flush(self):
        calls = []
        for _ in range(100):
            self.clock.t += 0.05
            self.tr.tick(self.now, lambda: calls.append(1) or True)
        self.assertLessEqual(len(calls), 2)   # 5 giây mới hỏi 1 lần, không phải mỗi vòng lặp
        self.run_for(70)
        self.assertTrue(os.path.exists(self.store.path))   # đã tự ghi file sau ~1 phút


    def test_slack_alert_after_continuous_scrolling(self):
        self.cfg["usage_tracking"]["slack_alert_min"] = 5
        self.run_for(4 * 60, step=5)
        self.assertIsNone(self.tr.pop_slack_alert())
        self.window = ("zalo.exe", "Zalo")            # ghé Zalo 30 giây → chưa tính là dứt
        self.run_for(30, step=5)
        self.window = ("chrome.exe", "Facebook")
        self.run_for(70, step=5)
        alert = self.tr.pop_slack_alert()
        self.assertEqual(alert[0], "Facebook")
        self.assertGreaterEqual(alert[1], 5 * 60)
        self.assertIsNone(self.tr.pop_slack_alert())   # lấy rồi là xóa
        self.run_for(4 * 60, step=5)
        self.assertIsNone(self.tr.pop_slack_alert())   # chưa tới mốc 10 phút
        self.run_for(60, step=5)
        self.assertIsNotNone(self.tr.pop_slack_alert())

    def test_slack_alert_resets_on_work_idle_or_off(self):
        self.cfg["usage_tracking"]["slack_alert_min"] = 5
        self.run_for(4 * 60, step=5)
        self.window = ("excel.exe", "Book1")            # làm việc hẳn > 1 phút → đếm lại từ đầu
        self.run_for(90, step=5)
        self.window = ("chrome.exe", "Facebook")
        self.run_for(4 * 60, step=5)
        self.assertIsNone(self.tr.pop_slack_alert())
        self.run_for(60, paid=False, step=5)          # hết giờ làm → đếm lại
        self.run_for(4 * 60, step=5)
        self.assertIsNone(self.tr.pop_slack_alert())
        self.cfg["usage_tracking"]["slack_alert"] = False
        self.run_for(10 * 60, step=5)
        self.assertIsNone(self.tr.pop_slack_alert())

    def test_slack_alert_minutes_clamped(self):
        self.cfg["usage_tracking"]["slack_alert_min"] = "abc"
        self.assertEqual(self.tr.slack_alert_minutes(), 15)
        self.cfg["usage_tracking"]["slack_alert_min"] = 1
        self.assertEqual(self.tr.slack_alert_minutes(), 5)


if __name__ == "__main__":
    unittest.main()
