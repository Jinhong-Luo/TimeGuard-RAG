"""按固定题单回放经验来源题和历史错题。请从含冻结记录的数据目录运行。"""
import argparse
import json
import os
from pathlib import Path

from replay_experience import caller
from replay_two_table_cases import RUN, api, judge, save
from timeguard.common import digest
from timeguard.evidence.citation_spans import visible_sections
from timeguard.research.experience import run, validate_library


GROUPS = {"source": ("02024", "00394", "00476"), "transfer": ("00517", "01902", "00521")}
LIBRARY = Path(__file__).resolve().parents[1] / "configs/research-experience-zh.json"


def sources_from(row):
    layer, = row["native_trace"]["evidence_layers"]["answers"]
    request, = layer["requests"]
    if request["status"] != 200:
        raise ValueError("冻结证据没有成功送达")
    sections = visible_sections(request["body"]["messages"])
    sources = {}
    for n, (title, content) in sections.items():
        anchor = layer["packet"][n - 1]
        if title != anchor["document_name"] or not content.strip():
            raise ValueError("冻结片段没有正文或文件名不符")
        pages = sorted({p[0] for p in anchor["positions"]})
        preview = " ".join(content.split())[:120]
        sources[f"S{n}"] = {"标题": f"{title} {pages} {preview}", "文件": title,
                             "物理页": pages, "正文": content}
    if not sources:
        raise ValueError("找不到当时终答可见的财报")
    return sources


def score(folder, gold, sources, result, key):
    answer = result["结果"]
    refs = list(dict.fromkeys(answer["引文"]))
    chunks = [{"id": k, "content": sources[k]["正文"], "document_name": sources[k]["文件"],
               "positions": [[p] for p in sources[k]["物理页"]]} for k in refs]
    for k in refs:
        if result["实收指纹"].get(k) != digest(sources[k]):
            raise ValueError("引用与本组实际送达内容不符")
    markers = " ".join(f"[ID:{i}]" for i in range(len(refs)))
    generated = {"status": "ok", "answer": answer["回答"] + "\n" + markers, "reference": {"chunks": chunks}}
    signature = digest(judge.build_request(gold, generated))
    path = folder / "judge.json"
    if not path.exists():
        save(folder / "judge-started.json", signature)
        record = judge.judge_one(gold, generated, signature, None, key, 180, api.post_completion, api.TRANSPORT)
        save(path, record)
    record = json.loads(path.read_text())
    if record["judge_status"] != "ok" or record["judge_run_signature"] != signature:
        raise ValueError(record.get("error") or "裁判结果与请求不符")
    return record


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("group", choices=GROUPS)
    parser.add_argument("output", type=Path)
    parser.add_argument("--live", action="store_true", help="调用官方接口，每道题最多六次")
    args = parser.parse_args()
    os.umask(0o077)
    cards = validate_library(json.loads(LIBRARY.read_text()))
    cases = GROUPS[args.group]
    positions = {f"FB-{c}-A1" for c in cases}
    rows = {}
    for path in sorted(RUN.glob("generation/*/results.jsonl")):
        with path.open() as stream:
            for line in stream:
                row = json.loads(line)
                if row["position"] in positions:
                    if row["position"] in rows:
                        raise ValueError("冻结位置重复")
                    rows[row["position"]] = row
    if rows.keys() != positions:
        raise ValueError("未找到全部冻结位置")
    gold = {r["id"]: r for r in map(json.loads, Path("data/financebench/gold.jsonl").read_text().splitlines())}
    for i, code in enumerate(cases):
        row = rows[f"FB-{code}-A1"]
        old = json.loads((RUN / "judgements" / (row["position"] + ".json")).read_text())
        if old["judge_status"] != "ok" or (args.group == "transfer" and old["answer_correct"] is not False):
            raise ValueError("原评分不符合预定选题条件")
        sources = sources_from(row)
        question = row["question"]
        if question != gold[row["id"]]["question"]:
            raise ValueError("用户原题不一致")
        print(code, len(sources), digest(sources), flush=True)
        if not args.live:
            continue
        key = api.api_key()
        for mode in (("off", "on") if i % 2 == 0 else ("on", "off")):
            folder = args.output / code / mode
            result = run(question, sources, cards if mode == "on" else [], caller(folder, key))
            target = folder / "result.json"
            if not target.exists():
                save(target, result)
            elif result != json.loads(target.read_text()):
                raise ValueError("续跑结果不一致")
            j = score(folder, gold[row["id"]], sources, result, key)
            print(code, mode, result["计划"], j["answer_correct"], j["citation_support"], flush=True)


if __name__ == "__main__":
    main()
