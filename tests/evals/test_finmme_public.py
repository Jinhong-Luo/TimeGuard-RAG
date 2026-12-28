from pathlib import Path
from runpy import run_path
import unittest


class TestFinMME(unittest.TestCase):
    def test_selection(self):
        lib = run_path(str(Path(__file__).resolve().parents[2] / "scripts/finmme_public.py"))
        groups = {g: [{"id": str((g, k, i)), "question_type": k, "image": {"bytes": str((g, k, i)).encode()}}
                      for k in lib["TYPES"] for i in range(6)] for g in lib["PARTS"]}
        groups[17][0]["image"] = groups[17][1]["image"]
        groups[17] = groups[17][4:]
        chosen = lib["select"](groups)
        self.assertEqual(len({x["image"]["bytes"] for x in chosen["pilot"] + chosen["full"]}), 39)
        self.assertEqual(chosen, lib["select"]({k: rows[::-1] for k, rows in groups.items()}))

    def test_comparison(self):
        lib = run_path(str(Path(__file__).resolve().parents[2] / "scripts/finmme_public.py"))
        norm = lib["norm"]
        self.assertEqual(norm("C,A", "multiple_choice"), norm("A,C", "multiple_choice"))
        self.assertNotEqual(norm("-1.2", "numerical"), norm("1.2", "numerical"))
        self.assertEqual(norm("", "numerical"), "")
