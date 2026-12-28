import unittest

from timeguard.evals.finqa_programs import canonical, number, program, triage
from pathlib import Path
from runpy import run_path

execute = run_path(str(Path(__file__).resolve().parents[2] / "scripts/audit_finqa_public.py"))["execute"]


class TestPrograms(unittest.TestCase):
    def test_values(self):
        self.assertEqual(number("$ (1,240)"), "-1240")
        self.assertEqual(number("8 %"), "8%")
        self.assertIsNone(number("2018 FY"))
        self.assertEqual(execute(["divide(", "90", "0", ")", "EOF"], [])[0], 1)
        self.assertEqual(execute(["multiply(", "-20%", "const_m1", ")", "EOF"], []), (0, 0.2))

    def test_generator(self):
        t = [["year", "2016", "2017"], ["assets", "23", "21"], ["sales", "21", "42"]]
        self.assertEqual(program("percent change in sales", t, [], False), ["subtract(", "23", "21", ")", "EOF"])
        p = program("percent change in sales", t, [], True)
        self.assertEqual(execute(p, t), (0, 1))
        self.assertEqual(program("empty", [], [], True), ["EOF"])

    def test_valid_and_invalid(self):
        a = ["add(", "4", "1", ")", "EOF"]
        b = ["add(", "1", "4", ")", "EOF"]
        self.assertEqual(triage(a, a, True, True), "accept")
        self.assertEqual(triage(a, b, True, True), "accept")
        self.assertEqual(triage(a, ["subtract(", "6", "1", ")", "EOF"], True, True), "review_conflict")
        self.assertEqual(triage(a, ["EOF"], False, False), "review_invalid")
        self.assertEqual(triage(a, b, True, False), "reject")
        self.assertRaises(ValueError, canonical, ["multiply(", "#0", "1", ")", "EOF"])

    def test_order_and_dependency(self):
        a = ["subtract(", "4", "2", ")", "multiply(", "#0", "3", ")", "EOF"]
        b = ["subtract(", "4", "2", ")", "multiply(", "3", "#0", ")", "EOF"]
        self.assertEqual(canonical(a), canonical(b))
        a[1], a[2] = a[2], a[1]
        self.assertNotEqual(canonical(a), canonical(b))
        self.assertEqual(execute(a, [])[1], -6)
