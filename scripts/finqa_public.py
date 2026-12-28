"""冻结 FinQA 原始候选、运行上游评测器，并为独立复核保留每个中间结果。"""
import argparse
from collections import Counter
import contextlib
from hashlib import sha256
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import time

from timeguard.evals.finqa_programs import program, triage

PINS = {"evaluate.py": "845cd131cab843eceff256cf6d392978cc470a7da4a80107beb56027fdca5c13",
        "test.json": "831dbfb2e785dbc227f895ce3f24046433467aec67b09db2bd6ac7692a8a30dc",
        "example_predictions.json": "cdd96086e5086cd5544f4e92885fc71635fe812b628a455fdc882adaaa9b4e9e"}


def freeze(path, data):
    raw = json.dumps(data, ensure_ascii=False, sort_keys=True, indent=1).encode()
    if path.exists():
        if path.read_bytes() != raw:
            raise ValueError("已有版本、清单或结果不一致")
    else:
        temp = path.with_suffix(".partial")
        temp.write_bytes(raw)
        temp.replace(path)


def load_official(folder):
    for name, pin in PINS.items():
        if sha256((folder / name).read_bytes()).hexdigest() != pin:
            raise ValueError(f"上游输入发生变化 {name}")
    spec = importlib.util.spec_from_file_location("official_finqa", folder / "evaluate.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def summarize(rows):
    # 独立原题分母。仅对有公开预测的单值候选计算分歧。
    numeric = [r for r in rows if r["numeric"]]
    stats = {}
    for label, part in (("all", rows), ("numeric", numeric)):
        stats[label] = {"n": len(part), "invalid": sum(r["invalid"] for r in part),
                        "execution": sum(r["hit"] for r in part),
                        "program": sum(r["equal"] for r in part)}
    for method in ("hit", "exact", "gate"):
        counts = Counter()
        for r in numeric:
            policy = r["gate"] if method == "gate" else ("accept" if r[method] else "reject")
            counts[("eq_" if r["equal"] else "neq_") + policy] += 1
        stats[method] = dict(counts)
    return stats


def run(root, out, mode):
    start = time.monotonic()
    upstream = load_official(root)
    data = json.loads((root / "test.json").read_bytes())
    examples = json.loads((root / "example_predictions.json").read_bytes())
    by_id = {r["id"]: r for r in data}
    existing = {r["id"]: r["predicted"] for r in examples}
    if len(data) != len(by_id) or len(existing) != len(examples) or not existing.keys() <= by_id.keys():
        raise ValueError("题号重叠或预测缺少原题")
    ids = list(by_id)
    if mode == "pilot":
        ids = list(existing)[:8] + sorted(by_id.keys() - existing.keys())[:2]
    out.mkdir(parents=True, exist_ok=True)
    manifest = {"pins": PINS, "mode": mode, "ids": ids, "public_missing": sorted(set(ids) - existing.keys()),
                "commit": subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip(),
                "methods": ["first", "ranked", "example"], "calls": 0,
                "python": sys.version, "repeats": 1, "seed": None,
                "metrics": ["execution_accuracy", "program_accuracy", "false_accept_vs_program",
                            "false_reject_vs_program", "review"]}
    freeze(out / "manifest.json", manifest)
    totals = {}
    # 先从白名单输入独立生成两套程序。公开示例不进生成器，缺失位置不补成示例。
    for method in ("first", "ranked", "example"):
        predictions = []
        for q in ids:
            row = by_id[q]
            if method == "example":
                if q not in existing:
                    continue
                candidate = existing[q]
            else:
                candidate = program(row["qa"]["question"], row["table"], row["pre_text"] + row["post_text"],
                                    ranked=method == "ranked")
            predictions.append({"id": q, "predicted": candidate})
        freeze(out / f"{method}.json", predictions)
    for method in ("first", "ranked", "example"):
        path = out / f"{method}.json"
        predictions = json.loads(path.read_bytes())
        dest = out / f"{method}-rows.json"
        if dest.exists():
            rows = json.loads(dest.read_bytes())
        else:
            rows = []
            for i, pred in enumerate(predictions):
                q = pred["id"]
                row = by_id[q]
                a = row["qa"]
                p = pred["predicted"]
                gold = upstream.program_tokenization(a["program"])
                invalid, answer = upstream.eval_program(p, row["table"])
                equal = bool(upstream.equal_program(gold, p))
                hit = not invalid and answer == a["exe_ans"]
                if equal and not hit:
                    raise ValueError("上游程序等价与执行命中冲突 " + q)
                rows.append(dict(id=q, numeric=isinstance(a["exe_ans"], (int, float)), invalid=int(invalid),
                                 answer=answer, hit=bool(hit), equal=equal, exact=p == gold,
                                 gate=triage(gold, p, not invalid and answer != "n/a", hit)))
                if i == 0:
                    print(method, "首个程序已执行", flush=True)
            freeze(dest, rows)
        if len(rows) != len(predictions):
            raise ValueError("预测与逐题记录错位")
        # 原封调用官方聚合入口，保留原始输出。公开样例全量时直接用上游文件。
        actual = root / "example_predictions.json" if mode == "full" and method == "example" else path
        score_path = out / (method + "-official.json")
        if score_path.exists():
            acc = json.loads(score_path.read_bytes())
        else:
            with (out / f"{method}-official.log").open("w") as log, contextlib.redirect_stdout(log):
                acc = list(upstream.evaluate_result(str(actual), str(root / "test.json")))
            freeze(score_path, acc)
        stats = summarize(rows)
        if any(stats["all"][k] / len(rows) != acc[j] for j, k in enumerate(("execution", "program"))):
            raise ValueError("逐题汇总与上游入口不一致")
        totals[method] = stats
        print(method, stats, flush=True)
    freeze(out / "summary.json", totals)
    print("用时", round(time.monotonic() - start, 3))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--mode", choices=("pilot", "full"), required=True)
    run(**vars(cli.parse_args()))
