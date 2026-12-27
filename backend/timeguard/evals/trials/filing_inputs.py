"""从冻结材料投影出待核验请求。仅基准适配器读取历史判定，计算工具没有答案接口。"""
from collections import Counter
from datetime import date, timedelta
import json
import re

from timeguard.common import digest, read_json, read_jsonl
from timeguard.evidence.citations import CITATION_MARKER, visible_answer
from timeguard.evidence.citation_spans import visible_sections


def require(ok, message):
    if not ok:
        raise ValueError(message)


def index_by(rows, key):
    index = {key(row): row for row in rows}
    require(len(index) == len(rows), "键重复")
    return index


def load_questions(data, five):
    manifest = read_json(data / "manifest.json")
    path = data / "queries.jsonl"
    require(manifest["source_commit"] == "cc39aeb4afdf33909ee1412188bf89035950c2eb"
            and manifest["queries_sha256"] == digest(path.read_bytes()), "题单指纹不符")
    q = index_by(read_jsonl(path), lambda r: r["id"])
    positions = index_by(read_json(five / "positions.json"), lambda r: (r["id"], r["arm"]))
    require(len(q) == 150 and set(positions) == {(i, a) for i in q for a in "RABCD"}, "冻结位置不齐")
    return q, positions


def frozen_plans(root, questions):
    """只用最后一次选数，不能从两次尝试中择优拼装操作数。"""
    index = read_json(root / "inputs.json")
    require(set(index) == set(questions), "选数清单不齐")
    counts = Counter()
    for q, sha in sorted(index.items()):
        item = read_json(root / "inputs" / (q + ".json"))
        require(digest(item) == sha and item["id"] == q and item["question"] == questions[q]["question"],
                "实收证据指纹不符 " + q)
        folder = root / "E" / q
        record = read_json(folder / "生成.json")
        choice = record["choice"]
        last = "选择" + str(record["attempt"])
        request = read_json(folder / (last + "-request.json"))
        response = read_json(folder / (last + ".json"))
        require(digest(request) == response["signature"], "选数请求签名不同")
        require(choice == json.loads(response["response"]["choices"][0]["message"]["content"]), "选数内容不同")
        body = item["body"] or {}
        messages = body.get("messages", [])
        require(request["messages"][-1]["content"] == (messages[-1]["content"] if messages else item["question"]),
                "选数材料不同")
        sections = visible_sections(messages)
        require({str(n): pair for n, pair in sections.items()} ==
                {k: (c["document_name"], c["content"]) for k, c in item["chunks"].items()}, "证据不一致")
        counts[record["status"]] += 1
        if choice["action"] == "skip":
            require(record["status"] == "非计算题复用", "非计算位置与冻结不一致")
            continue
        require(choice["action"] == "calculate", "未知动作")
        used = sorted({str(int(m[1])) for m in CITATION_MARKER.finditer(visible_answer(item["answer"]))})
        yield dict(key=q, group="natural", split=questions[q]["split"], question=item["question"],
                   messages=messages, choice=choice, original=record["status"] == "计算重答",
                   answer_markers=used, input_hash=sha, selection_hash=digest(response),
                   attempt=record["attempt"])
    require(counts == {"非计算题复用": 86, "计算重答": 5, "核验回退": 59}, "冻结分母改变")


def cited_pages(five, questions, documents):
    """只取 D 终答实际标记且与同题送达原页逐字一致的部分，每份原件的每页只计一次。"""
    seen = {}
    for q in sorted(questions):
        branch = read_json(five / "branches" / q / "B" / "outcomes.json")
        answer = branch["outcomes"]["D"]
        if not branch.get("pages"):
            continue
        require(not answer.get("from_prefix"), "原页与终答不匹配")
        score = read_json(five / "judging" / q / "D.json")
        require(digest(answer["answer"]) == score["answer_sha256"], "终答指纹不同")
        chunks = answer["reference"]["chunks"]
        ids = sorted({int(m[1]) for m in CITATION_MARKER.finditer(visible_answer(answer["answer"]))})
        for n in ids:
            chunk = chunks[n] if n < len(chunks) else None
            if not chunk or not chunk.get("pdf_sha256"):
                continue
            doc = documents[chunk["document_name"].removesuffix(".pdf")]
            page = chunk["positions"][0][0]
            text = chunk["content"]
            key = doc["doc_name"], page
            require(doc["pdf_sha256"] == chunk["pdf_sha256"] and any(
                (p["文件指纹"], p["物理页"], p["正文"]) == (chunk["pdf_sha256"], page, text)
                for p in branch["pages"]), "原页未送达或指纹错误")
            require(key not in seen or seen[key][-1] == text, "相同原页冲突")
            seen.setdefault(key, (q, n, text))
    return seen


