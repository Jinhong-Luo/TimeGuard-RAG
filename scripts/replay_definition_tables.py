"""先重放终答口径，再重放新题的笔记覆盖。每格只生成一次。"""
import argparse
from copy import deepcopy
import json
import os
from pathlib import Path

from replay_note_review import fixed_input
from replay_original_question import load_cases
from replay_table_notes import completion
from replay_two_table_cases import api, judge, save
from timeguard.common import digest
from timeguard.research.note_review import FINAL_DEFINITIONS, PROMPT, evidence_text, review_message


TABLES = ("00299", "00394", "00476")
EXPLICIT = " Use the average of beginning and ending inventory as the denominator. Report only this definition."


def run(stage, root, key):
    codes = ("00540",) if stage == "definitions" else TABLES
    cases = load_cases(codes)
    gold = {r["id"]: r for r in map(json.loads, Path("data/financebench/gold.jsonl").read_text().splitlines())}
    for index, code in enumerate(codes):
        row = cases[f"FB-{code}-A1"]
        base, prefix, old, evidence = fixed_input(row)
        for explicit in ((False, True) if stage == "definitions" else (False,)):
            question = row["question"] + (EXPLICIT if explicit else "")
            header = prefix.replace("Question:\n" + row["question"], "Question:\n" + question, 1)
            modes = ("new", "old") if (index + explicit) % 2 else ("old", "new")
            for mode in modes:
                folder = root / stage / (code + ("-explicit" if explicit else "")) / mode
                folder.mkdir(parents=True, exist_ok=True)
                final = deepcopy(base)
                if stage == "definitions":
                    path = Path("runs/note-review-20261129/00540/reviewed/note.json")
                    note = json.loads(path.read_text())["choices"][0]["message"]["content"].rsplit("</think>", 1)[-1].strip()
                    if mode == "new":
                        system = final["messages"][0]
                        guard = "\n\nFollow the configuration above for language"
                        if system["content"].count(guard) != 1:
                            raise ValueError("固定原生终答模板不符")
                        system["content"] = system["content"].replace(guard, "\n" + FINAL_DEFINITIONS + guard)
                elif mode == "new":
                    request = {**base, "messages": [{"role": "system", "content": PROMPT},
                                                  review_message(question, old, evidence)]}
                    note = completion(folder, "note", request, key).rsplit("</think>", 1)[-1].strip()
                else:
                    note = old
                final["messages"][-1]["content"] = header + note + "\n\nEvidence:\n" + evidence
                if not note or evidence_text(final["messages"]) != evidence:
                    raise ValueError("笔记或证据不完整")
                generated = deepcopy(row)
                generated["answer"] = completion(folder, "answer", final, key)
                generated["native_trace"]["evidence_layers"]["answers"][0]["requests"][0]["body"] = final
                print(code, mode, "显式" if explicit else "原题", digest(evidence)[:12], digest(note)[:12], flush=True)
                if explicit:
                    continue
                ref = gold[row["id"]]
                sig = digest([final, generated["answer"], ref])
                path = folder / "judge.json"
                if not path.exists():
                    save(folder / "judge-started.json", sig)
                    save(path, judge.judge_one(ref, generated, sig, None, key, 180, api.post_completion, api.TRANSPORT))
                result = json.loads(path.read_text())
                if result["judge_status"] != "ok" or result["judge_run_signature"] != sig:
                    raise RuntimeError("评分未完成或签名不符")
                print(result["answer_correct"], result["citation_support"], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("definitions", "tables"))
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    run(args.stage, args.output, api.api_key())
