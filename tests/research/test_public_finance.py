"""使用虚构发行人和数值检查预测、时间边界、判分与受控破坏。"""
import unittest

from timeguard.research.filing_program import lookup, research, verifies, distortions
from timeguard.research.table_program import propose, variants, check, number


class ProgramTests(unittest.TestCase):
    def setUp(self):
        self.table = [["Metric", "2021", "2022"], ["Rent", "2", "3"],
                      ["Sales", "$ 500", "$ 600"]]
        self.question = "What is the percentage change in sales from 2021 to 2022?"
        self.rows = [dict(ticker=t, doc=t+str(y), filed=f"{y+1}-01-01", metric="revenue",
                          fy=str(y), unit="USD_m", value=v)
                     for t, a, b in [("AAA", "20", "80"), ("BBB", "10", "25")]
                     for y, v in [(2019, a), (2021, b)]]

    def test_table(self):
        a = propose(self.question, self.table, "order")
        b = propose(self.question, self.table, "header")
        self.assertEqual(a["predicted"][1:3], ["2", "3"])
        self.assertEqual(b["predicted"][1:3], ["600", "500"])
        self.assertEqual(b["predicted"][4:7], ["divide(", "#0", "500"])
        self.assertEqual(number("( $ 99.5 )"), "-99.5")
        self.assertIsNone(number("3 and 4"))
        self.assertFalse(check([], propose(self.question, [], "header"), True))

    def test_bindings(self):
        b = propose(self.question, self.table, "header")
        for k, v in variants(self.table, b).items():
            self.assertTrue(check(self.table, v, False))
            self.assertEqual(check(self.table, v, True), k in ("original", "equal"))

    def test_period(self):
        self.assertIsNone(lookup(self.rows, "AAA", "revenue", 2021, "2021-12-31", True)[1])
        self.assertIsNone(lookup(self.rows, "XXX", "revenue", 2019, "2022-01-01", True)[1])
        self.assertEqual(len(lookup(self.rows, "AAA", "revenue", 2019, "2022-01-01", True)[0]), 2)
        with self.assertRaises(ValueError):
            lookup(self.rows*2, "AAA", "revenue", 2021, "2022-01-01", True)

    def test_multi_filing(self):
        q = "NASDAQ: AAA vs NYSE: BBB, revenue CAGR from 2019 to 2021"
        self.assertEqual(research(q, self.rows, "2022-01-01", False)["status"], "missing")
        run = research(q, self.rows, "2022-01-01", True)
        self.assertEqual(run["result"]["higher"], "AAA")
        self.assertAlmostEqual(float(run["result"]["AAA"]), 1)
        for k, v in distortions(run, self.rows).items():
            args = self.rows, run["calls"][0]["query"], run["as_of"], v
            self.assertTrue(verifies(*args, False))
            self.assertEqual(verifies(*args), k in ("original", "equal"))
        self.rows[0]["unit"] = "week"
        with self.assertRaises(ValueError):
            research(q, self.rows, "2022-01-01", True)

    def test_missing(self):
        self.assertEqual(research("NYSE: AAA NYSE: BBB inventory FY 2021",
                                  self.rows, "2022-01-01", True)["status"], "missing")
        self.assertEqual(research("NYSE: AAA EBITDAR 2019-2021",
                                  self.rows, "2022-01-01", True)["status"], "missing")
        with self.assertRaises(ValueError):
            research("unknown", [], "2020-01-01", False)
