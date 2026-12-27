"""单进程离线对照，冻结输入、应有位置和逐位置断点，不调用模型。"""
import argparse
from collections import Counter
from itertools import groupby
import json
import os
from pathlib import Path
import platform
from statistics import median
import subprocess
import time

import pydantic

from timeguard.common import digest, read_json, read_jsonl, write_json
from timeguard.evals.trials.filing_inputs import (
    cited_pages, frozen_plans, index_by, load_questions, require, table_probes, temporal_probes,
)
from timeguard.evidence.arm_e_calculation import calculate, verify
from timeguard.evidence.citation_spans import visible_sections
from timeguard.evidence.operands import Operand
from timeguard.research.cited_calculation import FilingWindow, filing_catalog, trace_calculation

METHODS = ("legacy", "literal", "decimal")


def original(messages, choice):
    chunks = {str(n): {"content": text} for n, (_, text) in visible_sections(messages).items()}
    try:
        ops = [Operand.model_validate(item) for item in choice["operands"]]
        for op in ops:
            verify(op, chunks)
        return dict(status="computed", value=calculate(choice["metric"], ops), reason="")
    except (ValueError, KeyError, ArithmeticError, TypeError) as exc:
        return dict(status="rejected", reason=str(exc).splitlines()[0])


def run_one(case, method, documents):
    if case["group"] == "temporal":
        reason = "ok" if method == "ungated" else FilingWindow(
            case["question"], documents, case["as_of"]).check(case["title"])
        return dict(status="allowed" if reason == "ok" else "blocked", reason=reason)
    if method == "legacy":
        return original(case["messages"], case["choice"])
    return trace_calculation(case["question"], case["messages"], case["choice"], documents,
                             as_of=case.get("as_of"), equivalent=method == "decimal")


def measure(case, result):
    if case["group"] == "natural":
        return result["status"] == "computed"
    if case["group"] == "temporal":
        return (result["status"] == "allowed") == case["expected"]
    return (result["status"] == "rejected" if case["expected"] is None
            else result.get("value") == case["expected"])


def summarize(rows):
    summary = {}
    ordered = sorted(rows, key=lambda r: (r["group"], r["method"]))
    for (group, method), group_rows in groupby(ordered, key=lambda r: (r["group"], r["method"])):
        batch = list(group_rows)
        times = sorted(r["ns"] for r in batch)
        summary.setdefault(group, {})[method] = dict(
            n=len(batch), passed=sum(r["pass"] for r in batch), median_ns=median(times), total_ns=sum(times),
            states=dict(Counter(r["result"]["status"] for r in batch)),
            failures=dict(Counter(r["result"]["reason"] for r in batch if not r["pass"])))
    return summary


def task_set(args):
    questions, _ = load_questions(args.data, args.five)
    dates = read_json("configs/filing_dates.json")
    ledger = read_jsonl(args.data / "documents.jsonl")
    require(len(dates) == len(ledger) == 84 and len({r["company"] for r in ledger}) == 32, "目录数量错误")
    if args.metadata_only:
        require(not args.plans, "真实选数重放须校对原件")
        docs = [dict(r | dates[r["doc_name"]], id=r["doc_name"]) for r in ledger]
    else:
        docs = filing_catalog(args.data)
    metadata = {"queries": digest(questions), "catalog": digest(dates),
                "positions": digest((args.five / "positions.json").read_bytes()),
                "documents": digest(ledger), "pdf_verified": not args.metadata_only}
    if args.plans:
        cases = list(frozen_plans(args.plans, questions))
        metadata.update(identities=150, skipped=86, candidates=len(cases))
        require(len(cases) == 64, "选数样本数改变")
    else:
        by_name = {d["doc_name"]: d for d in docs}
        pages = cited_pages(args.five, questions, by_name)
        cases = list(table_probes(pages, by_name))
        metadata.update(identities=150, pages=len(pages), rows=sum(c["group"] == "printed" for c in cases),
                        share_rows=sum(c["group"] == "shares" for c in cases),
                        sources=len({c["source"] for c in cases}),
                        eligible_pages=len({c["key"].rsplit("/", 2)[0] for c in cases}),
                        temporal_sha=digest(args.temporal.read_bytes()))
        temporal = list(temporal_probes(args.temporal))
        require(len(temporal) == 40 and len(pages) == 110 and len(cases) == 180*6+2, "补测清单改变")
        cases += temporal
    if args.pilot:
        if args.plans:
            cases = [c for c in cases if c["key"][-5:] in {"00216", "04458", "05915", "00070"}]
        else:
            cases = cases[:12] + [c for c in cases if c["key"].split("/")[0] in {"T01", "T11", "T21"}]
    return metadata, docs, index_by(cases, lambda c: c["key"])


