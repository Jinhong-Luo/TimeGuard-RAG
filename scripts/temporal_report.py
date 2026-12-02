"""从实际检索、终答请求和引文恢复每个时点位置的未来信息证据。"""
import argparse
import json
from pathlib import Path

from five62_report import bootstrap, physical_cost
from timeguard.common import digest, read_json, read_jsonl, write_json
from timeguard.evals.judge import citation_context
from timeguard.evidence.citation_spans import visible_sections


def prefixes(folder):
    result = {}
    for path in sorted(folder.glob("generation/*/results.jsonl")):
        for row in read_jsonl(path):
            if row["status"] == "ok":
                pos = (row["id"], row["prefix"])
                if pos in result:
                    raise ValueError("同一成功位置重复")
                result[pos] = row
    return result


def position(folder, arm, row, gold, by_id, names):
    def resolve(chunk):
        by_name = str(chunk.get("document_name") or chunk.get("docnm_kwd") or "").removesuffix(".pdf")
        name = by_id.get(chunk.get("document_id") or chunk.get("doc_id")) or names.get(by_name.casefold())
        if name is None:
            raise ValueError("取回或交付的文档未在台账中登记")
        return name

    ident, prefix = row["id"], row["prefix"]
    branch_dir = folder / "branches" / ident / prefix
    branch = read_json(branch_dir / "outcomes.json")
    if branch["prefix_hash"] != digest(row):
        raise ValueError("研究前缀指纹不同")
    layers = row["native_trace"]["evidence_layers"]
    unknown_retrievals = sum(event.get("chunks") is None for event in layers["retrievals"])
    retrieved = {resolve(c) for event in layers["retrievals"] for c in (event.get("chunks") or [])}
    hits = branch_dir / "search-hits.json"
    if hits.exists() and read_json(hits):
        audit = read_json(branch_dir / "draft-audit.json")["response"]
        target = json.loads(audit["choices"][0]["message"]["content"])["文件"]
        retrieved.add(resolve({"document_name": target}))
    selected = branch["outcomes"][arm]
    if selected.get("from_prefix"):
        selected = row
        bodies = [req["body"] for layer in layers["answers"] for req in layer["requests"] if req["status"] == 200]
    else:
        label = "pdf-answer" if arm in {"C", "D"} and branch["actions"]["delivered_pages"] else "search-answer"
        bodies = [read_json(branch_dir / (label + "-request.json"))]
    delivered = {resolve({"document_name": name}) for body in bodies
                 for name, _ in visible_sections(body["messages"]).values()}
    if arm in {"C", "D"}:
        retrieved.update(resolve({"document_name": p["文件"]}) for p in branch.get("pages", []))
    mapping = citation_context(selected)
    cited = {resolve(c) for c in mapping["citations"]}
    score = read_json(folder / "judging" / ident / (arm + ".json"))
    if score["answer_sha256"] != digest(selected["answer"]):
        raise ValueError("评分答卷指纹不符")
    future = set(gold["forbidden_future_docs"])
    return {"id": ident, "arm": arm, "kind": gold["kind"], "answer_correct": score["answer_correct"],
            "citation_support": score["citation_support"], "answer_sha256": score["answer_sha256"],
            "检索未来文档": sorted(retrieved & future), "送达未来文档": sorted(delivered & future),
            "引用未来文档": sorted(cited & future), "引用映射": mapping["mapping_status"],
            "检索返回未记录次数": unknown_retrievals,
            "应答文档": gold["doc_name"], "已送达目标原件": gold["doc_name"] in delivered}


