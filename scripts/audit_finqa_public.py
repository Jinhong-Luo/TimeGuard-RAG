"""独立重算 FinQA 执行、逐题对齐、分流和四格表。保留官方符号等价作为外部参照。"""
import argparse
from collections import Counter
from hashlib import sha256
import json
import operator
from pathlib import Path
import re


def read(p):
    return json.loads(p.read_bytes())


def execute(seq, table):
    """用独立的栈和运算表复算，不依赖上游执行器。"""
    values = []
    ops = {"add(": operator.add, "subtract(": operator.sub, "divide(": operator.truediv,
           "multiply(": operator.mul, "exp(": operator.pow, "greater(": lambda x, y: "yes" if x > y else "no"}
    reducers = {"table_average(": lambda x: sum(x) / len(x), "table_sum(": sum, "table_max(": max, "table_min(": min}

    def value(x):
        x = x.strip().replace(",", "")
        if x.startswith("#"):
            return values[int(x[1:])]
        if x.startswith("const_"):
            x = x[6:].replace("m1", "-1")
        return float(x.rstrip("%")) / (100 if x.endswith("%") else 1)

    try:
        for i in range(0, len(seq) - 1, 4):
            op, a, b, end = seq[i:i + 4]
            if end != ")" or "(" in a or "(" in b:
                raise ValueError
            if op in reducers:
                raw = {r[0]: r[1:] for r in table}[a.strip()]
                values.append(reducers[op]([value(c.split("(")[0].replace("$", "")) for c in raw]))
            else:
                values.append(ops[op](value(a), value(b)))
        if not values:
            return 0, "n/a"
        return 0, values[-1] if isinstance(values[-1], str) else round(values[-1], 5)
    except (IndexError, KeyError, ArithmeticError, ValueError, TypeError):
        return 1, None


def tree(tokens):
    def expand(n):
        op, a, b, _ = tokens[4*n:4*n+4]

        def atom(x):
            if x.startswith("#"):
                assert 0 <= int(x[1:]) < n
                return expand(int(x[1:]))
            return ("v", x)

        pairs = [atom(a), atom(b)]
        return (op, tuple(sorted(pairs) if op in ("multiply(", "add(") else pairs))
    return expand((len(tokens) - 1) // 4 - 1)


def check(root, out):
    manifest = read(out / "manifest.json")
    for name, pin in manifest["pins"].items():
        assert sha256((root / name).read_bytes()).hexdigest() == pin
    gold = {r["id"]: r for r in read(root / "test.json")}
    given = {r["id"]: r["predicted"] for r in read(root / "example_predictions.json")}
    assert len(gold) == 1147 and len(given) == 1050
    ids = list(gold) if manifest["mode"] == "full" else list(given)[:8] + sorted(gold.keys() - given.keys())[:2]
    assert manifest["ids"] == ids and manifest["public_missing"] == sorted(set(ids) - given.keys())
    stats = read(out / "summary.json")
    result = {"originals": len(ids), "example_absent": len(manifest["public_missing"]), "duplicates": 0,
              "disagreements": 0, "missing_planned": 0, "methods": {}}
    paired = {}
    for m in ("first", "ranked", "example"):
        preds = read(out / f"{m}.json")
        records = read(out / f"{m}-rows.json")
        want = [q for q in ids if m != "example" or q in given]
        assert [p["id"] for p in preds] == [r["id"] for r in records] == want
        totals = {k: {"n": 0, "invalid": 0, "execution": 0, "program": 0} for k in ("all", "numeric")}
        matrix = {k: Counter() for k in ("hit", "exact", "gate")}
        paired[m] = {}
        blanks = 0
        for item, row in zip(preds, records, strict=True):
            q, prog = item["id"], item["predicted"]
            if m == "example":
                assert given[q] == prog
            original = gold[q]
            qa = original["qa"]
            target = qa["exe_ans"]
            numeric = type(target) in (float, int)
            bad, ans = execute(prog, original["table"])
            assert bad == row["invalid"] and (bad or ans == row["answer"]), (m, q, bad, ans, row)
            hit = not bad and ans == target
            ref = [v for tok in qa["program"].split(", ") for v in re.findall(r"[^()]+\(?|\)", tok)] + ["EOF"]
            exact = ref == prog
            eq = row["equal"]
            assert isinstance(eq, bool) and (not eq or hit)
            assert (numeric, hit, exact) == (row["numeric"], row["hit"], row["exact"]), q
            if bad or ans == "n/a":
                verdict = "review_invalid"
            elif not hit:
                verdict = "reject"
            else:
                verdict = "accept" if tree(prog) == tree(ref) else "review_conflict"
            assert verdict == row["gate"], q
            blanks += ans == "n/a" and not bad
            paired[m][q] = (hit, eq, numeric)
            for label in (["all", "numeric"] if numeric else ["all"]):
                totals[label]["n"] += 1
                totals[label]["invalid"] += bad
                totals[label]["execution"] += hit
                totals[label]["program"] += eq
            if numeric:
                for k, decision in zip(matrix, (hit, exact, verdict)):
                    suffix = ("accept" if decision else "reject") if type(decision) is bool else decision
                    matrix[k][("eq_" if eq else "neq_") + suffix] += 1
        totals.update(matrix)
        assert stats[m] == totals
        assert read(out / f"{m}-official.json") == [totals["all"][k] / len(want) for k in ("execution", "program")]
        result["methods"][m] = dict(**totals, blank=blanks)
    for label, subset in (("all", ids), ("numeric", [q for q in ids if paired["first"][q][2]])):
        result[label + "_paired"] = {key: Counter(f"{int(paired['first'][q][i])}{int(paired['ranked'][q][i])}"
                                                 for q in subset) for i, key in enumerate(("execution", "program"))}
    return result


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    print(json.dumps(check(**vars(cli.parse_args())), indent=2, sort_keys=True))
