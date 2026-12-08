"""Kiểm thử thuế TNCN lũy tiến (app/core/tax_calculator.py)."""
import unittest

from app.core.tax_calculator import (
    DEFAULT_TAX_BRACKETS,
    brackets_to_config,
    compute_income_tax,
    describe_brackets,
    get_tax_settings,
    normalize_brackets,
    parse_brackets,
    progressive_tax,
)


def _config(**tax):
    return {"salary": {"tax": {"enabled": True, **tax}}}


class ProgressiveTaxTest(unittest.TestCase):
    def test_zero_and_negative_taxable(self):
        self.assertEqual(progressive_tax(0, DEFAULT_TAX_BRACKETS), (0.0, []))
        self.assertEqual(progressive_tax(-5_000_000, DEFAULT_TAX_BRACKETS), (0.0, []))

    def test_first_bracket_only(self):
        tax, parts = progressive_tax(8_000_000, DEFAULT_TAX_BRACKETS)
        self.assertAlmostEqual(tax, 400_000)
        self.assertEqual(len(parts), 1)

    def test_exact_bracket_boundary(self):
        # Đúng 10 triệu: chỉ bậc 1, không phát sinh bậc 2
        tax, parts = progressive_tax(10_000_000, DEFAULT_TAX_BRACKETS)
        self.assertAlmostEqual(tax, 500_000)
        self.assertEqual(len(parts), 1)

    def test_all_brackets(self):
        # 150tr: 10×5% + 20×10% + 30×20% + 40×30% + 50×35% = 0,5 + 2 + 6 + 12 + 17,5 = 38 triệu
        tax, parts = progressive_tax(150_000_000, DEFAULT_TAX_BRACKETS)
        self.assertAlmostEqual(tax, 38_000_000)
        self.assertEqual([p[2] for p in parts], [5, 10, 20, 30, 35])
        self.assertIsNone(parts[-1][1])
        self.assertAlmostEqual(sum(p[3] for p in parts), tax)


class ComputeIncomeTaxTest(unittest.TestCase):
    def test_below_personal_deduction_is_zero(self):
        res = compute_income_tax(15_000_000, 0, 1_575_000, _config())
        self.assertEqual(res["taxable"], 0)
        self.assertEqual(res["tax"], 0)

    def test_typical_salary(self):
        # 30tr − BHXH 3,15tr − giảm trừ 15,5tr = 11,35tr → 10tr×5% + 1,35tr×10% = 635.000
        res = compute_income_tax(30_000_000, 0, 3_150_000, _config())
        self.assertAlmostEqual(res["taxable"], 11_350_000)
        self.assertAlmostEqual(res["tax"], 635_000)

    def test_dependents_and_exempt_reduce_taxable(self):
        # 2 người phụ thuộc: giảm trừ 15,5 + 2×6,2 = 27,9tr; miễn thuế 1tr (phần tăng ca trả cao hơn)
        res = compute_income_tax(40_000_000, 1_000_000, 4_200_000, _config(dependents=2))
        self.assertAlmostEqual(res["deduction"], 27_900_000)
        self.assertAlmostEqual(res["taxable"], 6_900_000)
        self.assertAlmostEqual(res["tax"], 345_000)

    def test_disabled_returns_zero_tax_but_keeps_taxable(self):
        cfg = {"salary": {"tax": {"enabled": False}}}
        res = compute_income_tax(30_000_000, 0, 3_150_000, cfg)
        self.assertFalse(res["enabled"])
        self.assertEqual(res["tax"], 0)
        self.assertAlmostEqual(res["taxable"], 11_350_000)


class TaxSettingsTest(unittest.TestCase):
    def test_defaults_when_missing(self):
        st = get_tax_settings({})
        self.assertFalse(st["enabled"])
        self.assertEqual(st["personal_deduction"], 15_500_000)
        self.assertEqual(st["dependent_deduction"], 6_200_000)
        self.assertEqual(st["brackets"], list(DEFAULT_TAX_BRACKETS))

    def test_broken_values_fall_back_to_defaults(self):
        st = get_tax_settings(_config(dependents="abc", personal_deduction=-1, brackets=[[30, 5], [10, 10], [None, 20]]))
        self.assertEqual(st["dependents"], 0)
        self.assertEqual(st["personal_deduction"], 15_500_000)
        self.assertEqual(st["brackets"], list(DEFAULT_TAX_BRACKETS))


class BracketParsingTest(unittest.TestCase):
    def test_describe_parse_roundtrip(self):
        limits, rates = describe_brackets(DEFAULT_TAX_BRACKETS)
        self.assertEqual(limits, "10, 30, 60, 100")
        self.assertEqual(rates, "5, 10, 20, 30, 35")
        self.assertEqual(parse_brackets(limits, rates), list(DEFAULT_TAX_BRACKETS))

    def test_parse_accepts_percent_sign_and_decimal_comma(self):
        res = parse_brackets("5; 12", "5%, 10%, 15%")
        self.assertEqual(res, [(5_000_000, 5.0), (12_000_000, 10.0), (None, 15.0)])

    def test_parse_rejects_wrong_count(self):
        with self.assertRaises(ValueError):
            parse_brackets("10, 30", "5, 10")

    def test_parse_rejects_text(self):
        with self.assertRaises(ValueError):
            parse_brackets("mười", "5, 10")

    def test_normalize_rejects_non_increasing_and_bad_rate(self):
        with self.assertRaises(ValueError):
            normalize_brackets([[30, 5], [10, 10], [None, 20]])
        with self.assertRaises(ValueError):
            normalize_brackets([[10, 150], [None, 20]])
        with self.assertRaises(ValueError):
            normalize_brackets([])

    def test_brackets_to_config_is_json_friendly(self):
        self.assertEqual(brackets_to_config([(10, 5), (None, 10)]), [[10, 5], [None, 10]])


if __name__ == "__main__":
    unittest.main()