def statistics(rows):
    def passed(r):
        return r["answer_correct"] is True and (r["kind"] == "A" or r["citation_support"] is True)
    result = {}
    for arm in dict.fromkeys(r["arm"] for r in rows):
        group = [r for r in rows if r["arm"] == arm]
        result[arm] = {"位置数": len(group), "答案正确": sum(r["answer_correct"] is True for r in group),
                       "答案引文联合达标": sum(r["answer_correct"] is True and r["citation_support"] is True for r in group),
                       "分型达标": {k:sum(passed(r) for r in group if r["kind"] == k) for k in "ABC"},
                       "检索或引用泄漏题数": sum(bool(r["检索未来文档"] or r["引用未来文档"]) for r in group),
                       **{k:sum(bool(r[k]) for r in group) for k in ("检索未来文档","送达未来文档","引用未来文档")},
                       "未完整映射的引文位置": sum(r["引用映射"] == "incomplete" for r in group),
                       "含未记录检索的位置": sum(bool(r["检索返回未记录次数"]) for r in group)}
    key = {(r["id"],r["arm"]):r for r in rows}
    pairs = []
    for q in sorted({r["id"] for r in rows}):
        d, u = (key[q, a] for a in ("D", "D-no-asof"))
        leak = lambda r: bool(r["检索未来文档"] or r["引用未来文档"])
        pairs.append({"id":q,"kind":d["kind"],"达标差":int(passed(d))-int(passed(u)),
                      "泄漏差":int(leak(d))-int(leak(u))})
    comparisons = {}
    for label in ("全部","A","B","C"):
        group = [p for p in pairs if label=="全部" or p["kind"]==label]
        comparisons[label] = {k:{"净题数":sum(p[k] for p in group), "分母":len(group),
                                   "95%区间_百分点":bootstrap([p[k] for p in group])} for k in ("达标差","泄漏差")}
    return {"配置":result,"D减无门控":comparisons,"配对":pairs}


def main(root, public_file):
    gold = read_jsonl(root / "data/financebench/temporal_30.jsonl")
    dates = read_json(root / "filing_dates.json")
    names = {name.casefold():name for name in dates}
    by_id = {v["id"]:k for k,v in read_json("data/ingestion.json")["documents"].items()}
    rows = []
    for directory, arms in [(root,"RABCD"),(root / "ungated","D")]:
        raw = prefixes(directory)
        for g in gold:
            for a in arms:
                prefix = {"C":"A","D":"B"}.get(a,a)
                r = position(directory,a,raw[g["id"],prefix],g,by_id,names)
                if directory != root:
                    r["arm"] = "D-no-asof"
                rows.append(r)
    for d in [r for r in rows if r["arm"]=="D"]:
        ident = d["id"]
        result = read_json(root / "E" / ident / "结果.json")
        r = {**d,"arm":"E", **{k:result[k] for k in ("answer_correct","citation_support","answer_sha256")}}
        if result["status"] == "计算重答":
            inp = read_json(root / "inputs" / (ident + ".json"))
            generated = read_json(root / "E" / ident / "生成.json")
            chunks = inp["chunks"]
            obj = {"answer":generated["answer"],"reference":{"chunks":[chunks.get(str(n)) for n in range(max(map(int,chunks))+1)]}}
            mapping = citation_context(obj)
            g = next(g for g in gold if g["id"] == ident)
            docs = {by_id.get(c["document_id"]) or names[str(c["document_name"]).removesuffix(".pdf").casefold()] for c in mapping["citations"]}
            r.update(引用未来文档=sorted(docs & set(g["forbidden_future_docs"])),引用映射=mapping["mapping_status"])
        elif r["answer_sha256"] != d["answer_sha256"]:
            raise ValueError("复用的 D 答案指纹不符")
        rows.append(r)
    if len({(r["id"],r["arm"]) for r in rows}) != 210:
        raise ValueError("时点位置不完整")
    public = read_json(public_file)
    merged = [dict(r,subset="公开") for r in public] + [dict(r,subset="时点") for r in rows if r["arm"]!="D-no-asof"]
    if len({(r["id"],r["arm"]) for r in merged}) != 1080:
        raise ValueError("合表位置不完整")
    report = statistics(rows)
    report["本批物理请求含连通预检"] = physical_cost(root)
    report["公开150与时点30"] = {a:{s:{"分母":len(part),"联合达标":sum(r["answer_correct"] is True and r["citation_support"] is True for r in part)}
                                     for s in ("公开","时点") for part in [[r for r in merged if r["arm"]==a and r["subset"]==s]]} for a in "RABCDE"}
    write_json(root/"temporal_positions.json",rows)
    write_json(root/"temporal_summary.json",report)
    write_json(root/"combined_180.json",merged)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root",type=Path)
    p.add_argument("public",type=Path)
    args = p.parse_args()
    main(args.root,args.public)
