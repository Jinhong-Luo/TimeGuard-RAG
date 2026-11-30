"""从本批逐题答案、裁判和模型桥审计重算验收、配对差异与分账。"""
import argparse
import json
from pathlib import Path
from random import Random
import statistics
import subprocess

from five62_bridge import CONFIG as C
from timeguard.common import digest, read_json, read_jsonl, write_json

PAIRS = ("DR", "AR", "BA", "CA", "DB", "DC")


def freeze_inputs(root):
    from five62_outcomes import AUDIT, JUDGE_EXTRA
    from timeguard.evals import judge
    from timeguard.evidence.fact_selection import PROMPT
    from timeguard.research.live_finance import FEEDBACK
    from timeguard.research.note_review import FINAL_DEFINITIONS
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    files = ["configs/financebench-five62.json", C["question_schedule"], "model_bridge/codex_bridge.py",
             "data/financebench/queries.jsonl", "data/financebench/gold.jsonl"]
    return {"code": sha, "setup": read_json(root / "setup.json")["freeze"], "config": digest(C),
            "files": {f: digest(Path(f).read_bytes()) for f in files}, "prompts": digest([
                AUDIT, FEEDBACK, PROMPT, FINAL_DEFINITIONS, judge.INSTRUCTIONS.removesuffix(JUDGE_EXTRA) + JUDGE_EXTRA,
                judge.SCHEMA])}


def read_positions(root):
    audit = read_jsonl(root / "bridge-audit.jsonl")
    by_id = {r["request_id"]: r for r in audit}
    by_client = {r["audit_id"]: r for r in audit if r.get("audit_id")}
    positions = {}
    for path in sorted(root.glob("generation/*/results.jsonl")):
        with path.open(encoding="utf8") as stream:
            for line in stream:
                row = json.loads(line)
                if row["status"] != "ok":
                    continue
                ident, prefix = row["id"], row["prefix"]
                trace = row["native_trace"]
                folder = root / "branches" / ident / prefix
                branch = read_json(folder / "outcomes.json")
                if branch["prefix_hash"] != digest(row):
                    raise ValueError("终答分支的前缀指纹不符")
                actions = branch["actions"]
                nodes = [e["node"] for e in trace["events"] if e["kind"] == "graph_node"]
                calls = [e for e in trace["events"] if e["kind"] == "bridge_request"]
                native_cost = []
                for e in calls:
                    match = by_client.get(e.get("audit_id")) or by_id.get(e.get("request_id"))
                    if match and match["success"] and (match["actual_model"], match["reasoning_effort"]) != (
                            C["model"], C["generation_effort"]):
                        raise ValueError("研究阶段回包模型与配置不符")
                    if not match and e.get("http_status") == 200:
                        raise ValueError("成功响应缺少桥端记录")
                    native_cost.append(match)
                layers = trace["evidence_layers"]["answers"]
                answer_layer = layers[0] if layers else {}
                enh = answer_layer.get("enhancement", {})
                for arm, ref in branch["outcomes"].items():
                    if (ident, arm) in positions:
                        raise ValueError("五组正式位置重复")
                    grading = root / "judging" / ident
                    pointer = read_json(grading / (arm + ".json"))
                    judge = read_json(grading / pointer["judge"])
                    answer = row["answer"] if ref.get("from_prefix") else ref["answer"]
                    if digest(answer) != pointer["answer_sha256"]:
                        raise ValueError("评分指向了不同作答")
                    if judge["judge_status"] == "ok":
                        meta = judge["bridge_metadata"]
                        if (meta["actual_model"], meta["reasoning_effort"]) != (C["model"], C["judge_effort"]):
                            raise ValueError("裁判身份错误")
                    route = C["arms"][arm]
                    calls_arm = list(native_cost)
                    for label in ("draft-audit", "search-select", "search-answer", "pdf-audit", "pdf-answer"):
                        uses = (route["pdf"] or label in ("search-select", "search-answer") or
                                (label == "draft-audit" and actions.get("shared_audit")))
                        request = folder / (label + ".json")
                        if uses and request.exists():
                            response = read_json(request)["response"]
                            record = by_id[response["id"]]
                            if record["actual_model"] != C["model"] or record["reasoning_effort"] != C["generation_effort"]:
                                raise ValueError("分支调用身份错误")
                            calls_arm.append(record)
                    usage = [r.get("usage") for r in calls_arm if r and r.get("usage")]
                    judge_usage = judge.get("usage") or {}
                    cost = {"input": sum(u["inputTokens"] for u in usage), "output": sum(u["outputTokens"] for u in usage),
                            "unknown": len(calls_arm) - len(usage), "requests": len(calls_arm),
                            "judge_input": judge_usage.get("prompt_tokens"), "judge_output": judge_usage.get("completion_tokens"),
                            "judge_seconds": judge["elapsed_seconds"], "judge_signature": pointer["signature"]}
                    seconds = row["elapsed_seconds"] + actions.get("shared_seconds", 0)
                    if route["pdf"]:
                        seconds += actions.get("pdf_seconds", 0)
                    value = {"id": ident, "arm": arm, "split": row["split"], "pilot": ident in C["pilot"],
                             "answer_correct": judge["answer_correct"], "citation_support": judge["citation_support"],
                             "joint": judge["answer_correct"] is True and judge["citation_support"] is True,
                             "answer_status": row.get("answer_status"), "search": enh.get("supplement_calls", 0) + actions["draft_search"],
                             "pdf_trigger": route["pdf"] and actions["pdf_trigger"],
                             "pages": actions["delivered_pages"] if route["pdf"] else 0, "seconds": seconds, **cost}
                    if value["search"] > int(route["selection"]) or (prefix == "R" and ("plan" in trace or enh)):
                        raise ValueError("有位置跨越项目开关或补搜预算")
                    if prefix == "R" and "rag_agent" not in nodes:
                        raise ValueError("上游未进入原生研究图")
                    if prefix in "AB" and row.get("answer_status") == "completed" and "calculation" not in enh:
                        raise ValueError("项目组缺少公共计算核验记录")
                    positions[ident, arm] = value
    return positions


