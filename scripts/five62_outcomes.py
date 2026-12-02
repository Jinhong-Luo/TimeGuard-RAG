"""从新生成的研究前缀派生五组作答，隔离金标并逐请求持久化。"""
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import fcntl
import json
import time
import urllib.error
from urllib.parse import quote

from audit_pdf_branch import supplement
from five62_bridge import CONFIG as C
from replay_two_table_cases import evidence_tokens
from timeguard.common import Client, digest, read_json, read_jsonl
from timeguard.evals import judge
from timeguard.evals.financebench_paired import save
from timeguard.evidence.citation_spans import visible_sections
from timeguard.evidence.fact_selection import PROMPT, selection_input, validate
from timeguard.evidence.formula_guard import check
from timeguard.llm.bridge import post_completion
from timeguard.research.pdf_excerpt import read_pages
from timeguard.research.note_review import FINAL_DEFINITIONS

AUDIT = ("检查草稿中的每个关键结论能否由实收材料完整支持。负面结论和穷举需要明确披露或完整表尾，"
         "比较题须核对全部候选。材料充分时缺口填空。缺材料时写具体缺项，并从本题允许报告中选择唯一目标，"
         "无法唯一定位时文件填空。用原报告语言给出短定位词。只返回 JSON，缺口和文件是字符串，定位词是字符串列表。")
JUDGE_EXTRA = (" 对不存在、仅有、完整枚举等结论，引用需要有明确的穷尽性披露，或能看到完整清单的"
               "起止边界（含明确表尾、附注或下一节）。只有最后一个可见项目不能单独证明没有后续行。")


def transport_failure(error):
    message = str(error).casefold()
    return isinstance(error, (TimeoutError, ConnectionError, urllib.error.URLError)) or any(
        s in message for s in ("timed out", "timeout", "超时", "stream disconnected", "connection reset",
        "connection refused", "connection closed", "error sending request", "temporarily unavailable",
        "transport error", "network error", "http 408", "http 503", "http 504",
        "workspace routing discovery failed")) or message.strip() == "readerror"


def call(folder, label, body, rt, effort):
    path = folder / (label + ".json")
    signature = digest(body)
    if not path.exists():
        start = time.monotonic()
        save(folder / (label + "-request.json"), body)
        for retry in range(3):
            try:
                response = post_completion(rt["base_url"], body, rt["token"], 480)
                break
            except (TimeoutError, OSError, RuntimeError) as exc:
                transient = transport_failure(exc)
                save(folder / (label + f"-error-{time.time_ns()}.json"),
                     {"signature": signature, "transport": transient, "detail": str(exc)[:1400]})
                if not transient or retry == 2:
                    raise
                time.sleep(2 ** (retry + 1))
        save(path, {"signature": signature, "seconds": time.monotonic() - start, "response": response})
    entry = read_json(path)
    response = entry["response"]
    meta = response.get("bridge_metadata", {})
    if (entry["signature"] != signature or meta.get("actual_model") != C["model"] or
            meta.get("reasoning_effort") != effort or meta.get("transport") != judge.TRANSPORT):
        raise ValueError("请求或实收模型身份不符")
    return response


def decision(folder, label, prompt, material, rt):
    body = {"model": C["model"], "reasoning_effort": C["generation_effort"], "stream": False,
            "response_format": {"type": "json_object"}, "messages": [{"role": "system", "content": prompt},
            {"role": "user", "content": json.dumps(material, ensure_ascii=False)}]}
    return json.loads(call(folder, label, body, rt, C["generation_effort"])["choices"][0]["message"]["content"])


