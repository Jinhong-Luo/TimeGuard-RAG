"""在两份冻结终答请求上仅替换研究笔记，分别独立作答、评分。"""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path

from replay_original_question import load_cases
from replay_table_notes import completion
from replay_two_table_cases import api, judge, save
from timeguard.common import digest
from timeguard.research.note_review import PROMPT, evidence_text, review_message


def fixed_input(row):
    layer, = row["native_trace"]["evidence_layers"]["answers"]
    req, = layer["requests"]
    base = deepcopy(req["body"])
    messages = base["messages"]
    evidence = evidence_text(messages)
    text = messages[-1]["content"]
    before, marker, tail = text.partition("\n\nAnswer Target Contract:\n")
    if (req["status"] != 200 or base["model"] != "gpt-6.1-sol@low" or not evidence or not marker
            or not before.startswith("Question:\n") or tail.count("Research Summary (primary evidence):\n") != 1):
        raise ValueError("冻结请求的模型、题干或笔记边界不符")
    contract, title, remainder = tail.partition("Research Summary (primary evidence):\n")
    note, _, _ = remainder.partition("\nEvidence:\n")
    if not note.endswith("\n") or not note.strip():
        raise ValueError("冻结笔记为空或分隔符不符")
    prefix = "Question:\n" + row["question"] + marker + contract + title
    return base, prefix, note[:-1], evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--live", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    cases = load_cases()
    if args.live:
        key = api.api_key()
        gold = {r["id"]: r for r in map(json.loads, Path("data/financebench/gold.jsonl").read_text().splitlines())}
    for code, order in [("00540", ("original", "reviewed")), ("02024", ("reviewed", "original"))]:
        row = cases[f"FB-{code}-A1"]
        base, prefix, original, evidence = fixed_input(row)
        print(code, "固定材料", digest(evidence), flush=True)
        if not args.live:
            continue
        for mode in order:
            folder = args.output / code / mode
            folder.mkdir(parents=True, exist_ok=True)
            note = original
            if mode == "reviewed":
                research = {**base, "messages": [{"role": "system", "content": PROMPT},
                                                review_message(row["question"], original, evidence)]}
                note = completion(folder, "note", research, key).rsplit("</think>", 1)[-1].strip()
                if not note:
                    raise ValueError("复核笔记为空")
            final = deepcopy(base)
            final["messages"][-1]["content"] = prefix + note + "\n\nEvidence:\n" + evidence
            # 逐字验证证据、题干、系统提示和研究笔记之外的终答输入。
            if evidence_text(final["messages"]) != evidence:
                raise ValueError("终答引用材料有变化")
            generated = deepcopy(row)
            generated["answer"] = completion(folder, "answer", final, key)
            frozen_req = generated["native_trace"]["evidence_layers"]["answers"][0]["requests"][0]
            frozen_req["body"] = final
            signature = digest([final, generated["answer"], gold[row["id"]]])
            path = folder / "judge.json"
            if not path.exists():
                save(folder / "judge-started.json", signature)
                save(path, judge.judge_one(gold[row["id"]], generated, signature, None, key, 180,
                                          api.post_completion, api.TRANSPORT))
            result = json.loads(path.read_text())
            if result["judge_status"] != "ok" or result["judge_run_signature"] != signature:
                raise ValueError("本次裁判未成功完成或签名不符")
            print(code, mode, result["answer_correct"], result["citation_support"], flush=True)


if __name__ == "__main__":
    main()
