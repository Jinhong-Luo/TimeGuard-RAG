"""为发生变化的题对生成私有盲审材料；人工回填与原模型判定分别保存。"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re

from five62_report import PAIRS
from timeguard.common import digest, read_json, write_json, write_jsonl


def review_material(root, ident, arm):
    folder = root / "judging" / ident
    pointer = read_json(folder / (arm + ".json"))
    grade = read_json(folder / pointer["judge"])
    signature = grade.get("prior_signature", pointer["signature"])
    request = read_json(folder / (signature + "-request.json"))
    if grade.get("judge_input_sha256") != digest(request):
        raise ValueError("盲审材料与原裁判实收请求不符")
    return json.loads(request["messages"][-1]["content"])


def topics(question, answers):
    text = (question + " " + " ".join(answers)).casefold()
    groups = {"数值或期间": r"\d|ratio|margin|year|quarter", "并列项目": r"\blist\b|which|major|what were|both",
              "负面结论": r"\b(no|none|only|not|never)\b|没有|唯一", "表尾或完整清单": r"table|schedule|all |全部|表尾"}
    return [k for k, pattern in groups.items() if re.search(pattern, text)]


def collect(root, rows):
    indexed = {(r["id"], r["arm"]): r for r in rows}
    packets, key = [], {}
    for ident in sorted({i for i, _ in indexed}):
        for pair in PAIRS:
            x, y = (indexed[ident, arm] for arm in pair)
            if all(x[k] == y[k] for k in ("answer_correct", "citation_support", "joint")):
                continue
            review_id = digest([ident, pair])[:16]
            # 固定但不提示受益方向的排列，原组名及评分理由都不进入盲审包。
            order = pair if int(review_id, 16) % 2 else pair[::-1]
            a, b = (review_material(root, ident, arm) for arm in order)
            if any(a[k] != b[k] for k in ("question", "reference_answer", "reference_evidence")):
                raise ValueError("题对金标或用户题干不同")
            packets.append({"复核编号": review_id, "题号": ident, "题目": a["question"],
                            "参考答案": a["reference_answer"], "标注证据": a["reference_evidence"],
                            **{label: {"答案": v["candidate_answer"], "实际引用": v["citation_context"]}
                               for label, v in zip(("甲", "乙"), (a, b))}})
            key[review_id] = {"题号": ident, "比较": pair, "甲": order[0], "乙": order[1],
                              "关注项": topics(a["question"], [a["candidate_answer"], b["candidate_answer"]])}
    return packets, key


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    args = p.parse_args()
    os.umask(0o077)
    output = args.root / "review"
    output.mkdir(exist_ok=True)
    packets, key = collect(args.root, read_json(args.root / "positions.json"))
    write_jsonl(output / "盲审材料.jsonl", packets)
    write_json(output / "独立对应表.json", key)
    forms = output / "人工回填.jsonl"
    if not forms.exists():
        write_jsonl(forms, [{"复核编号": p["复核编号"], "复核人": "", "甲答案正确": None, "甲引用支持": None,
                             "乙答案正确": None, "乙引用支持": None, "理由": ""} for p in packets])
    print("待复核题对", len(packets), dict(Counter(v["比较"] for v in key.values())))


if __name__ == "__main__":
    main()
