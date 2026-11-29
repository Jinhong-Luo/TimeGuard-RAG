"""用冻结通用研究代码生成共享状态，再在独立目录核对缺项和评分。"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

from timeguard.evals.financebench_paired import (catalog, read_jsonl, read_json, UPSTREAM, digest,
                                                arm_config, DEFAULT_RERANKER, container_worker)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--setup", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=3)
    parser.add_argument("--batch-size", type=int, default=12)
    parser.add_argument("--start-at", type=int, default=0)
    parser.add_argument("--audit-workers", type=int, default=1)
    parser.add_argument("--model-provider", choices=("openai", "bridge"), default="openai")
    parser.add_argument("--bridge-runtime", type=Path)
    args = parser.parse_args()
    if min(args.workers, args.batch_size, args.audit_workers) < 1 or not 0 <= args.start_at < 150:
        parser.error("批次、并发数或起始位置不合法")
    os.umask(0o077)
    root = args.output.resolve()
    root.mkdir(exist_ok=True, parents=True)
    setup = read_json(args.setup)
    state = read_json("data/ingestion.json")
    if state["dataset_id"] != setup["dataset_id"]:
        raise ValueError("数据集不匹配")
    spec = {k: setup[k] for k in ("chat_id", "dataset_id", "model")}
    spec.update(model_provider=args.model_provider, model_endpoint=setup["bridge_base_url"], candidate="pair_a1",
                ordered_pairs=True, general_pdf_pairs=True, arm_config=arm_config("combined", DEFAULT_RERANKER),
                concurrency=args.workers, timeout_seconds=1200,
                documents=catalog(read_jsonl("data/financebench/documents.jsonl"), state),
                upstream_files={n: digest(Path("vendor/ragflow", n).read_bytes()) for n in UPSTREAM})
    rows = read_jsonl("data/financebench/queries.jsonl")
    if len({r["id"] for r in rows}) != 150 or len(rows) != 150:
        raise ValueError("题单与计划不一致")
    # 续跑允许变更批宽；拒绝与其他目录中已经派发的位置重叠。
    positions = {}
    for path in root.glob("*/started.jsonl"):
        for record in read_jsonl(path):
            pos = record["position"]
            if pos in positions:
                raise ValueError("历史位置重复派发")
            positions[pos] = path.parent
    for start in range(args.start_at, 150, args.batch_size):
        batch = root / f"{start:03}"
        batch.mkdir(exist_ok=True)
        queries = [{**{k: r[k] for k in ("id", "split", "question", "as_of") if k in r},
                    "position": "FB-" + r["id"].split("_")[-1] + "-A1", "pair_arm": "A1"}
                   for r in rows[start:start+args.batch_size]]
        if any(positions.get(q["position"], batch) != batch for q in queries):
            raise ValueError("批次与已派发的位置重叠")
        results = batch / "results.jsonl"
        if not results.exists():
            container_worker({**spec, "queries": queries}, batch)
        if {r["id"] for r in read_jsonl(results)} != {q["id"] for q in queries}:
            raise RuntimeError("批次不完整，请检查开始标记后处理")
        options = ["--bridge-runtime", str(args.bridge_runtime)] if args.model_provider == "bridge" else []
        if options and not args.bridge_runtime:
            parser.error("模型桥需要运行配置")
        subprocess.run([sys.executable, str(Path(__file__).with_name("audit_pdf_branch.py")),
                        str(batch), "--grade", "--workers", str(args.audit_workers), *options], check=True)
        print("已完成", start + len(queries), flush=True)


if __name__ == "__main__":
    main()
