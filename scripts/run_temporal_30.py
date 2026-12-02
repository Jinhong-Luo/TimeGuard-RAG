"""在冻结索引上运行 30 道时点题，按题号恢复七个实验位置。"""
import argparse
from pathlib import Path
from types import SimpleNamespace

from arm_e_inputs import prepare
from five62_outcomes import finish
from run_five62 import C, locked, prefixes, setup
from run_five62_arm_e import run as run_e
from timeguard.common import digest, read_json, read_jsonl
from timeguard.evals.baselines.native_baseline import DEFAULT_RERANKER, arm_config
from timeguard.evals.financebench_paired import save
from timeguard.retrieval.catalog import catalog


def run(root, upstream, retrieval, preflight):
    rt = read_json(root / "bridge.runtime.json")
    gold = root / "data/financebench/temporal_30.jsonl"
    query_file = gold.with_name("queries.jsonl")
    queries = {q["id"]: q for q in read_jsonl(query_file)}
    if len(queries) != 30 or any(set(q) != {"id", "question", "as_of", "split"} for q in queries.values()):
        raise ValueError("时点题数量或生成输入字段不符")
    state = read_json("data/ingestion.json")
    documents = catalog(read_jsonl("data/financebench/documents.jsonl"), state)
    if len(documents) != 84 or not all(d.get("published_at") and d.get("pdf_sha256") for d in documents):
        raise ValueError("缺少绑定原件的披露日期")
    setup_record = setup(root, rt, upstream, retrieval)
    baseline = read_json(root.parent / "five62/setup.json")
    if setup_record["freeze"]["index"] != baseline["freeze"]["index"]:
        raise ValueError("时点题与公开题的冻结索引不同")
    identity = {"题库": digest(gold.read_bytes()), "题面": digest(query_file.read_bytes()),
                "披露日": digest(documents), "索引": setup_record["freeze"]["index"],
                "生成": C["generation_effort"], "评分": C["judge_effort"]}
    freeze = root / "temporal-freeze.json"
    if freeze.exists() and read_json(freeze) != identity:
        raise ValueError("断点身份不同")
    save(freeze, identity)
    if preflight:
        print("已验证线上索引、题面隔离和全部披露日期", flush=True)
        return
    spec = {k: setup_record[k] for k in ("model", "chat_id", "dataset_id")}
    spec.update(model_provider="bridge", model_endpoint=rt["base_url"], candidate="pair_a1",
                five62=True, general_pdf_pairs=True, ordered_pairs=True,
                arm_config=arm_config("combined", DEFAULT_RERANKER), timeout_seconds=2400,
                documents=documents, upstream_files=setup_record["freeze"]["upstream_files"])
    pilot = ["T01", "T11", "T21"]
    groups = [pilot, [i for i in queries if i not in pilot]]
    ungated = root / "ungated"
    ungated.mkdir(exist_ok=True)
    for ids in groups:
        rows = prefixes(root, ids, queries, spec, max_attempts=4)
        finish(root, ids, rows, rt, state, gold_path=gold)
        rows = prefixes(ungated, ids, queries, {**spec, "disable_as_of": True}, prefix_order="B", max_attempts=4)
        finish(ungated, ids, rows, rt, state, gold_path=gold, arms={"D"})
    positions = [read_json(root / "judging" / q / (arm + ".json")) for q in queries for arm in "RABCD"]
    save(root / "positions.json", positions)
    prepare(root, root, expected_count=30)
    run_e(SimpleNamespace(root=root, source=root, gold=gold, ids=list(queries), workers=30))
    for q in queries:
        read_json(ungated / "judging" / q / "D.json")
        read_json(root / "E" / q / "结果.json")
    print("已落盘 210 个待统计位置", flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in ("root", "upstream", "retrieval"):
        p.add_argument("--" + arg, required=True, type=Path)
    p.add_argument("--preflight", action="store_true")
    args = p.parse_args()
    with locked(args.root):
        run(args.root, args.upstream, args.retrieval, args.preflight)
