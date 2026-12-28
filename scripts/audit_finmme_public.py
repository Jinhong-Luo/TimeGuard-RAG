"""根据原题、原始作答和容差独立验收。只借用字节区间读取器，不调用官方或业务判分代码。"""
import argparse
from collections import Counter
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import re
from runpy import run_path


def parse(value, kind):
    if kind == "numerical":
        return Decimal(re.sub(r"[^0-9.\-]", "", str(value)))
    return frozenset(re.findall("[A-N]", str(value).upper()))


def audit(root, mode):
    shared = run_path(str(Path(__file__).with_name("finmme_public.py")))
    source = {r["id"]: r for g in shared["load"](root, with_labels=True).values() for r in g}
    folder = root / "finmme" / mode

    def read(s):
        return json.loads((folder / f"{s}.json").read_bytes())

    prompts = read("inputs/prompts")
    ids = read("manifest")["ids"]
    assert len(ids) == len(set(ids)) == (36 if mode == "full" else 3)
    assert len(set(x["raw"] for x in prompts)) == len(ids)
    if mode == "full":
        p = json.loads((root / "finmme/pilot/inputs/prompts.json").read_bytes())
        assert not {q["id"] for q in p} & set(ids)
        assert not {q["raw"] for q in p} & {q["raw"] for q in prompts}
    text, vision, records = read("text"), read("vision"), read("rows")
    for data in (text, vision, prompts, records):
        assert [q["id"] for q in data] == ids
    expected = read("summary")
    recalc = {k: Counter() for k in (*shared["TYPES"], "all")}
    errors = Counter()
    for i, qid in enumerate(ids):
        s, r, q = source[qid], records[i], prompts[i]
        assert sha256(s["image"]["bytes"]).hexdigest() == q["raw"]
        assert sha256((folder / f"inputs/{i:02}.jpg").read_bytes()).hexdigest() == q["jpeg"]
        kind = s["question_type"]
        assert s["question_text"] in q["prompt"] and kind == r["type"] == q["type"]
        gold = parse(s["answer"], kind)
        values, bits = [], []
        for arm, seq in (("text", text), ("vision", vision)):
            raw = seq[i]["response"]
            assert re.fullmatch(r"Answer: (-?\d+(\.\d+)?|[A-N](,[A-N])*)", raw)
            word = raw.split(" ", 1)[1]
            assert word == r[arm + "_answer"]
            val = parse(word, kind)
            ok = abs(val - gold) <= Decimal(str(s["tolerance"])) if kind == "numerical" else val == gold
            assert ok == r[arm], (i, arm, "独立判分冲突")
            values.append(val)
            bits.append(int(ok))
            if not ok:
                errors[arm] += 1
        review = values[0] != values[1]
        assert review == r["review"]
        decision = "review" if review else "auto"
        for k in ("all", kind):
            recalc[k].update(["n", "".join(map(str, bits)), decision,
                              decision + ("_right" if bits[1] else "_wrong")])
            recalc[k]["text"] += bits[0]
            recalc[k]["vision"] += bits[1]
    assert expected == recalc
    return dict(n=len(ids), scores=2*len(ids), missing=0, duplicates=0, conflicts=0, errors=errors, results=recalc)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, required=True)
    p.add_argument("--mode", choices=["pilot", "full"], required=True)
    print(json.dumps(audit(**vars(p.parse_args())), indent=2, sort_keys=True))
