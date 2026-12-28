"""校准执行错误、舍入边界和公开标准的负百分数。"""
import unittest

from timeguard.evals.audit_public_finance import replay, rubric_checks, compare


class RecountTest(unittest.TestCase):
    def test_interpreter(self):
        self.assertEqual(replay(["subtract(", "6", "4", ")", "divide(", "#0", "4", ")", "EOF"]), .5)
        self.assertEqual(replay(["divide(", "1", "0", ")", "EOF"]), "n/a")
        self.assertEqual(replay(["skip(", "0", "0", ")", "EOF"]), "n/a")

    def test_negative_year(self):
        examples = [{"criteria": f"{y} equals $1.00 billion"} for y in range(2021, 2025)]
        examples.extend({"criteria": f"Growth is (2.50%) in {y}"} for y in (2024, 2023, 2022))
        examples.append({"criteria": "Growth is 1.00%"})
        predicted = {f"ebitdar_{y}": "1000" for y in range(2021, 2025)}
        predicted.update({f"yoy_{y}": "-0.025" for y in (2024, 2023, 2022)})
        predicted["cagr"] = "0.0100"
        self.assertTrue(all(rubric_checks(5, predicted, examples)))
        predicted["yoy_2024"] = "0.025"
        self.assertFalse(rubric_checks(5, predicted, examples)[4])
        self.assertFalse(any(rubric_checks(5, {}, examples)))

    def test_matching(self):
        a = dict(id="AAA/1", exe=True, prog=False, source=True, valid=True, joint=True)
        b = dict(a, source=False, joint=False)
        result = compare([(a, b)])
        self.assertEqual(result["joint"], [1, 0, 0, 1])
        self.assertEqual(result["exe"], [1, 1, 0, 0])
