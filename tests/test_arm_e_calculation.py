"""核验两份冻结财报的真实布局和新增计算的期间约束。"""
import unittest
from timeguard.evidence.arm_e_calculation import calculate, verify
from timeguard.research.financial_agent import Operand


def operand(label, number, year=2018, **kw):
    return Operand(chunk_id="1",quote=kw.pop("quote","原句"),number=number,year=year,period="FY",
                   currency="XXX",scale="millions",kind="money",row_label=label,**kw)


class CalculationTests(unittest.TestCase):
    def test_real_layout_columns(self):
        row = "  Cash and cash equivalents                                                                                      $          4,059   $            1,696"
        text = "In millions, except per share amounts                                                                                2018                 2017\n"+row
        op = operand("Cash and cash equivalents","4,059",quote=row)
        verify(op,{"1":{"content":text}})
        with self.assertRaises(ValueError):
            verify(op.model_copy(update={"year":2017}),{"1":{"content":text}})

    def test_verizon_year_rows(self):
        row = "2022                                                                                         $               2,049 $                   906"
        text = "(dollars in millions)\nYear                                                                                               Pension Benefits Health Care and Life\n"+row
        op = operand("Pension Benefits","2,049",2022,quote=row)
        verify(op,{"1":{"content":text}})
        with self.assertRaises(ValueError):
            verify(op.model_copy(update={"row_label":"Health Care and Life"}),{"1":{"content":text}})

    def test_new_formulas(self):
        a,b,c = operand("sales","100"),operand("assets","20",2017),operand("assets","40")
        self.assertAlmostEqual(float(calculate("average_turnover",[a,b,c])),100/30)
        self.assertTrue(calculate("average",[b,c]).startswith("30 "))
        self.assertTrue(calculate("difference",[c,b]).startswith("20 "))
        self.assertEqual(calculate("cagr",[c,b]),"100%")
        self.assertEqual(calculate("quick_ratio",[a,c,operand("liabilities","30")]),"2")
        with self.assertRaises(ValueError):
            calculate("average_turnover",[a,c,c])
        with self.assertRaises(ValueError):
            calculate("quick_ratio",[a,c,operand("liabilities","0")])
