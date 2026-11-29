"""冻结经验与实际回读材料的隔离检查。"""
import json
from pathlib import Path
import unittest

from timeguard.research.experience import freeze, run, validate_library


class ExperienceTests(unittest.TestCase):
    def setUp(self):
        path = Path(__file__).resolve().parents[1] / "configs/research-experience-zh.json"
        self.library = json.loads(path.read_text(encoding="utf8"))
        self.sources = {"A": {"标题": "目录", "正文": "不应送达"}, "B": {"标题": "登记清单", "正文": "实际片段"}}

    def test_frozen_library(self):
        cards = validate_library(self.library)
        self.assertEqual(len(cards), 3)
        cards[0]["动作"] += "重试"
        with self.assertRaises(ValueError):
            validate_library(self.library)
        cards[0]["动作"] += " 测试案例 123"
        with self.assertRaises(ValueError):
            freeze(cards)

    def test_only_selected_documents_and_memory_reach_answer(self):
        cards = self.library["经验"]

        def call(label, system, payload):
            if label == "plan":
                self.assertEqual(payload["材料清单"], {"A": "目录", "B": "登记清单"})
                return {"材料": ["B"], "采用经验": [3]}
            self.assertEqual(payload["材料"], {"B": self.sources["B"]})
            self.assertEqual(payload["采用经验"], [cards[2]])
            return {"回答": "所读清单不完整。", "引文": ["B"], "核对": []}

        result = run("是否列出目标项目？", self.sources, cards, call)
        self.assertEqual(set(result["实收指纹"]), {"B"})

    def test_cannot_claim_unread_sources(self):
        def call(label, system, payload):
            if label == "plan":
                return {"材料": ["A"], "采用经验": []}
            return {"回答": "未确认", "引文": ["B"], "核对": []}
        with self.assertRaises(ValueError):
            run("问题", self.sources, [], call)