def bootstrap(values):
    rng = Random(620150)
    sample = sorted(sum(rng.choices(values, k=len(values))) / len(values) for _ in range(4000))
    return [round(100 * sample[i], 2) for i in (99, 3899)]


def summary(rows):
    ids = sorted({i for i, _ in rows})
    arms, pairs = {}, {}
    for arm in C["arms"]:
        vals = [rows[i, arm] for i in ids]
        times = sorted(v["seconds"] for v in vals)
        arms[arm] = {"题数": len(vals), "联合达标": sum(v["joint"] for v in vals),
                     "答对": sum(v["answer_correct"] is True for v in vals),
                     "答案未知": sum(v["answer_correct"] is None for v in vals),
                     "引用未知": sum(v["citation_support"] is None for v in vals),
                     "耗时中位秒": round(statistics.median(times), 2),
                     "耗时P95秒": round(times[(95 * len(vals) + 99) // 100 - 1], 2),
                     "回读成功题": sum(v["pages"] > 0 for v in vals),
                     **{k: sum(v[k] or 0 for v in vals) for k in
                        ("search", "pdf_trigger", "pages", "input", "output", "unknown", "judge_input", "judge_output")}}
    for pair in PAIRS:
        x, y = pair
        metrics = {}
        for metric in ("joint", "answer_correct"):
            diffs = [int(rows[i, x][metric] is True) - int(rows[i, y][metric] is True) for i in ids]
            metrics[metric] = {"救回": diffs.count(1), "退步": diffs.count(-1), "净增": sum(diffs),
                               "百分点区间": bootstrap(diffs)}
        pairs[pair] = metrics
    interaction = [sum(sign * int(rows[i, arm]["joint"]) for arm, sign in zip("DCBA", (1,-1,-1,1))) for i in ids]
    return {"各组": arms, "配对": pairs, "交互": {"题数差": sum(interaction), "百分点区间": bootstrap(interaction)}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--accept-pilot", action="store_true")
    args = p.parse_args()
    rows = read_positions(args.root)
    ids = set(C["pilot"]) if args.accept_pilot else {r[2] for r in read_json(C["question_schedule"])["TimeGuard-RAG"]["答题及评分位置"]}
    if set(rows) != {(i, a) for i in ids for a in C["arms"]}:
        raise ValueError("逐题位置不完整")
    if args.accept_pilot:
        if not any(v["answer_status"] == "clarification" for v in rows.values()):
            raise ValueError("未验证公司不明时的澄清路径")
        freeze = {"identity": freeze_inputs(args.root), "positions": sorted(f"{i}-{a}" for i, a in rows),
                  "supplement_positions": sum(v["search"] for v in rows.values()),
                  "pdf_delivered_positions": sum(v["pages"] > 0 for v in rows.values())}
        write_json(args.root / "pilot-accepted.json", freeze)
        return
    write_json(args.root / "positions.json", list(rows.values()))
    results = {"全部": summary(rows), "剔除验收题": summary({k:v for k,v in rows.items() if not v["pilot"]})}
    for split in ("tune", "dev", "test"):
        results[split] = summary({k:v for k,v in rows.items() if v["split"] == split})
    write_json(args.root / "summary.json", results)


if __name__ == "__main__":
    main()
