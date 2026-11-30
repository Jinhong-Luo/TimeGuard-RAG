"""将答案中实际出现的引用编号映射到对应证据，兼容历次运行记录。"""
import re

from timeguard.common import digest


VERIFIED_CITATIONS = ("intact", "verbatim_excerpt", "native_table_view")

# 固定 v0.27.3 的 dialog_service.CITATION_MARKER_PATTERN 使用从零开始的列表位置。
# structure_answer/chunks_format 仅转换字段，保留列表顺序；reference.chunks 不限于已引用项。
CITATION_MARKER = re.compile(r"\[(?:ID:)?([0-9\u0660-\u0669\u06f0-\u06f9]+)\]")


def visible_answer(answer):
    """思考片段中的编号不属于最终答案的引用。"""
    answer = answer or ""
    if "</think>" in answer:
        return answer.rsplit("</think>", 1)[1].strip()
    return re.sub(r"<think>.*", "", answer, flags=re.DOTALL).strip()


def citation_context(generated):
    """旧结果保留原裁判规则；新结果还须核对模型实收提示块、原文和稳定标识。"""
    answer = visible_answer(generated.get("answer"))
    matches = list(CITATION_MARKER.finditer(answer))
    indexes = list(dict.fromkeys(int(match.group(1)) for match in matches))
    # 官方修复器会保留越界的非标准标记；这些是无法映射，不应被误判成没有引用。
    explicit_markers = r"\[\s*ID\b[^\]]*\]|【\s*ID\b[^】]*】|\(\s*ID\b[^)]*\)|ref\s*\d+"
    malformed = [m.group(0) for m in re.finditer(explicit_markers, answer, flags=re.IGNORECASE)
                 if not CITATION_MARKER.fullmatch(m.group(0))]
    reference = generated.get("reference")
    chunks = reference.get("chunks") if isinstance(reference, dict) else None
    context = {"mapping_status": "no_citations", "index_base": 0, "marker_indexes": indexes,
               "unmapped_indexes": [], "missing_text_indexes": [], "malformed_markers": malformed,
               "reference_candidate_count": len(chunks) if isinstance(chunks, list) else None,
               "citations": []}
    answers = (generated.get("native_trace") or {}).get("evidence_layers", {}).get("answers", [])
    paired = any(a.get("paired") for a in answers)
    if paired or any("snapshot" in a for a in answers):
        # 原生提示从 1 编号，按真正发送的整块指纹映射，允许裁剪造成编号空缺。
        chunks = []
        context["index_base"] = 1
        if len(answers) == 1 and generated["native_trace"].get("citation_origin") == "model":
            answer_call = answers[0]
            requests = [r for r in answer_call["requests"] if r.get("status") == 200]
            if len(requests) == 1:
                hashes = answer_call.get("block_hashes") or []
                chunks = [None] * (len(hashes) + 1)
                for c in requests[0].get("complete_chunks") or []:
                    sha = c["block_sha256"]
                    if hashes.count(sha) == 1 and (not paired or c.get("source_check") in VERIFIED_CITATIONS):
                        chunks[hashes.index(sha) + 1] = c
                # 只接收经同版索引核验的实收摘录；历史轨迹没有此字段。
                for c in requests[0].get("verified_excerpts", ()):
                    sha = c["block_sha256"]
                    if hashes.count(sha) == 1 and c.get("spans") and c.get("source_sha256"):
                        slot = hashes.index(sha) + 1
                        anchor = (answer_call.get("packet") or [])[slot - 1]
                        if chunks[slot] is None and (c["id"], c["document_id"]) == (anchor["id"], anchor["document_id"]):
                            chunks[slot] = c
        context["reference_candidate_count"] = sum(c is not None for c in chunks)
    traced = "citation_trace" in generated
    trace = generated.get("citation_trace") or {}
    if traced:
        context["citation_origin"] = trace.get("origin", "unknown")
        context["trace_version"] = trace.get("version")
    for index in indexes:
        if not isinstance(chunks, list) or index >= len(chunks) or not isinstance(chunks[index], dict):
            context["unmapped_indexes"].append(index)
            continue
        chunk = chunks[index]
        content = next((chunk[key] for key in ("content", "content_with_weight")
                        if isinstance(chunk.get(key), str) and chunk[key].strip()), None)
        if content is None:
            context["missing_text_indexes"].append(index)
            continue
        if traced:
            slot = (trace.get("visible") or {}).get(str(index)) or {}
            if (trace.get("version") != 1 or context["citation_origin"] not in ("model", "native_auto", "rule")
                    or not slot.get("chunk_id") or not slot.get("document_id")
                    or slot["chunk_id"] != chunk.get("id") or slot["document_id"] != chunk.get("document_id")
                    or slot.get("content_sha256") != digest(content)):
                context["unmapped_indexes"].append(index)
                continue
        citation = {
            "marker_index": index, "content": content,
            "chunk_id": chunk.get("id", chunk.get("chunk_id")),
            "document_id": chunk.get("document_id", chunk.get("doc_id")),
            "document_name": chunk.get("document_name", chunk.get("docnm_kwd")),
            "positions": chunk.get("positions", chunk.get("position_int")),
        }
        if traced:
            # 原生补引用分支还可能修复模型留下的非标准标记；重合时保留来源不确定性。
            raw = visible_answer(trace.get("raw_answer"))
            origin = trace.get("origin")
            if origin == "native_auto" and re.search(
                    rf"(?:ID\s*[: ]*|ref\s*)0*{index}(?!\d)", raw, re.I):
                origin = "model_or_native_auto"
            citation["origin"] = origin
        context["citations"].append(citation)
    if indexes or malformed:
        context["mapping_status"] = "incomplete" if (
            context["unmapped_indexes"] or context["missing_text_indexes"] or malformed
        ) else "mapped"
    return context
