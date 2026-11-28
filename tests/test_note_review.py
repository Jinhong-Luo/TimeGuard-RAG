"""验证研究笔记能够替换且不会挤掉终答财报证据。"""
import json
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from timeguard.research.note_review import review_state


class NoteReviewTests(IsolatedAsyncioTestCase):
    async def run_review(self, crop=False):
        state = {"question": "按两年平均数计算", "kbinfos": {"pre_summary": "旧笔记", "chunks": [1]}}
        model = AsyncMock()
        model.async_chat.return_value = ("新笔记", {})
        trace = {}

        async def preview(candidate):
            note = candidate["kbinfos"]["pre_summary"]
            text = "缩短" if crop and note == "新笔记" else "两列原文"
            return [{"role": "user", "content": note + "\nEvidence:\n" + text}]

        result = await review_state(state, model, preview, trace)
        message, = model.async_chat.await_args.args[1]
        self.assertEqual(json.loads(message["content"]), {
            "用户原题": state["question"], "待核研究笔记": "旧笔记", "可见财报片段": "两列原文"})
        self.assertEqual(state["kbinfos"]["pre_summary"], "旧笔记")
        return result["kbinfos"]["pre_summary"], trace["status"]

    async def test_replace_note(self):
        self.assertEqual(await self.run_review(), ("新笔记", "已复核"))

    async def test_keep_original_on_budget_change(self):
        self.assertEqual(await self.run_review(crop=True), ("旧笔记", "笔记或证据未完整送达"))