def evidence_state(row):
    if row.get("answer_status") == "no_evidence":
        # 原生空结果没有终答请求。只有真正找到新材料后才将此模板发给模型。
        return {"model": C["model"] + "@" + C["generation_effort"], "stream": False, "messages": [
            {"role": "system", "content": FINAL_DEFINITIONS + " 用用户问题的语言回答，仅依据实收材料，"
             "逐项标注 [ID:编号]。缺少关键事实时指出缺项。"},
            {"role": "user", "content": "Question:\n" + row["question"] + "\nEvidence:\n"}]}, {}, ""
    layer, = row["native_trace"]["evidence_layers"]["answers"]
    req, = [r for r in layer["requests"] if r["status"] == 200]
    body = deepcopy(req["body"])
    sections = visible_sections(body["messages"])
    context = judge.citation_context({**row, "answer": " ".join(f"[ID:{i}]" for i in sections)})
    chunks = {r["marker_index"]: {**r, "id": r["chunk_id"]} for r in context["citations"]}
    prior = layer.get("enhancement", {}).get("calculation", {}).get("instruction", "")
    return body, chunks, prior


def with_evidence(body, evidence):
    candidate = deepcopy(body)
    user = candidate["messages"][-1]
    intro, sep, _ = user["content"].partition("\nEvidence:\n")
    if not sep:
        raise ValueError("原生终答缺少独立证据段")
    user["content"] = intro + sep + evidence
    return candidate


def answer_again(folder, label, row, body, chunks, prior, allowed, rt, state):
    body = deepcopy(body)
    system = body["messages"][0]
    if prior:
        if system["content"].count(prior) != 1:
            raise ValueError("无法唯一替换前次操作数核验")
        system["content"] = system["content"].replace(prior, "")
    def original(chunk):
        if chunk.get("pdf_sha256"):
            return chunk
        client = Client(read_json("configs/r0-low.json")["base_url"])
        raw, = client.request("GET", f"/datasets/{state['dataset_id']}/documents/{quote(chunk['document_id'])}"
                                    f"/chunks?id={quote(chunk['id'])}")["chunks"]
        return {**raw, "document_id": raw.get("document_id", raw.get("doc_id"))}
    sections = visible_sections(body["messages"])
    shown = [{**chunk, "citation_number": i} for i, chunk in sorted(chunks.items()) if i in sections]
    guard = check(row["question"], shown, allowed, original)
    if guard["instruction"]:
        system["content"] += "\n" + guard["instruction"]
    body["stream"] = False
    response = call(folder, label, body, rt, C["generation_effort"])
    refs = [chunks.get(i) for i in range(max(sections, default=0) + 1)]
    result = {"id": row["id"], "status": "ok", "answer_status": "completed",
              "answer": response["choices"][0]["message"]["content"], "reference": {"chunks": refs}}
    return result, body, guard["instruction"]


def render(i, chunk):
    return f"ID: {i}\n├── Title: {chunk['document_name']}\n└── Content:\n{chunk['content']}"


def extend_pdf(body, chunks, pages, doc_id):
    shown = visible_sections(body["messages"])
    evidence = body["messages"][-1]["content"].partition("\nEvidence:\n")[2]
    result = dict(chunks)
    delivered = []
    n = max(shown, default=0) + 1
    for page in pages:
        chunk = {"id": f"{page['文件指纹']}-{page['物理页']}", "document_id": doc_id,
                 "document_name": page["文件"], "content": page["正文"], "positions": [[page["物理页"]]],
                 "pdf_sha256": page["文件指纹"]}
        part = render(n, chunk)
        try:
            evidence_tokens(evidence + "\n\n" + part)
        except ValueError:
            if delivered:
                break
            try:
                evidence_tokens(part)
            except ValueError:
                break
            evidence, result = "", {}
        evidence = (evidence + "\n\n" + part).lstrip("\n")
        result[n] = chunk
        delivered.append(page)
        n += 1
    return with_evidence(body, evidence), result, delivered