def atomic(path, value):
    temp = path.with_suffix(".tmp")
    write_json(temp, value)
    temp.replace(path)


def methods(group):
    return ("ungated", "gated") if group == "temporal" else METHODS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, required=True)
    parser.add_argument("--five", type=Path, required=True)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plans", type=Path)
    mode.add_argument("--temporal", type=Path)
    parser.add_argument("--pilot", action="store_true")
    parser.add_argument("--metadata-only", action="store_true", help="离线归档无原件时，按冻结原页指纹核对")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--stop-after", type=int, help="小试断点校准")
    args = parser.parse_args()
    require(not args.stop_after or args.pilot, "只允许小试模拟中断")
    root = args.out
    root.mkdir(parents=True, exist_ok=True)
    sources = {str(p.as_posix()): digest(p.read_bytes()) for p in sorted(Path("backend/timeguard").rglob("*.py"))}
    version = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    status = subprocess.check_output(["git", "status", "--porcelain"], text=True)
    require(args.pilot or not status, "正式运行要求干净工作树")
    info, docs, cases = task_set(args)
    positions = [(k, m) for k, case in cases.items() for m in methods(case["group"])]
    manifest = dict(input=info, python=platform.python_version(), pydantic=pydantic.__version__,
                    platform=platform.platform(), code=version, source=digest(sources), pilot=args.pilot,
                    model_requests=0, workers=1, seed=None, cases={k: digest(v) for k, v in cases.items()},
                    positions=[list(x) for x in positions])
    path = root / "manifest.json"
    if path.exists():
        require(read_json(path) == manifest, "版本、环境或清单变化，须另开批次")
    else:
        require(not list(root.iterdir()), "输出目录已占用")
        atomic(path, manifest)
        atomic(root / "cases.json", cases)
    require(read_json(root / "cases.json") == cases, "私有输入改变")
    folder = root / "results"
    folder.mkdir(exist_ok=True)
    records, dispatched = [], 0
    for idx, (key, method) in enumerate(positions):
        case = cases[key]
        file = folder / f"{idx:05d}.json"
        identity = dict(key=key, method=method, group=case["group"], sha=manifest["cases"][key])
        if file.exists():
            entry = read_json(file)
            require(all(entry[k] == v for k, v in identity.items()) and
                    entry["pass"] == measure(case, entry["result"]), "已有位置不匹配")
        else:
            start = time.perf_counter_ns()
            result = run_one(case, method, docs)
            elapsed = time.perf_counter_ns() - start
            if method == "legacy" and case["group"] == "natural":
                require(measure(case, result) == case["original"], "旧实现未复现 " + key)
            entry = dict(**identity, ns=elapsed, result=result)
            entry["pass"] = measure(case, result)
            atomic(file, entry)
            dispatched += 1
        records.append(entry)
        if len(records) == 1 or len(records) % 500 == 0:
            print(os.getpid(), len(records), "/", len(positions), flush=True)
        if args.stop_after and dispatched >= args.stop_after:
            print("模拟中断", dispatched)
            return
    require(len(list(folder.glob("*.json"))) == len(positions), "多余位置")
    report = summarize(records)
    atomic(root / "summary.json", report)
    print(json.dumps(dict(positions=len(records), dispatched=dispatched, data=info,
          result={k: {m: v["passed"] for m, v in values.items()} for k, values in report.items()}),
          ensure_ascii=False))


if __name__ == "__main__":
    main()
