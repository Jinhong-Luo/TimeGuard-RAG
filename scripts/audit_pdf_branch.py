"""从原生研究实收材料核对缺项，保存分支决策与原文回读作答。"""
import argparse
import copy
import json
import os
from pathlib import Path
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

from replay_two_table_cases import api, judge, save, evidence_tokens
from timeguard.common import digest
from timeguard.evidence.citation_spans import visible_sections
from timeguard.research.pdf_excerpt import read_pages
from timeguard.llm import bridge


def request(folder, label, payload, key):
    path = folder / (label + ".json")
    signature = digest(payload)
    if not path.exists():
        save(folder / (label + "-started.json"), signature)
        started = time.monotonic()
        if isinstance(key, dict):
            # 桥会按 stream 返回事件流；离线请求需要完整 JSON 和用量。
            response = bridge.post_completion(key["base_url"], {**payload, "stream": False}, key["token"], 360)
            meta = response.get("bridge_metadata", {})
            if meta.get("transport") != judge.TRANSPORT or meta.get("reasoning_effort") != "low":
                raise ValueError("模型桥回包与预期传输或作答强度不符")
        else:
            response = api.post_completion(None, payload, key, 240)
        save(path, {"signature": signature, "seconds": time.monotonic() - started, "response": response})
    record = json.loads(path.read_text())
    if record["signature"] != signature:
        raise ValueError("已有响应与本次输入不符")
    return record["response"]["choices"][0]["message"]["content"]


def supplement(doc_id, phrases):
    """在同一知识库的目标文档中执行一次文本检索，返回可定位索引原文。"""
    worker = """
import json, sys
from api.apps import app
from common import settings
from api.db.services.document_service import DocumentService
from api.db.services.knowledgebase_service import KnowledgebaseService
from rag.nlp.search import index_name
settings.init_settings()
ident, terms = json.load(sys.stdin)
_, document = DocumentService.get_by_id(ident)
_, kb = KnowledgebaseService.get_by_id(document.kb_id)
query = {'bool': {'filter': [{'term': {'doc_id': ident}}],
                  'must': [{'match': {'content_ltks': ' '.join(terms).lower()}}]}}
hits = settings.docStoreConn.es.search(index=index_name(kb.tenant_id),query=query,size=4,
    source=['content_with_weight','position_int'])['hits']['hits']
print('RESULT '+json.dumps([{'id': h['_id'], **h['_source']} for h in hits]))
"""
    result = subprocess.run(["docker", "exec", "-i", "-w", "/ragflow", "timeguard_ljh-ragflow-cpu-1",
                             "python", "-c", worker], input=json.dumps([doc_id, phrases]), text=True,
                            capture_output=True, timeout=90, check=True)
    line, = [s[7:] for s in result.stdout.splitlines() if s.startswith("RESULT ")]
    return json.loads(line)


def generated(row, visible, first, added, answer):
    chunks = [None] * (first + len(added))
    probe = {**row, "answer": " ".join(f"[ID:{i}]" for i in visible)}
    for c in judge.citation_context(probe)["citations"]:
        chunks[c["marker_index"]] = c
    chunks[first:] = added
    return {"answer": answer, "status": "ok", "reference": {"chunks": chunks}}