def derive(root, row, rt, state):
    prefix = row["prefix"]
    folder = root / "branches" / row["id"] / prefix
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "outcomes.json"
    twin = {"A": "C", "B": "D"}.get(prefix)
    scoped = (row["native_trace"].get("plan") or {}).get("document_ids") or []
    empty_draft = bool(scoped and twin and row.get("answer_status") == "no_evidence")
    if path.exists():
        saved = read_json(path)
        if saved["prefix_hash"] != digest(row):
            raise ValueError("已有 PDF 分支和研究前缀指纹不同")
        if not empty_draft or saved.get("empty_draft_checked"):
            return saved
        path.replace(folder / "before-empty-draft-fix.json")
    scores = {prefix: row}
    actions = {"draft_search": 0, "pdf_trigger": False, "delivered_pages": 0}
    extras = {}
    if twin:
        scores[twin] = row
    if twin and (row.get("answer_status") == "completed" or empty_draft):
        branch_start = time.monotonic()
        layer, = row["native_trace"]["evidence_layers"]["answers"]
        first_calls = layer.get("enhancement", {}).get("supplement_calls", 0)
        allowed = row["native_trace"]["plan"]["document_ids"]
        docs = {k + ".pdf": v["id"] for k, v in state["documents"].items() if v["id"] in allowed}
        body, chunks, prior = evidence_state(row)
        candidate = row

        def audit(label):
            return decision(folder, label, AUDIT, {"问题": row["question"], "草稿": candidate["answer"],
                            "实收证据": visible_sections(body["messages"]), "允许报告": sorted(docs)}, rt)

        check_gap = audit("draft-audit")
        gap = check_gap["缺口"].strip()
        name = check_gap["文件"]
        if prefix == "B" and not first_calls and gap and name in docs:
            actions["draft_search"] = 1
            hits_path = folder / "search-hits.json"
            if not hits_path.exists():
                save(hits_path, supplement(docs[name], check_gap["定位词"]))
            pool = list(chunks.values())
            existing = {c["id"] for c in pool}
            pool.extend({"id": h["id"], "content": h["content_with_weight"], "positions": h.get("position_int"),
                         "document_name": name, "document_id": docs[name]} for h in read_json(hits_path)
                        if h["id"] not in existing)
            if len(pool) >= 4 and len(pool) > len(chunks):
                material = selection_input(row["question"], [gap], pool, list(range(1, len(chunks) + 1)))
                reply = decision(folder, "search-select", PROMPT, material, rt)
                try:
                    choice = validate(reply, pool, [gap])
                    selected = {i: pool[k - 1] for i, k in enumerate(choice["ids"], 1)}
                    evidence = "\n\n".join(render(i, c) for i, c in selected.items())
                    evidence_tokens(evidence)
                except (ValueError, KeyError, TypeError) as exc:
                    actions["search_fallback"] = str(exc)
                else:
                    candidate, body, prior = answer_again(folder, "search-answer", row, with_evidence(body, evidence),
                                                          selected, prior, allowed, rt, state)
                    chunks = selected
                    scores[prefix] = scores[twin] = candidate
                    check_gap = audit("pdf-audit")
                    gap = check_gap["缺口"].strip()
                    name = check_gap["文件"]
        # B 在还有补搜预算时须核查草稿；若预算用尽，草稿核查只计入 D。
        shared_seconds = time.monotonic() - branch_start if prefix == "B" and not first_calls else 0
        actions["shared_seconds"] = shared_seconds
        actions["shared_audit"] = prefix == "B" and not first_calls
        actions["pdf_trigger"] = bool(gap)
        if gap and name in docs:
            pages = read_pages("data/financebench/pdfs", name, set(docs), check_gap["定位词"])
            new_body, new_chunks, delivered = extend_pdf(body, chunks, pages, docs[name])
            if delivered:
                scores[twin], _, _ = answer_again(folder, "pdf-answer", row, new_body, new_chunks, prior,
                                                   allowed, rt, state)
                extras["pages"] = delivered
                actions["delivered_pages"] = len(delivered)
            actions["pdf_path"] = "回读" if delivered else ("超出预算" if pages else "未定位")
        else:
            actions["pdf_path"] = "无法确定目标报告" if gap else "停止"
        actions["pdf_seconds"] = time.monotonic() - branch_start - shared_seconds
    # 原生完整轨迹单独落盘。位置在此显式引用前缀，避免复制大文件。
    outcomes = {k: ({"from_prefix": True} if v is row else v) for k, v in scores.items()}
    result = {"prefix_hash": digest(row), "outcomes": outcomes, "actions": actions,
              "empty_draft_checked": empty_draft, **extras}
    save(path, result)
    return result


