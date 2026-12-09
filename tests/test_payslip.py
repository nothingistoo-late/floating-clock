"""
Kiểm thử Phiếu lương: số tiền bằng chữ, các khoản cộng / trừ khớp bộ tính lương, bảng chấm công, HTML.
"""
import copy
import unittest
from datetime import date

from app.config import DEFAULT_CONFIG
from app.core import payslip as ps
from app.core import work_calendar as wc
from app.core.salary_calculator import estimate_period_net


class MoneyInWordsTest(unittest.TestCase):
    def test_common_amounts(self):
        cases = {
            0: "Không đồng",
            5: "Năm đồng",
            15: "Mười lăm đồng",
            21: "Hai mươi mốt đồng",
            105: "Một trăm linh năm đồng",
            1_000_000: "Một triệu đồng",
            15_103_000: "Mười lăm triệu một trăm linh ba nghìn đồng",
            17_714_891: "Mười bảy triệu bảy trăm mười bốn nghìn tám trăm chín mươi mốt đồng",
            24_050_000: "Hai mươi tư triệu không trăm năm mươi nghìn đồng",
            1_000_000_000: "Một tỷ đồng",
        }
        for amount, words in cases.items():
            self.assertEqual(ps.money_in_words(amount), words, amount)

    def test_rounds_and_clamps(self):
        self.assertEqual(ps.money_in_words(999.6), "Một nghìn đồng")
        self.assertEqual(ps.money_in_words(-5), "Không đồng")


class BuildPayslipTest(unittest.TestCase):
    def setUp(self):
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        cfg["salary"].update({"enabled": True, "monthly": 18_000_000, "deduct_bhxh": True,
                              "tax": {"enabled": True, "dependents": 0}})
        wc.set_day_status(cfg, date(2026, 12, 3), "off")
        wc.set_day_work_hours(cfg, date(2026, 12, 4), 4)
        wc.set_ot_minutes(cfg, date(2026, 12, 1), 120)
        wc.set_day_status(cfg, date(2026, 12, 6), "work")          # Chủ nhật đi làm thêm
        wc.set_day_bonus(cfg, date(2026, 12, 5), 2_000_000, "Thưởng dự án")
        wc.set_day_penalty(cfg, date(2026, 12, 2), 100_000, "Đi trễ")
        self.cfg = cfg
        self.start, self.end = date(2026, 12, 1), date(2026, 12, 31)
        self.data = ps.build_payslip(self.start, self.end, cfg, "Tháng 12", today=date(2026, 12, 9))

    def test_matches_salary_engine(self):
        net = estimate_period_net(self.start, self.end, self.cfg)
        d = self.data
        self.assertAlmostEqual(d["gross"], net["gross"])
        self.assertAlmostEqual(d["net"], net["net"])
        self.assertAlmostEqual(sum(i["amount"] for i in d["income"]), d["gross"], places=2)
        self.assertAlmostEqual(d["gross"] - d["total_deduct"], d["net"], places=2)

    def test_items_and_sub_rows(self):
        names = [i["name"] for i in self.data["income"]]
        self.assertEqual(names, ["Lương theo ngày công", "Tăng ca / làm thêm", "Tiền thưởng"])
        ot = self.data["income"][1]
        self.assertAlmostEqual(sum(a for _t, a in ot["subs"]), ot["amount"], places=2)   # tách theo hệ số
        self.assertIn("Thưởng dự án", self.data["income"][2]["subs"][0][0])
        ded = [i["name"] for i in self.data["deductions"]]
        self.assertEqual(ded, ["Bảo hiểm bắt buộc (BHXH, BHYT, BHTN)", "Thuế thu nhập cá nhân", "Phạt / khấu trừ khác"])
        self.assertIn("Đi trễ", self.data["deductions"][2]["subs"][0][0])

    def test_attendance_rows(self):
        days = {r["day"]: r for r in self.data["days"]}
        self.assertEqual(len(days), 31)
        self.assertEqual(days[date(2026, 12, 3)]["kind"], "off")
        self.assertEqual(days[date(2026, 12, 4)]["workday"], 0.5)
        self.assertEqual(days[date(2026, 12, 6)]["kind"], "extra")
        self.assertEqual(days[date(2026, 12, 6)]["ot_mult"], 2.0)
        self.assertEqual(days[date(2026, 12, 13)]["kind"], "weekend")
        self.assertTrue(days[date(2026, 12, 10)]["future"])
        pay = wc.estimate_period_pay(self.start, self.end, self.cfg)
        self.assertAlmostEqual(self.data["totals"]["workdays"], pay["work_days"])
        self.assertTrue(self.data["provisional"])

    def test_html_escapes_and_has_both_pages(self):
        wc.set_day_penalty(self.cfg, date(2026, 12, 2), 100_000, "<script>x</script>")
        d = ps.build_payslip(self.start, self.end, self.cfg, "Tháng 12", today=date(2027, 1, 2))
        page = ps.render_payslip_html(d)
        self.assertIn("Phiếu lương tháng 12/2026", page)
        self.assertIn("Bảng chấm công tháng 12/2026", page)
        self.assertIn("THỰC LĨNH", page)
        self.assertNotIn("<script>x", page)
        self.assertIn(ps.fmt_vnd(d["net"]), page)

    def test_tax_off_and_no_bhxh(self):
        self.cfg["salary"]["tax"]["enabled"] = False
        self.cfg["salary"]["deduct_bhxh"] = False
        d = ps.build_payslip(self.start, self.end, self.cfg, "Tháng 12", today=date(2026, 12, 9))
        self.assertEqual([i["name"] for i in d["deductions"]], ["Phạt / khấu trừ khác"])


class HelpersTest(unittest.TestCase):
    def test_filename(self):
        self.assertEqual(ps.suggested_filename(date(2026, 12, 1), date(2026, 12, 31)), "Phieu-luong-12-2026.html")
        self.assertEqual(ps.suggested_filename(date(2026, 11, 10), date(2026, 12, 9)),
                         "Phieu-luong-10112026-09122026.html")


if __name__ == "__main__":
    unittest.main()
