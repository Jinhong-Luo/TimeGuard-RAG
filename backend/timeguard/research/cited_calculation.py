"""离线工具入口。把调用方的结构化选数与终答实收材料绑定，不发起检索或生成。"""
import argparse
from dataclasses import asdict
import json
from pathlib import Path

from timeguard.common import digest, read_json, read_jsonl
from timeguard.evidence.arm_e_calculation import calculate
from timeguard.evidence.citation_spans import visible_sections
from timeguard.evidence.filing_cell import locate_cell
from timeguard.evidence.operands import Operand
from timeguard.retrieval.catalog import catalog, doc_name
from timeguard.retrieval.scope import scope


def filing_catalog(data):
    """按台账核对原件和项目披露日。原件名限于当前目录。"""
    ledger = read_jsonl(data / "documents.jsonl")
    documents = {}
    for item in ledger:
        name = item["doc_name"]
        if not name or Path(name).name != name or name in documents:
            raise ValueError("财报名称无效或重复")
        sha = digest((data / "pdfs" / (name + ".pdf")).read_bytes())
        if sha != item["pdf_sha256"]:
            raise ValueError("原件与台账不一致")
        documents[name] = {"id": name, "sha256": sha}
    return catalog(ledger, {"documents": documents})


class FilingWindow:
    """共用检索的公司和日期判定，在取数与引用出站时分别核对。"""

    def __init__(self, question, documents, as_of=None):
        self.plan = scope(question, documents, as_of)
        self.lookup = {d["doc_name"].casefold(): d for d in documents}
        if len(self.lookup) != len(documents):
            raise ValueError("财报名称不唯一")

    def check(self, title):
        doc = self.lookup.get(doc_name({"document_name": title}))
        if not doc:
            return "unknown_filing"
        if len(self.plan["companies"]) != 1 or doc["company"] not in self.plan["companies"]:
            return "company_mismatch"
        if not doc.get("published_at"):
            return "unknown_date"
        if doc["id"] not in (self.plan["document_ids"] or []):
            return "future_filing"
        return "ok"


def trace_calculation(question, messages, choice, documents, *, as_of=None, equivalent=True):
    """输出数值和定位轨迹。通过仅表示选定单元格及算式可复算，公式语义仍需上层审核。"""
    result = {"status": "rejected", "reason": "", "cells": []}

    def reject(reason):
        return {**result, "reason": reason}

    if not isinstance(choice, dict) or choice.get("action") != "calculate":
        return reject("no_plan")
    raw = choice.get("operands")
    if not isinstance(raw, list) or not 2 <= len(raw) <= 12 or not isinstance(choice.get("metric"), str):
        return reject("invalid_plan")
    try:
        window = FilingWindow(question, documents, as_of)
    except ValueError:
        return reject("invalid_scope")
    result["as_of"] = window.plan["as_of"]
    result["metric"] = choice["metric"]
    sections = {str(k): v for k, v in visible_sections(messages).items()}
    ops, tables = [], set()
    for index, request in enumerate(raw):
        trace = {"index": index}
        result["cells"].append(trace)
        try:
            op = Operand.model_validate(request)
        except ValueError:
            return reject("invalid_operand")
        trace["id"] = op.chunk_id
        if op.chunk_id not in sections:
            return reject("missing_section")
        title, text = sections[op.chunk_id]
        status = window.check(title)
        if status != "ok":
            return reject(status)
        doc = window.lookup[doc_name({"document_name": title})]
        trace.update(filing=doc["doc_name"], published_at=doc["published_at"], text_sha256=digest(text),
                     pdf_sha256=doc["pdf_sha256"], year=op.year, unit=op.scale, currency=op.currency)
        if doc["doc_type"].casefold() != "10k":
            return reject("unsupported_period")
        try:
            cell = locate_cell(op, text, equivalent=equivalent)
        except ValueError as error:
            return reject(str(error))
        trace.update(asdict(cell))
        tables.add((op.chunk_id, cell.header))
        ops.append(op)
    if len({(c["id"], c["row"], c["column"]) for c in result["cells"]}) != len(ops):
        return reject("duplicate_cell")
    if any(o.kind == "money" and o.currency == "XXX" for o in ops) and len(tables) != 1:
        return reject("mixed_tables")
    try:
        value = calculate(choice["metric"], ops)
    except (ValueError, ArithmeticError) as error:
        return reject("formula:" + str(error))
    return {**result, "status": "computed", "value": value}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("request", type=Path, help="含 question、messages、choice 和可选 as_of 的本地 JSON")
    parser.add_argument("--data", type=Path, default=Path("data/financebench"))
    args = parser.parse_args()
    packet = read_json(args.request)
    output = trace_calculation(packet["question"], packet["messages"], packet["choice"],
                               filing_catalog(args.data), as_of=packet.get("as_of"))
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
