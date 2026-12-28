"""小试、预测和评分分开运行。只允许执行固定版本的 FinQA 官方评分器。"""
import argparse
import contextlib
import csv
import hashlib
import importlib.util
import json
from pathlib import Path
import time

from timeguard.research import filing_program as fab
from timeguard.research import table_program as fin


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    with path.open("x", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, allow_nan=False, indent=2)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def official(path):
    if sha(path) != "845cd131cab843eceff256cf6d392978cc470a7da4a80107beb56027fdca5c13":
        raise ValueError("官方入口哈希不符")
    spec = importlib.util.spec_from_file_location("finqa_official", path)
    scorer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(scorer)
    return scorer


def load_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def prepare(root):
    ids = read(root / "ids.json")
    dev = read(root / "raw/finqa-dev.json")
    if [r["id"] for r in dev] != list(ids["dev"]) or len(dev) != 883:
        raise ValueError("输入题号、顺序或数量不符")
    public = load_csv(root / "raw/fab-public.csv")
    hf = load_csv(root / "raw/vals-questions.csv")
    if len(public) != 27 or len(hf) != 27 or any(
            a[k] != b[k] for a, b in zip(public, hf) for k in ("Question", "Rubric")):
        raise ValueError("公开版变动，请重新分批")
    if [i for i, r in enumerate(public, 1)
            if r["Question Type"] == "General Quantitative Analysis"] != ids["vals"]:
        raise ValueError("分组有误")
    write(root / "questions.json", [{"id": r["id"], "q": r["qa"]["question"],
                                     "table": r["table"]} for r in dev])
    write(root / "public.json", [{"id": i, "q": public[i-1]["Question"],
                                  "as_of": "2025-09-30" if i == 4 else "2025-03-31"}
                                 for i in ids["vals"]])


def predict(root, trial):
    ids = read(root / "ids.json")
    out = root / ("pilot" if trial else "formal")
    out.mkdir()
    records = read(root / "questions.json")
    paths = []
    for mode in ("order", "header"):
        results, submissions = [], []
        for r in records:
            if trial and ids["dev"][r["id"]] != "pilot":
                continue
            start = time.perf_counter_ns()
            plan = fin.propose(r["q"], r["table"], mode)
            elapsed = time.perf_counter_ns() - start
            results.append(dict(plan, id=r["id"], ns=elapsed))
            submissions.append({"id": r["id"], "predicted": plan["predicted"]})
        for name, obj in ((mode, results), (mode+"-submission", submissions)):
            paths.append(out / (name+".json"))
            write(paths[-1], obj)
    if not trial:
        rows = load_csv(root / "filings/rows.csv")
        solutions = []
        for q in read(root / "public.json"):
            for more in (False, True):
                start = time.perf_counter_ns()
                result = fab.research(q["q"], rows, q["as_of"], more)
                elapsed = time.perf_counter_ns()-start
                solutions.append(dict(result, id=q["id"], backfill=more, ns=elapsed))
        paths.append(out / "filings.json")
        write(paths[-1], solutions)
    write(out / "sealed.json", {p.name: sha(p) for p in paths})


def score(root, trial):
    out = root / ("pilot" if trial else "formal")
    for name, digest in read(out / "sealed.json").items():
        if sha(out / name) != digest:
            raise ValueError("答卷有变")
    evaluator = official(root / "raw/finqa-evaluate.py")
    gold = root / "raw/finqa-dev.json"
    dataset = {r["id"]: r for r in read(gold)}
    summary = {}
    for mode in ("order", "header"):
        plans = read(out / (mode+".json"))
        path = out / (mode+"-submission.json")
        graded = []
        with (out / (mode+".log")).open("x") as log, contextlib.redirect_stdout(log):
            exe, prog = evaluator.evaluate_result(str(path), str(gold))
            for p in plans:
                item = dataset[p["id"]]
                qa, table = item["qa"], item["table"]
                pred = p["predicted"]
                invalid, ans = evaluator.eval_program(pred, table)
                same = evaluator.equal_program(evaluator.program_tokenization(qa["program"]), pred)
                valid = not invalid and ans != "n/a"
                source = fin.check(table, p, True) and (
                    {"table_"+str(cell[0]) for cell in p["refs"]} == set(qa["gold_inds"]))
                exact = valid and ans == qa["exe_ans"]
                grade = dict(id=p["id"], exe=exact, prog=bool(same), valid=valid, source=source,
                             joint=exact and source, answer=ans,
                             text=any(k.startswith("text_") for k in qa["gold_inds"]))
                if mode == "header" and valid:
                    grade["faults"] = {name: [fin.check(table, v, s) for s in (False, True)]
                                       for name, v in fin.variants(table, p).items()}
                graded.append(grade)
        write(out / (mode+"-grades.json"), graded)
        count = {k: sum(int(g[k]) for g in graded)
                 for k in ("valid", "exe", "prog", "source", "joint", "text")}
        n = len(plans)
        if (exe, prog) != (count["exe"]/n, count["prog"]/n):
            raise ValueError("逐题与官方汇总不一致")
        summary[mode] = dict(count, n=n, exe_acc=exe, prog_acc=prog, ns=sum(p["ns"] for p in plans))
    if not trial:
        rows = load_csv(root / "filings/rows.csv")
        business = []
        for run in read(out / "filings.json"):
            calls = run["calls"]
            hits = sum(fab.verifies(rows, c["query"], run["as_of"], c["source"]) for c in calls)
            faults = {}
            if run["backfill"] and calls[0]["source"]:
                for name, v in fab.distortions(run, rows).items():
                    faults[name] = [fab.verifies(rows, calls[0]["query"], run["as_of"], v, strict)
                                    for strict in (False, True)]
            business.append(dict(id=run["id"], backfill=run["backfill"], hits=hits, needs=len(calls),
                                 executed=run["status"] == "ok", faults=faults,
                                 visits=sum(len(c["visited"]) for c in calls)))
        write(out / "filing-grades.json", business)
    write(out / "scores.json", summary)
    print(json.dumps(summary))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("step", choices=["prepare", "predict", "score"])
    parser.add_argument("--pilot", action="store_true")
    args = parser.parse_args()
    if args.step == "prepare":
        prepare(args.root)
    elif args.step == "predict":
        predict(args.root, args.pilot)
    else:
        score(args.root, args.pilot)


if __name__ == "__main__":
    main()
