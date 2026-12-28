"""从原表和封存的预测重新计算。这里不导入预测器，也不复用其取数、算术或证据判定。"""
import argparse
from collections import defaultdict, Counter
import contextlib
import csv
from decimal import Decimal, ROUND_HALF_UP
import hashlib
import importlib.util
import json
import math
import operator
from pathlib import Path
import random
import re
import statistics


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def num(s):
    if s == "const_2":
        return 2.0
    return float(s.removesuffix("%")) / (100 if s.endswith("%") else 1)


def cell(raw):
    s = re.sub(r"[,$ ]", "", str(raw).strip()).replace("−", "-")
    s = re.sub(r"^\((.+)\)$", r"-\1", s)
    if re.fullmatch(r"-?(?:[0-9]+\.?[0-9]*|\.[0-9]+)%?", s):
        return num(s)
    return None


def replay(tokens):
    ops = {"add(": operator.add, "subtract(": operator.sub, "divide(": operator.truediv}
    history = []
    if tokens[0] == "skip(":
        return "n/a"
    assert tokens[-1] == "EOF" and len(tokens) in (5, 9)
    for k in range(0, len(tokens)-1, 4):
        assert tokens[k+3] == ")"
        a, b = [history[int(s[1:])] if s.startswith("#") else num(s) for s in tokens[k+1:k+3]]
        if tokens[k] == "divide(" and not b:
            return "n/a"
        history.append(ops[tokens[k]](a, b))
    return round(history[-1], 5)


def flags(names, broken):
    return {name: [True, name not in broken] for name in names}


def review_dev(root, out, ids):
    raw = root / "raw"
    script = raw / "finqa-evaluate.py"
    assert digest(script) == "845cd131cab843eceff256cf6d392978cc470a7da4a80107beb56027fdca5c13"
    spec = importlib.util.spec_from_file_location("official_program", script)
    upstream = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(upstream)
    examples = read(raw / "finqa-dev.json")
    assert [i["id"] for i in examples] == list(ids["dev"]) and len(examples) == 883
    paired = []
    variants = Counter()
    rejected = {}
    for arm in ("order", "header"):
        plans = read(out / f"{arm}.json")
        scores = read(out / f"{arm}-grades.json")
        submissions = read(out / f"{arm}-submission.json")
        metrics = read(out / "scores.json")[arm]
        rows = []
        for item, p, g, submit in zip(examples, plans, scores, submissions, strict=True):
            assert item["id"] == p["id"] == g["id"] == submit["id"]
            pred, refs = submit["predicted"], p["refs"]
            assert pred == p["predicted"]
            qa, table = item["qa"], item["table"]
            assert not refs if pred[0] == "skip(" else len(refs) == 2
            swap = False
            for position, (i, j, literal) in enumerate(refs, 1):
                assert i > 0 and j > 0 and cell(table[i][j]) == num(literal) == num(pred[position])
                swap |= any(cell(s) not in (None, num(literal)) for s in table[i][1:len(table[0])])
            answer = replay(pred)
            valid = answer != "n/a"
            exe = valid and answer == qa["exe_ans"]
            gold = set(qa["gold_inds"])
            src = bool(refs) and gold == {f"table_{r[0]}" for r in refs}
            # 程序等价沿用官方符号判定，另用上面的独立解释器复算执行分。
            prog = bool(upstream.equal_program(upstream.program_tokenization(qa["program"]), pred))
            text = any(x.startswith("text_") for x in gold)
            expected = dict(valid=valid, exe=exe, prog=prog, source=src, joint=src and exe,
                            answer=answer, text=text)
            assert all(g[k] == v for k, v in expected.items()), (item["id"], g, expected)
            if arm == "header" and valid:
                names = ["original", "column", "missing", "equal"] if swap else []
                assert g["faults"] == flags(names, {"column", "missing"})
                variants.update(names)
            rows.append(dict(expected, id=p["id"], group=ids["dev"][p["id"]], ns=p["ns"]))
        assert len(rows) == metrics["n"]
        assert sum(r["ns"] for r in rows) == metrics["ns"]
        for k in ("valid", "exe", "prog", "source", "joint", "text"):
            assert sum(r[k] for r in rows) == metrics[k]
        rejected[arm] = dict(short=sum(not p["refs"] for p in plans),
                             zero=sum(bool(p["refs"]) and not g["valid"] for p, g in zip(plans, rows)))
        paired.append(rows)
    return list(zip(*paired)), dict(variants), rejected


