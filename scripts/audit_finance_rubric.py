"""独立复算：从原指针、短答、引文指纹与逐例结果核对；不导入判分器、造题器或其汇总函数。"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from statistics import median


def check(ok, field):
    if not ok:
        raise ValueError("独立复算不符：" + str(field))


def read(path):
    return json.loads(path.read_bytes())


def source(material):
    refs = material["citation_context"]["citations"]
    return sorted((c["document_name"].lower(),
                   sha256(json.dumps(" ".join(c["content"].split()), ensure_ascii=False).encode()).hexdigest())
                  for c in refs)


def verify(root, out):
    plan = read(out / "manifest.json")
    summary = read(out / "summary.json")
    scores, material, all_keys = {}, {}, set()
    original = {}
    for folder in sorted((root / "judging").glob("financebench_id_*")):
        q = folder.name
        for arm in "RABCD":
            ptr = read(folder / f"{arm}.json")
            grade = read(folder / ptr["judge"])
            a, c = grade["answer_correct"], grade["citation_support"]
            check(q == grade["id"] == ptr["id"] and arm == ptr["arm"], q)
            scores[q, arm] = a is True and c is True
            if arm == "D":
                sig = grade.get("prior_signature", ptr["signature"])
                payload = read(folder / f"{sig}-request.json")
                material[q] = json.loads(payload["messages"][-1]["content"])
                original[q] = source(material[q])
    positions = read(root / "positions.json")
    check(len(scores) == len(positions) == 750 and len(material) == 150, "原始分母")
    check(set(scores) == {(r["id"], r["arm"]) for r in positions}, "原始位置")
    clock = {(r["id"], r["arm"]): r["seconds"] for r in positions}
    totals = {a: sum(scores[q, a] for q in material) for a in "RABCD"}
    for a, count in totals.items():
        check(count == summary["history"][a]["联合达标"], a)
    for a in "RBC":
        signed = [int(scores[q, "D"]) - int(scores[q, a]) for q in material]
        delta = median(clock[q, "D"] - clock[q, a] for q in material)
        check({"gain": signed.count(1), "loss": signed.count(-1), "median_extra_s": round(delta, 2)}
              == summary["history"]["D-" + a], a)
    groups = {x["id"]: x["split"] for x in plan["scope"] if x["eligibility"] == "included"}
    check(Counter(item["eligibility"] for item in plan["scope"]) == summary["selection"], "筛选汇总")
    methods = ("scalar", "scope", "bound")
    legal = {"original", "equivalent", "format"}
    invalid = {"number", "sign", "period", "scale", "issuer", "body"}
    boundary = {"no_period", "no_source"}
    wanted = {(q, k, m) for q in groups for k in legal | invalid | boundary for m in methods}
    check(len(plan["expected"]) == len(wanted) and set(map(tuple, plan["expected"])) == wanted, "计划位置")
    counters, errors = Counter(), Counter()
    distinct = set()
    for file in sorted((out / "rows").glob("*.json")):
        for row in read(file):
            q, kind, split = row["id"], row["variant"], row["split"]
            check(file.stem == q and groups[q] == split, "题号或分区")
            check((q, row["claim_sha"]) not in distinct, "重复声明")
            distinct.add((q, row["claim_sha"]))
            expected = "pass" if kind in legal else "review" if kind in boundary else "fail"
            check(row["truth"] == expected, "预设标签")
            refs = sorted(map(tuple, row["refs"]))
            if kind == "no_source":
                check(not refs, kind)
            elif kind == "issuer":
                issuers = lambda pairs: {d.rsplit("_", 2)[0] for d, _ in pairs}
                check(bool(refs) and issuers(refs).isdisjoint(issuers(original[q])), kind)
            elif kind == "body":
                check(refs != original[q] and [d for d, _ in refs] == [d for d, _ in original[q]], kind)
            else:
                check(refs == original[q], kind)
            if kind == "original":
                check(row["value"] in material[q]["candidate_answer"] and
                      row["period"][2:] in material[q]["candidate_answer"][:185], "短答溯源")
            for method, verdict in row["results"].items():
                key = q, kind, method
                check(key in wanted and key not in all_keys, "重复或计划外位置")
                all_keys.add(key)
                decision = verdict.partition(":")[0]
                check(decision in {"pass", "fail", "review"}, decision)
                for block in ["all", split] + (["dev_test"] if split != "tune" else []):
                    counters[block, method, expected + "_" + decision] += 1
                errors[kind, method, verdict] += 1
    check(all_keys == wanted and len(all_keys) == summary["n_scores"], "缺失位置")
    check(len(distinct) == summary["n_cases"] == len(groups) * 11, "派生数")
    for block in ("all", "tune", "dev_test", "dev", "test"):
        for method in methods:
            recorded = Counter(summary["by_split"][block][method])
            counted = Counter({k: n for (b, m, k), n in counters.items() if (b, m) == (block, method)})
            check(recorded == counted, (block, method))
    for kind in legal | invalid | boundary:
        for method in methods:
            check(summary["by_type"][kind][method] == {
                v: n for (k, m, v), n in errors.items() if (k, m) == (kind, method)}, (kind, method))
    return {"verified": True, "history": totals, "n_included": len(groups), "scores": len(all_keys),
            "missing": len(wanted - all_keys), "duplicates": 0, "by_split": dict(Counter(groups.values())),
            "per_method": {m: {k: n for (b, name, k), n in counters.items() if (b, name) == ("all", m)}
                           for m in methods}, "original_not_joint": sum(not scores[q, "D"] for q in groups),
            "rows_sha256": sha256(b"".join(f.read_bytes() for f in sorted((out / "rows").glob("*.json")))).hexdigest()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for flag in ("root", "out"):
        parser.add_argument("--" + flag, type=Path, required=True)
    print(json.dumps(verify(**vars(parser.parse_args())), ensure_ascii=False, indent=2))
