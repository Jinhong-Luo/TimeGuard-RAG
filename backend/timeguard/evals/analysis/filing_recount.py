"""独立读取逐位置文件与样本，复算覆盖、错误、配对变化和时延，不依赖评测器。"""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import statistics


def read(file):
    return json.loads(file.read_text(encoding="utf-8"))


def sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def check(ok, key):
    if not ok:
        raise ValueError(str(key))


def decimal(text):
    plain = text.replace(",", "").replace("−", "-").rstrip("%").strip()
    return -Decimal(plain[1:-1]) if plain.startswith("(") else Decimal(plain)


def count(root):
    manifest, cases = read(root / "manifest.json"), read(root / "cases.json")
    check({k: sha(v) for k, v in cases.items()} == manifest["cases"], "样本变化")
    wanted = {(k, m) for k, case in cases.items() for m in (
        ["ungated", "gated"] if case["group"] == "temporal" else ["legacy", "literal", "decimal"])}
    check(len(wanted) == len(manifest["positions"]) and
          wanted == set(map(tuple, manifest["positions"])), "应有位置错误")
    outcomes, grouped, real = {}, defaultdict(list), defaultdict(list)
    for path in sorted((root / "results").glob("*.json")):
        row = read(path)
        key, method, result = row["key"], row["method"], row["result"]
        pair = key, method
        check(pair in wanted and pair not in outcomes, pair)
        case = cases[key]
        kind = case["group"]
        check(row["group"] == kind and row["sha"] == manifest["cases"][key] and row["ns"] > 0, pair)
        status = result["status"]
        if kind == "temporal":
            check(status in ("blocked", "allowed"), pair)
            ok = status == ("allowed" if case["expected"] else "blocked")
        else:
            check(status in ("computed", "rejected") and (status == "computed") == ("value" in result), pair)
            ops = case["choice"]["operands"]
            if status == "computed" and method != "legacy":
                check(len(ops) == len(result["cells"]), pair)
                for op, cell in zip(ops, result["cells"]):
                    check(decimal(op["number"]) == decimal(cell["raw"]) == Decimal(cell["value"]), pair)
                    check(cell["year"] == op["year"] and cell["unit"] == op["scale"] and
                          (not result["as_of"] or cell["published_at"] <= result["as_of"]), pair)
            if kind == "natural":
                ok = status == "computed"
                if method == "legacy":
                    check(ok == case["original"], "旧结果不一致 " + key)
                if ok and method == "decimal":
                    real["computed"].append(key)
                    if all(o["chunk_id"] in case["answer_markers"] for o in ops):
                        real["all_markers"].append(key)
            elif kind in ("printed", "ungrouped"):
                amount = decimal(ops[0]["number"]) - decimal(ops[1]["number"])
                expected = f"{amount} XXX {ops[0]['scale']}"
                check(expected == case["expected"], key)
                ok = result.get("value") == expected
            else:
                check(case["expected"] is None, key)
                ok = status == "rejected"
        check(ok == row["pass"], pair)
        outcomes[pair] = ok
        grouped[kind, method].append((row, ok))
    check(set(outcomes) == wanted, "存在缺失位置")
    manual = {}
    for (kind, method), batch in grouped.items():
        times = [r["ns"] for r, _ in batch]
        manual.setdefault(kind, {})[method] = {
            "n": len(batch), "passed": sum(ok for _, ok in batch), "median_ns": statistics.median(times),
            "total_ns": sum(times), "states": dict(Counter(r["result"]["status"] for r, _ in batch)),
            "failures": dict(Counter(r["result"]["reason"] for r, ok in batch if not ok))}
    check(read(root / "summary.json") == manual, "复算与汇总不一致")
    changes = defaultdict(Counter)
    for key, c in cases.items():
        if c["group"] == "temporal":
            comparisons = [("ungated", "gated")]
        else:
            comparisons = [("legacy", "decimal"), ("literal", "decimal")]
        for left, right in comparisons:
            a, b = outcomes[key, left], outcomes[key, right]
            label = "both" if a and b else "gain" if b else "loss" if a else "neither"
            changes[c["group"] + "/" + left][label] += 1
            if c["group"] == "natural" and left == "legacy":
                changes["split/" + c["split"]][label] += 1
                real[label].append(key)
    return dict(positions=len(wanted), cases=len(cases), missing=0, duplicates=0, conflicts=0,
                summary_sha=sha(manual), pairs=changes, natural=real)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    print(json.dumps(count(parser.parse_args().root), ensure_ascii=False, indent=2))
