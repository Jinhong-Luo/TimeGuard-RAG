"""按实际完成的配对位置汇总；失败、澄清和缺失均保留。"""
import argparse
from collections import Counter
import json
from pathlib import Path
from statistics import median


def summarize(root):
    rows = []
    tokens = Counter()
    for path in sorted(root.glob("*/results.jsonl")):
        for raw in path.read_text().splitlines():
            r = json.loads(raw)
            folder = path.parent / "branches" / r["position"]
            branch = folder / "result.json"
            v = json.loads(branch.read_text()) if branch.exists() else {}
            marks = []
            for label in ("control", "pdf" if "生成" in v else "control"):
                p = folder / (label + "-judge.json")
                j = json.loads(p.read_text()) if p.exists() else {}
                marks.append(j.get("answer_correct") is True and j.get("citation_support") is True)
            added = folder / "answer.json"
            if added.exists():
                usage = json.loads(added.read_text())["response"]["usage"]
                tokens.update(输入=usage["prompt_tokens"], 输出=usage["completion_tokens"],
                              输入中缓存=(usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0))
            rows.append({"题号": r["position"], "路径": v.get("路径", r.get("answer_status", r["status"])),
                         "对照": marks[0], "回读组": marks[1], "回读作答秒": v.get("耗时秒", 0)})
    times = [r["回读作答秒"] for r in rows if r["回读作答秒"]]
    return {"已生成": len(rows), "路径计数": dict(Counter(r["路径"] for r in rows)),
            "救回": [r["题号"] for r in rows if r["回读组"] and not r["对照"]],
            "退步": [r["题号"] for r in rows if r["对照"] and not r["回读组"]],
            "对照联合达标": sum(r["对照"] for r in rows), "回读联合达标": sum(r["回读组"] for r in rows),
            "已送达回读的累计秒": sum(times), "已送达回读的中位秒": median(times) if times else None,
            "额外作答token": dict(tokens), "逐题": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    print(json.dumps(summarize(args.root), ensure_ascii=False, indent=2))
