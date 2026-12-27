"""独立复算须能发现丢失、重复、篡改和错误的汇总。"""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from timeguard.common import digest, write_json
from timeguard.evals.analysis.filing_recount import count
from timeguard.evals.trials.filing_replay import measure, methods, run_one, summarize
from tests.evidence.test_filing_cell import DOCS


class RecountTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        case = dict(key="one", group="temporal", question="Example", title="X.pdf",
                    as_of="2024-02-29", expected=False)
        rows = []
        for method in methods("temporal"):
            value = run_one(case, method, DOCS)
            row = dict(key="one", group="temporal", method=method, result=value, ns=1, sha=digest(case))
            row["pass"] = measure(case, value)
            rows.append(row)
            write_json(self.root / "results" / (method + ".json"), row)
        write_json(self.root / "manifest.json", {"cases": {"one": digest(case)},
                   "positions": [["one", r["method"]] for r in rows]})
        write_json(self.root / "cases.json", {"one": case})
        write_json(self.root / "summary.json", summarize(rows))
        self.path = self.root / "results/gated.json"

    def test_count(self):
        self.assertEqual(count(self.root)["pairs"]["temporal/ungated"]["gain"], 1)

    def test_missing(self):
        self.path.rename(self.path.with_suffix(".other"))
        with self.assertRaises(ValueError):
            count(self.root)

    def test_duplicate(self):
        (self.path.parent / "extra.json").write_bytes(self.path.read_bytes())
        with self.assertRaises(ValueError):
            count(self.root)

    def test_changed_flag(self):
        value = json.loads(self.path.read_text(encoding="utf8"))
        value["pass"] = False
        write_json(self.path, value)
        with self.assertRaises(ValueError):
            count(self.root)

    def test_wrong_summary(self):
        write_json(self.root / "summary.json", {})
        with self.assertRaises(ValueError):
            count(self.root)
