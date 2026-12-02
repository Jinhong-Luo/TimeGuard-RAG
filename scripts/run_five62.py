"""按不同题号分批运行 R/A/B 研究前缀，从逐题文件恢复。"""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import fcntl
import json
import os
from pathlib import Path
import subprocess

from five62_bridge import CONFIG as C
from timeguard.common import Client, digest, read_json, read_jsonl
from timeguard.evals.baselines.matrix import frozen_index
from timeguard.evals.baselines.native_baseline import DEFAULT_RERANKER, PROVIDER, arm_config, container_worker
from timeguard.evals.baselines.run import chat_body
from timeguard.evals.financebench_paired import UPSTREAM, make_plan, save
from timeguard.retrieval.catalog import catalog


@contextmanager
def locked(root):
    with (root / "run.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def setup(root, rt, upstream, history):
    path = root / "setup.json"
    cfg = read_json("configs/r0-low.json")
    state = read_json("data/ingestion.json")
    index = frozen_index(Path("data/ingestion.json"), history, Path("data/financebench/queries.jsonl"))
    upstream_head = subprocess.check_output(["git", "-C", upstream, "rev-parse", "HEAD"], text=True).strip()
    if upstream_head != C["upstream"] or len(state["documents"]) != C["document_count"]:
        raise ValueError("索引或上游版本不匹配")
    instance = "timeguard_five62_" + digest(str(root.resolve()))[:12]
    alias = C["model"] + "@" + C["generation_effort"]
    cfg.update(model=f"{alias}@{instance}@{PROVIDER}", dataset_ids=[state["dataset_id"]])
    freeze = {"model": cfg["model"], "index": index, "upstream": upstream_head, "cli": rt["cli"],
              "config": digest(C), "upstream_files": {n: digest((upstream / n).read_bytes()) for n in UPSTREAM}}
    if path.exists():
        saved = read_json(path)
        if saved["freeze"] != freeze:
            raise ValueError("运行身份或索引已变化")
        return saved
    client = Client(cfg["base_url"])
    instances = client.request("GET", f"/providers/{PROVIDER}/instances")
    if not any(i["instance_name"] == instance for i in instances):
        client.request("POST", f"/providers/{PROVIDER}/instances", {
            "instance_name": instance, "api_key": rt["token"], "base_url": rt["base_url"],
            "region": "", "verify": False, "model_info": [{"model_name": alias, "model_type": ["chat"],
            "max_tokens": 32768, "extra": {"is_tools": True}}]})
    chat = client.request("POST", "/chats", chat_body(cfg, "default", instance))
    saved = {"chat_id": chat["id"], "dataset_id": state["dataset_id"], "model": cfg["model"], "freeze": freeze}
    save(path, saved)
    return saved


def prefixes(root, ids, queries, spec, on_result=None, *, prefix_order="RAB", max_attempts=None):
    known = {}
    attempts = Counter()
    if max_attempts is not None:
        for journal in (root / "generation").glob("*/started.jsonl"):
            attempts.update(item["position"] for item in read_jsonl(journal))
    for path in sorted((root / "generation").glob("*/results.jsonl")):
        with path.open(encoding="utf8") as stream:
            for line in stream:
                row = json.loads(line)
                if row["id"] in ids:
                    pos = row["position"]
                    if pos in known and known[pos]["status"] == "ok":
                        raise ValueError("已成功位置重复派发")
                    known[pos] = row
    planned = []
    for ident in ids:
        for prefix in prefix_order:
            pos = f"{ident}-{prefix}"
            if pos in known:
                if known[pos]["status"] == "ok":
                    continue
                from five62_outcomes import transport_failure
                failed = [e for e in known[pos]["native_trace"]["events"] if e.get("kind") == "bridge_request"
                          and (e.get("error") or (e.get("http_status") or 0) >= 400)]
                if not failed or not all(transport_failure(str(e.get("response") or e.get("error"))) or
                                         e.get("http_status") in (408, 503, 504) for e in failed):
                    raise RuntimeError("存在待诊断的非传输失败：" + pos)
            if max_attempts is not None and attempts[pos] >= max_attempts:
                raise RuntimeError("位置已达到正式尝试上限：" + pos)
            planned.append({**queries[ident], "prefix": prefix, "position": pos,
                            "pair_arm": "A0" if prefix == "R" else "A1"})
    if planned:
        folder = root / "generation" / f"{len(list((root / 'generation').glob('*'))):04d}"
        folder.mkdir(parents=True)
        rc = container_worker({**spec, "queries": planned, "concurrency": len(ids)}, folder, on_result)
        rows = read_jsonl(folder / "results.jsonl")
        if rc or len(rows) != len(planned) or any(r["status"] != "ok" for r in rows):
            raise RuntimeError("研究位置未完整，请查看本批逐题记录")
        known.update({r["position"]: r for r in rows})
    return [known[f"{i}-{p}"] for i in ids for p in prefix_order]


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("--upstream", type=Path, required=True)
    p.add_argument("--retrieval", type=Path, required=True)
    p.add_argument("--stage", choices=("pilot", "full"), required=True)
    p.add_argument("--pilot-prefixes-only", action="store_true", help="仅检查四题的真实原生研究轨迹")
    args = p.parse_args()
    os.umask(0o077)
    root = args.root.resolve()
    rt = read_json(root / "bridge.runtime.json")
    with locked(root):
        setup_record = setup(root, rt, args.upstream, args.retrieval)
        plan = make_plan(read_json(C["question_schedule"]), read_jsonl("data/financebench/queries.jsonl"))
        queries = {q["id"]: {k: q[k] for k in ("id", "question", "as_of", "split") if k in q} for q in plan}
        state = read_json("data/ingestion.json")
        spec = {k: setup_record[k] for k in ("model", "chat_id", "dataset_id")}
        spec.update(model_provider="bridge", model_endpoint=rt["base_url"], candidate="pair_a1", five62=True,
                    general_pdf_pairs=True, ordered_pairs=True, arm_config=arm_config("combined", DEFAULT_RERANKER),
                    timeout_seconds=2400, documents=catalog(read_jsonl("data/financebench/documents.jsonl"), state),
                    upstream_files=setup_record["freeze"]["upstream_files"])
        if args.stage == "pilot":
            ids = list(C["pilot"])
            rows = prefixes(root, ids, queries, spec)
            print("验收题研究前缀", dict(Counter(r["prefix"] for r in rows)), flush=True)
            if args.pilot_prefixes_only:
                return
        else:
            from five62_report import freeze_inputs
            if read_json(root / "pilot-accepted.json")["identity"] != freeze_inputs(root):
                raise ValueError("全量身份与四题验收后冻结的配置不同")
            ids = [i for i in queries if i not in C["pilot"]]
            offset = 0
            for width in [*C["ramp"][:-1], *([C["max_concurrent_questions"]] * len(ids))]:
                batch = ids[offset:offset + width]
                if not batch:
                    break
                from five62_outcomes import finish
                with ThreadPoolExecutor(max_workers=width) as graders:
                    futures = []
                    def dispatch(row):
                        if row["status"] == "ok":
                            futures.append(graders.submit(finish, root, [row["id"]], [row], rt, state))
                    rows = prefixes(root, batch, queries, spec, dispatch)
                    for future in futures:
                        future.result()
                finish(root, batch, rows, rt, state)
                offset += len(batch)
            return
        from five62_outcomes import finish
        finish(root, ids, rows, rt, state)


if __name__ == "__main__":
    main()
