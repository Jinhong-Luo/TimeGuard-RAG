"""空证据草稿仍可触发一次限域补搜和原页定位。"""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import five62_outcomes as out


class EmptyDraftTest(unittest.TestCase):
    def test_empty_with_scope(self):
        state = {"documents": {"年报": {"id": "d"}}}
        trace = {"plan": {"document_ids": ["d"]}, "evidence_layers": {"answers": [{"empty_response": True}]}}
        with tempfile.TemporaryDirectory() as folder, patch.object(out, "decision", return_value={
            "文件": "年报.pdf", "缺口": "缺少表头", "定位词": ["table"]}), patch.object(
                out, "supplement", return_value=[]) as search, patch.object(out, "read_pages", return_value=[]) as pdf:
            for prefix in "AB":
                row = {"prefix": prefix, "id": "试题", "question": "金额？", "answer": "缺材料",
                       "answer_status": "no_evidence", "native_trace": trace}
                result = out.derive(Path(folder), row, {}, state)
                self.assertTrue(result["empty_draft_checked"])
                self.assertEqual(result["actions"]["draft_search"], int(prefix == "B"))
                self.assertEqual(result["actions"]["pdf_path"], "未定位")
                self.assertEqual(out.derive(Path(folder), row, {}, state), result)
            self.assertEqual(search.call_count, 1)
            self.assertEqual(pdf.call_count, 2)
