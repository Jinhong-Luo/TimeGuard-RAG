"""模拟实收证据，校准显示等价、拒绝条件和历史实现。"""
from copy import deepcopy
import unittest

from timeguard.evidence.arm_e_calculation import verify
from timeguard.evidence.operands import Operand
from timeguard.research.cited_calculation import trace_calculation

DOCS = [dict(id="1", doc_name="X", doc_type="10k", company="Example", published_at="2024-03-01",
             pdf_sha256="a"*64)]
TABLE = """Consolidated statements of income
(Amounts in millions)
Year ended                2023         2022
Revenue                $ 2,000      $ 1,990
Operating income           125        (100)
Tax rate                 10.5 %       12.5 %"""


def make_plan(table=TABLE):
    def request(row, number):
        return dict(chunk_id="2", quote=row, number=number, year=2023, period="FY",
                    currency="XXX", scale="millions", kind="money", row_label=row.strip().split("  ")[0])
    line = table.splitlines()
    return dict(action="calculate", metric="margin", operands=[
        request(line[4], "125"), request(line[3], "2000")])


def check(plan, table=TABLE, *, question="Example 2023", docs=DOCS, **options):
    messages = [{"role": "user", "content": f"Question:\n{question}\nEvidence:\nID: 2\n├── Title: X.pdf\n└── Content:\n{table}"}]
    return trace_calculation(question, messages, plan, docs, **options)


class FilingCellTests(unittest.TestCase):
    def test_comma_regression(self):
        plan = make_plan()
        with self.assertRaises(ValueError):
            verify(Operand(**plan["operands"][1]), {"2": {"content": TABLE}})
        previous = deepcopy(plan)
        self.assertEqual(check(plan, equivalent=False)["reason"], "amount_mismatch")
        out = check(plan)
        self.assertEqual(out["value"], "6.25%")
        self.assertEqual(out["cells"][1]["raw"], "2,000")
        self.assertEqual(plan, previous)

    def test_control_and_mutations(self):
        for changes in [dict(year=2022), dict(year=2024), dict(number="-125"), dict(number="25"),
                        dict(number="12,5"), dict(quote="Operating income"), dict(currency="USD"),
                        dict(scale="billions"), dict(period="Q1"), dict(row_label="Revenue"),
                        dict(kind="percentage"), dict(line_number=4), dict(chunk_id="1")]:
            plan = make_plan()
            plan["operands"][0].update(changes)
            with self.subTest(changes=changes):
                self.assertEqual(check(plan)["status"], "rejected")
        self.assertEqual(check({})["reason"], "no_plan")
        self.assertEqual(check(dict(action="calculate", operands=[]))["reason"], "invalid_plan")

    def test_negative_and_percent(self):
        plan = make_plan()
        plan["operands"][0].update(number="-100", year=2022)
        plan["operands"][1].update(number="1990", year=2022)
        self.assertEqual(check(plan)["cells"][0]["raw"], "(100)")
        self.assertIn("value", check(plan))
        plan["operands"][0]["number"] = "100"
        self.assertEqual(check(plan)["reason"], "amount_mismatch")
        plan["metric"] = "percentage_point_change"
        for op, number, year in zip(plan["operands"], ["10.5", "12.50"], [2023, 2022]):
            op.update(quote=TABLE.splitlines()[5], row_label="Tax rate", kind="percentage",
                      scale="ones", number=number, year=year)
        self.assertEqual(check(plan)["value"], "-2.00 个百分点")

    def test_shares_are_not_money(self):
        table = TABLE.replace("Operating income", "Basic           ")
        self.assertEqual(check(make_plan(table), table)["reason"], "non_monetary")

    def test_invalid_source(self):
        plan = make_plan()
        for broken in [TABLE.replace("2022", "2023"), TABLE.replace("millions", "shares"),
                       TABLE.replace("2023", "2021"), TABLE.replace("Year ended", "Quarter ended"),
                       TABLE + "\n" + TABLE.splitlines()[4], TABLE.replace("millions", "EUR millions"),
                       TABLE.replace("125", "125.01"), TABLE.replace("2,000", "20,00")]:
            with self.subTest(broken=broken):
                self.assertEqual(check(plan, broken)["status"], "rejected")
        plan["operands"][1] = plan["operands"][0]
        self.assertEqual(check(plan)["reason"], "duplicate_cell")

    def test_temporal(self):
        plan = make_plan()
        self.assertEqual(check(plan, as_of="2024-03-01")["status"], "computed")
        self.assertEqual(check(plan, as_of="2024-02-29")["reason"], "future_filing")
        self.assertEqual(check(plan, as_of="2025-01-01", question="Example as of 2024-02-29")["reason"], "future_filing")
        self.assertEqual(check(plan, question="Other")["reason"], "company_mismatch")
        for change, reason in [({"published_at": None}, "unknown_date"), ({"doc_type": "10q"}, "unsupported_period")]:
            self.assertEqual(check(plan, docs=[dict(DOCS[0], **change)])["reason"], reason)

    def test_markdown_header_alignment(self):
        table = "($ in millions)\n| item | 2023 | 2022 |\n|---|---|---|\n| Revenue | 2,000 | 1,990 |\n| Profit | 125 | (100) |"
        plan = make_plan(table)
        for op, name in zip(plan["operands"], ("Profit", "Revenue")):
            op.update(row_label=name)
        self.assertEqual(check(plan, table)["value"], "6.25%")
        self.assertEqual(check(plan, table.replace("2023", "2021"))["reason"], "year_mismatch")
        self.assertEqual(check(plan, table.replace("item", "2020"))["status"], "rejected")