def compare(pairs):
    result = dict(n=len(pairs), companies=len({a["id"].split("/")[0] for a, b in pairs}))
    for key in ("valid", "exe", "prog", "source", "joint"):
        result[key] = [sum(a[key] for a, b in pairs), sum(b[key] for a, b in pairs),
                       sum(not a[key] and b[key] for a, b in pairs),
                       sum(a[key] and not b[key] for a, b in pairs)]
    return result


def interval(pairs, key):
    groups = defaultdict(list)
    for a, b in pairs:
        groups[a["id"].split("/")[0]].append(b[key]-a[key])
    units = [(sum(v), len(v)) for v in groups.values()]
    rng, reps = random.Random(1228), []
    for _ in range(2000):
        sample = rng.choices(units, k=len(units))
        reps.append(sum(i for i, _ in sample) / sum(n for _, n in sample))
    reps.sort()
    return [round(100*reps[i], 3) for i in (49, 1949)]


def summary(pairs):
    by = {"all": pairs, "not_pilot": [p for p in pairs if p[0]["group"] != "pilot"],
          "with_text": [p for p in pairs if p[0]["text"]],
          "only_table": [p for p in pairs if not p[0]["text"]]}
    by.update({g: [p for p in pairs if p[0]["group"] == g] for g in ("pilot", "late", "other")})
    comparisons = {name: compare(part) for name, part in by.items()}
    ci = {g: {k: interval(by[g], k) for k in ("exe", "joint")} for g in ("all", "not_pilot", "late")}
    timing = []
    for arm in (0, 1):
        ns = sorted(p[arm]["ns"] for p in pairs)
        timing.append([sum(ns)/1e6, statistics.median(ns)/1e6, ns[math.ceil(len(ns)*.95)-1]/1e6])
    return dict(groups=comparisons, ci_pp=ci, milliseconds=timing)


def independent_result(kind, amounts):
    if kind == "growth":
        a, b, c, d = amounts
        u, v = math.sqrt(b/a)-1, math.sqrt(d/c)-1
        return {"CRWD": u, "PANW": v, "higher": "CRWD" if u > v else "PANW", "bp": 10000*abs(u-v)}
    if kind == "turnover":
        w, a, b, x, z, c, d, y = amounts
        i, j = (a+b)/2, (c+d)/2
        h, l = w*7*i/x, z*7*j/y
        return dict(HD_days=w*7, LOW_days=z*7, HD_avg=i, LOW_avg=j, HD_dio=h, LOW_dio=l,
                    faster="HD" if h < l else "LOW", gap=abs(h-l))
    totals = [sum(amounts[i:i+5]) for i in range(0, 20, 5)]
    ans = {f"ebitdar_{2021+i}": v for i, v in enumerate(totals)}
    ans.update({f"yoy_{2022+i}": b/a-1 for i, (a, b) in enumerate(zip(totals, totals[1:]))})
    ans["cagr"] = (totals[-1]/totals[0])**(1/3)-1
    return ans


def rubric_checks(n, result, criteria):
    """只在封存预测后按公开标准的显示精度比对，主语和比较方向再单独检查。"""
    if n == 4:
        fields = ["CRWD", "PANW", "higher", "bp"]
    elif n == 5:
        fields = [f"ebitdar_{y}" for y in range(2021, 2025)]
        fields += ["yoy_2024", "yoy_2023", "yoy_2022", "cagr"]
    else:
        fields = ["HD_days", "LOW_days", "HD_avg", "HD_dio", "LOW_avg", "LOW_dio", "gap", "faster"]
    checks = []
    for k, r in zip(fields, criteria, strict=True):
        label = r["criteria"]
        if not result:
            checks.append(False)
            continue
        if k in ("higher", "faster"):
            checks.append(result[k] == re.search(r"\b[A-Z]{2,4}\b", label).group())
            continue
        numbers = re.findall(r"\d+(?:\.\d+)?(?=%)" if "%" in label else r"\d+(?:\.\d+)?",
                             label.replace(",", ""))
        last = numbers[-1]
        target = Decimal(last)
        if "(" + last + "%" in label:
            target = -target
        amount = Decimal(result[k])
        if "%" in label:
            amount *= 100
        if "billion" in label:
            amount /= 1000
        ok = amount.quantize(target, rounding=ROUND_HALF_UP) == target
        if k == "gap":
            ok &= label.startswith(result["faster"] + " ")
        checks.append(ok)
    return checks