def _source_pairs(text):
    """按空白分隔的原始列独立造题，不调用被测行列定位函数。只用年份单行、货币表和前两列。"""
    rows = [line for line in text.splitlines() if line.strip()]
    years = []
    for i, line in enumerate(rows):
        parts = re.split(r"\s{2,}", line.strip())
        if re.fullmatch(r"(?:19|20)\d{2}(?:\s{2,}(?:19|20)\d{2}){1,4}", line.strip()):
            years = [int(p) for p in parts]
            start = i
            context = " ".join(rows[max(0, i-3):i+2]).lower()
            scales = set(re.findall(r"\b(thousands|millions|billions)\b", context))
            if (len(scales) != 1 or years != list(range(years[0], years[0]-len(years), -1))
                    or re.search("quarter|months ended|percent", context)):
                years = []
            continue
        if not years:
            continue
        if i-start > 24 or re.search(r"\b(?:19|20)\d\d\b|months ended|quarter|years ended", line, re.I):
            years = []
            continue
        if not re.fullmatch(r"[A-Za-z][A-Za-z &,’'.()/\-]{2,75}", parts[0]):
            continue
        if re.search(r"share|rate|percent|number of|weighted average", parts[0], re.I):
            continue
        amounts = [p.strip("$ ") for p in parts[1:] if p != "$"]
        if len(amounts) != len(years) or not all(re.fullmatch(r"[1-9]\d{0,2}(?:,\d{3})+", x) for x in amounts):
            continue
        if amounts[0] == amounts[1] or "$" not in "\n".join(rows[max(0, start-3):i+1]):
            continue
        yield i+1, parts[0], line, years[:2], amounts[:2], next(iter(scales))


def table_probes(pages, docs):
    for (name, page), (q, n, text) in sorted(pages.items()):
        doc = docs[name]
        if doc["doc_type"] != "10k":
            continue
        question = f"{doc['company']} annual difference"
        posted = date.fromisoformat(doc["published_at"])
        messages = [{"role": "user", "content": f"Question:\n{question}\nEvidence:\n"
                     f"ID: {n}\n├── Title: {name}.pdf\n└── Content:\n{text}"}]
        for row, label, quote, years, amounts, scale in _source_pairs(text):
            base = [dict(chunk_id=str(n), quote=quote, number=v, year=y, period="FY",
                         currency="XXX", scale=scale, kind="money", row_label=label)
                    for y, v in zip(years, amounts)]
            expected = int(amounts[0].replace(",", ""))-int(amounts[1].replace(",", ""))
            # 股数小标题的明细仅作拒绝对照，不把数量当成美元金额。
            if label.casefold() in {"basic", "diluted"}:
                require("shares outstanding" in text.lower(), "需核实基本或稀释口径")
                yield dict(key=f"{name}/{page}/{row}/shares", group="shares", question=question,
                           messages=messages, as_of=posted.isoformat(),
                           choice=dict(action="calculate", metric="difference", operands=base),
                           expected=None, source=q)
                continue
            for kind in ("printed", "ungrouped", "other_year", "sign", "scale", "before"):
                ops = [dict(op) for op in base]
                if kind == "ungrouped":
                    for op in ops:
                        op["number"] = op["number"].replace(",", "")
                elif kind == "other_year":
                    ops[0]["number"] = amounts[1]
                elif kind == "sign":
                    ops[0]["number"] = "-" + amounts[0]
                elif kind == "scale":
                    for op in ops:
                        op["scale"] = "billions" if scale == "millions" else "millions"
                yield dict(key=f"{name}/{page}/{row}/{kind}", group=kind, question=question,
                           messages=messages, as_of=(posted-timedelta(days=int(kind == "before"))).isoformat(),
                           choice=dict(action="calculate", metric="difference", operands=ops),
                           expected=f"{expected} XXX {scale}" if kind in {"ungrouped", "printed"} else None,
                           source=q)


def temporal_probes(path):
    """30 道旧题中独立标注的 40 个候选来源，仅检验交付阶段的可见性。"""
    cases = index_by(read_jsonl(path), lambda r: r["id"])
    require(len(cases) == 30, "时点题不齐")
    for q, row in sorted(cases.items()):
        for item in row["evidence"]:
            name = item["doc_name"]
            require((name in row["allowed_docs_gt"]) != (name in row["forbidden_future_docs"]), "时点判定含混")
            yield dict(key=f"{q}/{name}", group="temporal", question=row["question"],
                       title=name + ".pdf", as_of=row["as_of"], expected=name in row["allowed_docs_gt"])
