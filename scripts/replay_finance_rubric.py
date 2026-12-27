"""生成金融评分回归矩阵；不调用模型，不把扰动当作原始问答。"""
import argparse
from collections import Counter
from dataclasses import asdict
import os
from pathlib import Path
import platform
import subprocess
import sys

from timeguard.common import digest, read_json, write_json
from timeguard.evals.analysis.five62_cards import PINS, load_frozen, require
from timeguard.evals.finance_rubric import score, fingerprint
from timeguard.evals.trials.finance_controls import oracle, project, variants

METHODS = ("scalar", "scope", "bound")
TRUTH = {"original": "pass", "equivalent": "pass", "format": "pass", "number": "fail",
         "scale": "fail", "period": "fail", "sign": "fail", "issuer": "fail", "body": "fail",
         "no_period": "review", "no_source": "review"}
PILOT = {"03029", "02987", "02981"}


def metric(records, name):
    table = Counter((item["truth"], item["results"][name].split(":")[0]) for item in records)
    return {f"{a}_{b}": table[a, b] for a in ("pass", "fail", "review") for b in ("pass", "fail", "review")}


def persist(path, obj):
    if path.exists():
        require(read_json(path) == obj, "断点内容或版本不同，请换新批次")
    else:
        part = path.with_suffix(".part")
        write_json(part, obj)
        os.replace(part, path)


def run(root, gold, out, mode):
    questions, inputs, positions, history, source = load_frozen(root, gold)
    anchors, scope, registered = [], [], {}
    for q in sorted(questions):
        if mode == "pilot" and q[-5:] not in PILOT:
            continue
        g = questions[q]
        a, reason = project(g, inputs[q])
        scope.append({"id": q, "split": g["split"], "eligibility": reason, "joint": positions[q, "D"]["joint"]})
        if a:
            anchors.append(a)
        context = inputs[q]["citation_context"]
        if context["mapping_status"] == "mapped":
            registry = registered.setdefault(g["split"], set())
            for cite in context["citations"]:
                registry.add(fingerprint(cite["document_name"], cite["content"]))
    require(len(scope) == (3 if mode == "pilot" else 150), "入口题数")
    require(len(anchors) >= 3 and (mode != "pilot" or len(anchors) == 3), "可核对的短答不足")
    version = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    files = [Path(__file__), Path("backend/timeguard/evals/finance_rubric.py"),
             Path("backend/timeguard/evals/trials/finance_controls.py"),
             Path("backend/timeguard/evals/analysis/five62_cards.py")]
    manifest = {"commit": version, "files": {p.name: digest(p.read_bytes()) for p in files}, "mode": mode,
                "frozen": PINS, "pointer_grade_hash": source, "python": platform.python_version(),
                "python_exe": sys.executable, "scope": scope, "methods": list(METHODS),
                "expected": [[a.ident, k, m] for a in anchors for k in TRUTH for m in METHODS],
                "seeds": None, "repeats": 1, "model_calls": 0, "device": "cpu"}
    persist(out / "manifest.json", manifest)
    records = []
    for a in anchors:
        donor = next(b for b in anchors if b.split == a.split and b.company != a.company)
        batch = []
        path = out / "rows" / (a.ident + ".json")
        if path.exists():
            batch = read_json(path)
            require({x["variant"] for x in batch} == set(TRUTH) and len(batch) == len(TRUTH)
                    and all(x["id"] == a.ident and x["truth"] == TRUTH[x["variant"]]
                            and set(x["results"]) == set(METHODS) for x in batch), "断点位置不完整")
        else:
            for name, claim in variants(a, donor):
                truth = oracle(a, claim)
                require(truth == TRUTH[name], "反事实没有预期效力")
                results = score(claim, a.target, registered[a.split])
                # 文件只保存短答与内容指纹，原文保留在已有私有目录。
                batch.append({"id": a.ident, "split": a.split, "variant": name, "truth": truth,
                              "value": claim.value, "period": claim.period, "unit": a.unit,
                              "refs": [list(fingerprint(*c)) for c in claim.citations],
                              "claim_sha": digest(asdict(claim)), "results": dict(zip(METHODS, results, strict=True))})
            require(len({v["claim_sha"] for v in batch}) == len(TRUTH), "扰动重复或空操作")
            persist(path, batch)
        records.extend(batch)
        if len(records) == 11:
            print("首题已写入，11 条记录", flush=True)
    result = {"history": history, "selection": dict(Counter(row["eligibility"] for row in scope)),
              "n_questions": len(scope), "n_anchors": len(anchors), "companies": len({a.company for a in anchors}),
              "n_cases": len(records), "n_scores": len(records) * len(METHODS), "by_split": {}, "by_type": {}}
    for name, splits in {"all": ("tune", "dev", "test"), "tune": ("tune",),
                         "dev_test": ("dev", "test"), "dev": ("dev",), "test": ("test",)}.items():
        part = [item for item in records if item["split"] in splits]
        result["by_split"][name] = {m: metric(part, m) for m in METHODS}
    for name in TRUTH:
        result["by_type"][name] = {m: dict(Counter(row["results"][m] for row in records
                                                   if row["variant"] == name)) for m in METHODS}
    require(result["n_scores"] == len(manifest["expected"]), "计数错位")
    persist(out / "summary.json", result)
    print(result["selection"], result["n_cases"], result["n_scores"], result["by_split"]["all"], flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    for option in ("root", "gold", "out"):
        cli.add_argument("--" + option, required=True, type=Path)
    cli.add_argument("--mode", choices=["pilot", "full"], required=True)
    run(**vars(cli.parse_args()))