def finish(root, ids, rows, rt, state, *, gold_path="data/financebench/gold.jsonl", arms=None):
    judge.MODEL, judge.EFFORT = C["model"], C["judge_effort"]
    if not judge.INSTRUCTIONS.endswith(JUDGE_EXTRA):
        judge.INSTRUCTIONS += JUDGE_EXTRA
    gold = {r["id"]: r for r in read_jsonl(gold_path)}
    def grade_prefixes(ident):
        for row in (r for r in rows if r["id"] == ident):
            branch = derive(root, row, rt, state)
            for arm, ref in branch["outcomes"].items():
                if arms is not None and arm not in arms:
                    continue
                answer = row if ref.get("from_prefix") else ref
                request = judge.build_request(gold[ident], answer)
                material = row["native_trace"]["evidence_layers"]["answers"]
                if ref.get("from_prefix"):
                    visible = [r["body"]["messages"] for a in material for r in a["requests"] if r["status"] == 200]
                else:
                    branch_dir = root / "branches" / ident / row["prefix"]
                    label = "pdf-answer" if C["arms"][arm]["pdf"] and branch["actions"]["delivered_pages"] else "search-answer"
                    sent = read_json(branch_dir / (label + "-request.json"))
                    stored = read_json(branch_dir / (label + ".json"))
                    if stored["signature"] != digest(sent) or stored["response"]["choices"][0]["message"]["content"] != answer["answer"]:
                        raise ValueError("重答与保存的实收材料不符")
                    visible = sent["messages"]
                signature = digest([request, visible])
                folder = root / "judging" / ident
                folder.mkdir(parents=True, exist_ok=True)
                path = folder / (signature + "-grade.json")
                previous = folder / (arm + ".json")
                if previous.exists() and branch.get("empty_draft_checked") and (
                    before := read_json(previous))["signature"] != signature and (
                    root / "branches" / ident / row["prefix"] / "before-empty-draft-fix.json").exists():
                    previous.replace(folder / (arm + "-" + before["signature"] + "-before-fix.json"))
                if previous.exists() and not path.exists():
                    before = read_json(previous)
                    old = read_json(folder / before["judge"])
                    # 旧验收位置已由相同的真实请求产生评分，升级指纹时只复核存档，不再调用裁判。
                    legacy_response = folder / (before["signature"] + "-request.json")
                    old_signature = digest([request, answer.get("reference")])
                    if (before["answer_sha256"] != digest(answer["answer"]) or
                            before["signature"] != old_signature or read_json(legacy_response) != request):
                        raise ValueError("已有裁判的请求与本次不符")
                    save(path, {**old, "judge_run_signature": signature, "prior_signature": before["signature"]})
                if not path.exists():
                    def send(url, body, token, timeout):
                        return call(folder, signature, body, rt, judge.EFFORT)
                    grade = judge.judge_one(gold[ident], answer, signature, rt["base_url"], rt["token"], 480, send)
                    if grade.get("judge_status") == "failed":
                        detail = grade.get("error", "").casefold()
                        if transport_failure(detail) or any(s in detail for s in (
                            "rate limit", "usage limit", "unauthorized", "quota", "401", "403", "429",
                            "模型身份不符", "实收模型身份不符", "judge endpoint")):
                            raise RuntimeError("评分服务未完成请求，保留前缀后诊断：" + ident)
                    save(path, grade)
                grade = read_json(path)
                save(folder / (arm + ".json"), {"id": ident, "arm": arm, "prefix": row["prefix"],
                     "judge": path.name, "signature": signature, "answer_sha256": digest(answer["answer"]),
                     "answer_correct": grade["answer_correct"], "citation_support": grade["citation_support"]})
    def one(ident):
        folder = root / "judging" / ident
        folder.mkdir(parents=True, exist_ok=True)
        with (folder / "grade.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            grade_prefixes(ident)
        print("已核对评分位置", ident, flush=True)
    if len(ids) == 1:
        one(ids[0])
        return
    with ThreadPoolExecutor(max_workers=min(len(ids), C["max_concurrent_questions"])) as pool:
        list(pool.map(one, ids))
