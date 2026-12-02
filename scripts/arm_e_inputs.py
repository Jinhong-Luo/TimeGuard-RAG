"""把冻结 D 的最终请求与答卷逐题绑定，生成端只读实收证据。"""
import argparse
import json
from pathlib import Path

from timeguard.common import digest, read_json, write_json
from timeguard.evidence.citation_spans import visible_sections


def prepare(source, output, expected_count=150):
    positions = {r["id"]: r for r in read_json(source / "positions.json") if r["arm"] == "D"}
    branches = {q: read_json(source / "branches" / q / "B/outcomes.json") for q in positions}
    records = {}
    for file in sorted((source / "generation").glob("*/results.jsonl")):
        with file.open(encoding="utf-8-sig") as stream:
            for line in stream:
                row = json.loads(line)
                q = row["id"]
                if row["prefix"] != "B" or q not in branches:
                    continue
                branch = branches[q]
                if digest(row) != branch["prefix_hash"]:
                    continue
                folder = source / "branches" / q / "B"
                answer = branch["outcomes"]["D"]
                if answer.get("from_prefix"):
                    answer = row
                    requests = [r for layer in row["native_trace"]["evidence_layers"]["answers"]
                                for r in layer["requests"] if r["status"] == 200]
                    if not requests and row.get("answer_status") in ("no_evidence", "clarification"):
                        body, origin = None, row["answer_status"]
                    else:
                        req, = requests
                        body, origin = req["body"], "前缀"
                else:
                    origin = "pdf-answer" if branch["actions"]["delivered_pages"] else "search-answer"
                    body = read_json(folder / (origin + "-request.json"))
                    response = read_json(folder / (origin + ".json"))
                    if digest(body) != response["signature"] or answer["answer"] != response["response"]["choices"][0]["message"]["content"]:
                        raise ValueError(q + " 的实收请求或答卷不符")
                score = read_json(source / "judging" / q / "D.json")
                if digest(answer["answer"]) != score["answer_sha256"]:
                    raise ValueError(q + " 的答卷与冻结评分指纹不符")
                sections = visible_sections(body["messages"]) if body else {}
                if body and not sections:
                    raise ValueError(q + " 的实收证据无法还原")
                refs = (answer.get("reference") or {}).get("chunks") or []
                chunks = {}
                for n, (title, text) in sections.items():
                    ref = refs[n] if n < len(refs) and isinstance(refs[n], dict) else {}
                    chunks[str(n)] = {k: ref[k] for k in ("id", "chunk_id", "document_id", "positions") if k in ref}
                    chunks[str(n)].update(document_name=title, content=text)
                record = {"id": q, "question": row["question"], "body": body, "origin": origin,
                          "answer": answer["answer"], "chunks": chunks}
                if q in records and records[q] != digest(record):
                    raise ValueError("同一题出现不同的锁定证据")
                records[q] = digest(record)
                write_json(output / "inputs" / (q + ".json"), record)
    if set(records) != set(positions) or len(records) != expected_count:
        raise ValueError(f"仅还原 {len(records)}/{expected_count} 题，缺少 {sorted(set(positions)-set(records))[:10]}")
    write_json(output / "inputs.json", records)
    return records


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    print("已冻结实收证据", len(prepare(args.source, args.output)))
