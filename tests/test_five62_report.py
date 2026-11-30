"""验证五组题单、未知项处理、配对交互及分账报表。"""
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from five62_report import C, publish, summary
from timeguard.common import read_json, read_jsonl


class FiveReportTest(unittest.TestCase):
    def test_plan(self):
        schedule = read_json(C["question_schedule"])["TimeGuard-RAG"]["答题及评分位置"]
        ids = {r[2] for r in schedule}
        self.assertEqual(len(ids) * len(C["arms"]), 750)
        self.assertLessEqual(set(C["pilot"]), ids)
        self.assertEqual(C["ramp"][-1], C["max_concurrent_questions"])
        self.assertEqual(C["max_concurrent_questions"], 50)
        self.assertEqual([C["arms"][a]["prefix"] for a in "RABCD"], list("RABAB"))

    def test_transitions(self):
        rows = {}
        for ident, answers in (("一", [None, False, True, True, True]), ("二", [True, True, None, True, False])):
            for arm, answer in zip("RABCD", answers):
                rows[ident, arm] = {"id": ident, "arm": arm, "split": "dev", "pilot": True,
                    "answer_correct": answer, "citation_support": answer, "joint": answer is True,
                    "seconds": 1, "pages": 0, "input": 11, "output": 2, "judge_input": 13,
                    "judge_output": 3, "judge_seconds": 2, "search": 0, "pdf_trigger": False, "unknown": 0}
        result = summary(rows)
        pair = result["配对"]["DR"]["answer_correct"]
        self.assertEqual((pair["未知到对"], pair["对到错"], pair["错到对"], pair["净增"]), (1, 1, 0, 0))
        self.assertEqual(result["交互"]["题数差"], -1)
        self.assertEqual(result["各组"]["D"]["裁判耗时P95秒"], 2)
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            publish(root, rows, {"全部": result, "实际桥接用量": {}})
            self.assertEqual(len(read_jsonl(root / "逐题变化.jsonl")), 12)
            self.assertIn("人工", (root / "实验报告.md").read_text(encoding="utf8"))