def review_filings(root, out, ids):
    def read_rows(path):
        with path.open(encoding="utf-8-sig", newline="") as f:
            return list(csv.DictReader(f))
    corpus = read_rows(root / "filings/rows.csv")
    cases = read_rows(root / "raw/fab-public.csv")
    targets = {
        4: [f"{c}/revenue/{y}" for c in ("CRWD", "PANW") for y in (2023, 2025)],
        5: [f"CZR/{m}/{y}" for y in range(2021, 2025) for m in
            ("adjusted_ebitda", "glpi_principal", "glpi_interest", "vici_principal", "vici_interest")],
        6: [f"{c}/{suffix}" for c in ("HD", "LOW") for suffix in
            ("weeks/2024", "inventory/2023", "inventory/2024", "cost_of_sales/2024")]}
    order = [(n, b) for n in ids["vals"] for b in (False, True)]
    result = []
    for run, g, (n, backfill) in zip(read(out/"filings.json"), read(out/"filing-grades.json"),
                                      order, strict=True):
        assert (run["id"], run["backfill"]) == (g["id"], g["backfill"]) == (n, backfill)
        assert run["as_of"] == ("2025-09-30" if n == 4 else "2025-03-31")
        hits, visits, amounts = 0, 0, []
        for query, call in zip(targets[n], run["calls"], strict=True):
            c, m, y = query.split("/")
            visible = [r for r in corpus if r["ticker"] == c and r["filed"] <= run["as_of"]]
            order_docs = sorted({(r["filed"], r["doc"]) for r in visible}, reverse=True)
            docs = [d for _, d in order_docs]
            if not backfill:
                docs = docs[:1]
            found = sorted([r for r in visible if r["metric"] == m and r["fy"] == y
                            and r["doc"] in docs], key=lambda r: r["filed"])
            expected = found[-1] if found else None
            if expected:
                hits += 1
                assert expected["unit"] == ("week" if m == "weeks" else
                                           "USD_k" if c == "CRWD" else "USD_m")
                amounts.append(float(expected["value"]))
                docs = docs[:docs.index(expected["doc"])+1]
            assert call == {"query": query, "visited": docs, "source": expected}
            visits += len(docs)
        assert (hits, visits, len(targets[n])) == (g["hits"], g["visits"], g["needs"])
        complete = hits == len(targets[n])
        assert complete == g["executed"] == bool(run["result"])
        if complete:
            truth = independent_result(run["kind"], amounts)
            assert truth.keys() == run["result"].keys()
            for k, val in truth.items():
                got = run["result"][k]
                assert val == got if isinstance(val, str) else math.isclose(float(got), val, rel_tol=1e-10)
        criteria = json.loads(cases[n-1]["Rubric"])
        checks = rubric_checks(n, run["result"], criteria)
        assert g["faults"] == (flags(["original", "equal", "future", "unit", "issuer"],
                                     {"future", "unit", "issuer"}) if backfill else {})
        result.append(dict(id=n, backfill=backfill, observed=hits, visits=visits, n=len(targets[n]),
                           complete=complete, matched=sum(checks), criteria=len(checks),
                           joint=complete and all(checks), ns=run["ns"]))
    return result


def audit(root):
    if not __debug__:
        raise RuntimeError("复算须启用断言")
    out = root / "formal"
    for file, sha in read(out/"sealed.json").items():
        assert digest(out/file) == sha
    ids = read(root/"ids.json")
    with contextlib.redirect_stdout(None):
        pairs, faults, rejected = review_dev(root, out, ids)
    return dict(dev=summary(pairs), triggers=faults, failures=rejected,
                public=review_filings(root, out, ids))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    print(json.dumps(audit(parser.parse_args().root), ensure_ascii=False, indent=2))