def check(row, folder, ledger, key):
    a, = row["native_trace"]["evidence_layers"]["answers"]
    req, = a["requests"]
    body = req["body"]
    visible = visible_sections(body["messages"])
    allowed = {name + ".pdf" for name, doc in ledger.items()
               if doc["id"] in (row["native_trace"]["plan"]["document_ids"] or [])}
    material = {"问题": row["question"], "草稿": row["answer"], "实收证据": visible,
                "允许报告": sorted(allowed)}
    prompt = ("检查草稿关键结论能否用实收证据完整回答问题。否定或列举全部时要有清单表尾或明确披露；"
              "需比较所有候选时检查是否完整。只在关键证据缺失时填缺口。按所问期间从允许报告中选唯一目标，"
              "若财年命名有歧义但可唯一核实草稿已明确限定的报告，选该报告并在缺口中保留期间限制；"
              "无法唯一确定才填空串。定位词写原报告语言中的短语。证据充分时缺口填空串。"
              "返回JSON：缺口、文件两个字符串，定位词为字符串列表。")
    payload = {"model": "gpt-6.1-sol@low", "messages": [{"role": "system", "content": prompt},
               {"role": "user", "content": json.dumps(material, ensure_ascii=False)}],
               "response_format": {"type": "json_object"}}
    decision = json.loads(request(folder, "audit", payload, key))
    gap = decision["缺口"].strip()
    if not gap:
        return {"路径": "停止"}
    candidate = copy.deepcopy(body)
    message = candidate["messages"][-1]
    head, evidence = message["content"].split("\nEvidence:\n", 1)
    first = max(visible) + 1
    extra_chunks = []
    shared = {}
    if not a["enhancement"].get("supplement_calls"):
        name = decision["文件"]
        if name not in allowed:
            return {"路径": "无法确定目标报告", "决策": decision}
        hits = supplement(ledger[name[:-4]]["id"], decision["定位词"])
        for hit in hits:
            text = hit["content_with_weight"]
            part = f"\n\nID: {first+len(extra_chunks)}\n├── Title: {name}\n└── Content:\n{text}"
            try:
                evidence_tokens(evidence + part)
            except ValueError:
                continue
            evidence += part
            extra_chunks.append({"content": text, "document_name": name, "positions": hit.get("position_int"),
                                 "id": hit["id"]})
        message["content"] = head + "\nEvidence:\n" + evidence
        shared["补搜块"] = extra_chunks
        if extra_chunks:
            baseline = request(folder, "after-search", candidate, key)
            shared["对照生成"] = generated(row, visible, first, extra_chunks, baseline)
            material.update(草稿=baseline, 实收证据=visible_sections(candidate["messages"]), 原缺口=gap)
            payload["messages"][-1]["content"] = json.dumps(material, ensure_ascii=False)
            decision = json.loads(request(folder, "recheck", payload, key))
            if not decision["缺口"].strip():
                return {**shared, "路径": "补搜后停止"}
    started = time.monotonic()
    pages = read_pages("data/financebench/pdfs", decision["文件"], allowed, decision["定位词"])
    if not pages:
        return {**shared, "路径": "未定位", "决策": decision, "耗时秒": time.monotonic() - started}
    additions = []
    for i, page in enumerate(pages, first + len(extra_chunks)):
        part = f"\n\nID: {i}\n├── Title: {page['文件']} (p.{page['物理页']})\n└── Content:\n{page['正文']}"
        try:
            evidence_tokens(evidence + "".join(additions) + part)
        except ValueError:
            if additions:
                break
            # 总预算已满时，优先放入针对缺项定位的整页，不给已移除的块分配可核验引用。
            try:
                evidence_tokens(part)
            except ValueError:
                break
            evidence = ""
            visible = {}
            extra_chunks = [None] * len(extra_chunks)
        additions.append(part)
    if not additions:
        return {**shared, "路径": "超出预算", "决策": decision, "耗时秒": time.monotonic() - started}
    message["content"] = head + "\nEvidence:\n" + evidence + "".join(additions)
    answer = request(folder, "answer", candidate, key)
    pdf_chunks = [{"content": p["正文"], "document_name": p["文件"], "positions": [[p["物理页"]]]}
                  for p in pages[:len(additions)]]
    return {**shared, "路径": "回读", "决策": decision, "耗时秒": time.monotonic() - started,
            "送达页": pages[:len(additions)], "生成": generated(row, visible, first, extra_chunks + pdf_chunks, answer)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--grade", action="store_true", help="使用相同的证据完整性规则盲评两组")
    parser.add_argument("--bridge-runtime", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    os.umask(0o077)
    runtime = json.loads(args.bridge_runtime.read_text()) if args.bridge_runtime else None
    ledger = json.loads(Path("data/ingestion.json").read_text())["documents"]
    if args.grade:
        gold = {r["id"]: r for r in map(json.loads, Path("data/financebench/gold.jsonl").read_text().splitlines())}
        judge.INSTRUCTIONS += (" 对不存在、仅有、完整枚举等结论，引用需要有明确的穷尽性披露，或能看到完整清单的"
                               "起止边界（含明确表尾、附注或下一节）。只有最后一个可见项目不能单独证明没有后续行。")
    def process(row):
        if row.get("answer_status") != "completed":
            return
        folder = args.run / "branches" / row["position"]
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / "result.json"
        if not target.exists():
            save(target, check(row, folder, ledger, runtime or api.api_key()))
        result = json.loads(target.read_text())
        if args.grade:
            arms = {"control": result.get("对照生成", row)}
            if "生成" in result:
                arms["pdf"] = result["生成"]
            for label, candidate in arms.items():
                path = folder / (label + "-judge.json")
                if not path.exists():
                    signature = digest(judge.build_request(gold[row["id"]], candidate))
                    save(folder / (label + "-judge-started.json"), signature)
                    if runtime:
                        result_j = judge.judge_one(gold[row["id"]], candidate, signature, runtime["base_url"],
                                                   runtime["token"], 360, bridge.post_completion, judge.TRANSPORT)
                    else:
                        result_j = judge.judge_one(gold[row["id"]], candidate, signature, None, api.api_key(),
                                                   240, api.post_completion, api.TRANSPORT)
                    save(path, result_j)
                if json.loads(path.read_text())["judge_status"] != "ok":
                    raise RuntimeError("评分未通过，请检查私有记录")
        print(row["position"], result["路径"], flush=True)

    with (args.run / "results.jsonl").open() as stream:
        rows = list(map(json.loads, stream))
    if len({r["position"] for r in rows}) != len(rows):
        raise ValueError("批内位置重复")
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(process, rows))


if __name__ == "__main__":
    main()
