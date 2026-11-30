"""组织财报问答的检索、工具选择、原文核验、计算和追问。"""
from decimal import InvalidOperation
import re
from typing import TypedDict

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field

from timeguard.common import digest
# 显式重导出旧入口提供的取数和表行工具。
from timeguard.evidence.operands import (
    Metric, Operand, amount as amount, calculate_financial_metric, verify_operand,
)
from timeguard.evidence.table_rows import (
    TableText as TableText, evidence_lines as evidence_lines, present_evidence,
)
from timeguard.retrieval.scope import scope


class Selection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric: Metric | None
    left: Operand | None
    right: Operand | None
    additional: list[Operand] = Field(default_factory=list, max_length=10)
    missing: str = Field(max_length=800)


class CalculationArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric: Metric
    left: Operand
    right: Operand
    additional: list[Operand] = Field(default_factory=list, max_length=10)


class ClarifyArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=800)


def tool_selection(message):
    calls = message.get("tool_calls") if isinstance(message, dict) else None
    if not isinstance(calls, list) or len(calls) != 1 or not isinstance(calls[0], dict):
        raise ValueError("模型没有返回单一的财报工具调用")
    if calls[0].get("type") != "function" or not isinstance(calls[0].get("id"), str) or not calls[0]["id"]:
        raise ValueError("每步必须恰好返回一个带标识的工具调用")
    call = calls[0]
    fn = call.get("function")
    if not isinstance(fn, dict) or not isinstance(fn.get("arguments"), str):
        raise ValueError("工具参数须为 JSON 对象文本")
    if fn["name"] == "calculate_financial_metric":
        values = CalculationArgs.model_validate_json(fn["arguments"])
        selection = Selection(**values.model_dump(), missing="")
    elif fn["name"] == "request_financial_inputs":
        values = ClarifyArgs.model_validate_json(fn["arguments"])
        selection = Selection(metric=None, left=None, right=None, missing=values.question)
    else:
        raise ValueError("收到未声明的财报工具")
    return selection, {"id": call["id"], "name": fn["name"]}


class AgentState(TypedDict, total=False):
    question: str
    as_of: str | None
    candidates: list
    plan: dict
    selected: dict
    facts: list
    answer: str
    status: str
    usage: dict | None
    tool_call: dict


def build_graph(search_reports, get_evidence, select_operands, documents):
    async def search_node(s):
        try:
            plan = scope(s["question"], documents, s.get("as_of"))
        except ValueError:
            return {"status": "clarify", "answer": "请用 YYYY-MM-DD 补充有效的历史截止日期。"}
        if len(plan["companies"]) != 1:
            return {"status": "clarify", "answer": "请明确要计算的公司。", "plan": plan}
        if not plan["years"]:
            return {"status": "clarify", "answer": "请补充要计算的财年或期间。", "plan": plan}
        chunks = present_evidence(await search_reports(s["question"], plan))
        if not chunks:
            return {"status": "clarify", "answer": "本次检索范围内缺少可用证据。", "plan": plan}
        return {"status": "search_ok", "candidates": chunks, "plan": plan}

    async def select_node(s):
        selection, usage, call = await select_operands(s["question"], s["candidates"])
        if not selection.left or not selection.right or selection.missing:
            return {"status": "clarify", "answer": selection.missing or "需要两个可核验的金额。", "usage": usage, "tool_call": call}
        return {"status": "selected", "selected": selection.model_dump(), "usage": usage, "tool_call": call}

    async def calculation(s):
        sel = Selection.model_validate(s["selected"])
        available = {c["id"]: c for c in s["candidates"]}
        facts = []
        try:
            for operand in (sel.left, sel.right, *sel.additional):
                candidate = available.get(operand.chunk_id)
                if not candidate or candidate["document_id"] not in s["plan"]["document_ids"]:
                    raise ValueError("引用不在本次检索范围内")
                evidence = await get_evidence(candidate)
                if (evidence["id"], evidence["document_id"]) != (candidate["id"], candidate["document_id"]):
                    raise ValueError("返回的证据标识不匹配")
                if evidence["content"] != candidate["content"]:
                    raise ValueError("检索后证据正文已变化，请重新检索")
                if (re.search(r"\bconsolidated\b|合并报表", s["question"], re.I) and
                        not re.search(r"consolidated|合并", evidence["content"], re.I)):
                    raise ValueError("当前证据没有明确标注问题要求的合并口径")
                quote = verify_operand(operand, evidence, candidate["visible_lines"])
                title = re.search(r"<caption\b[^>]*>(.*?)</caption>", evidence["content"], re.I | re.S)
                facts.append({**operand.model_dump(), "company": s["plan"]["companies"][0],
                              "table_caption": re.sub(r"<[^>]+>", "", title[1]).strip() if title else None,
                              "document_name": candidate.get("document_name") or candidate.get("document_keyword"),
                              "quote": quote, "content_sha256": digest(evidence["content"]),
                              "document_id": evidence["document_id"],
                              "positions": evidence.get("positions", [])})
            if sel.left.year not in s["plan"]["years"] or (sel.metric != "growth" and sel.right.year not in s["plan"]["years"]):
                raise ValueError("计算期间与问题指定年份不一致")
            requested = s["plan"]["quarters"]
            if sel.metric in ("margin", "ratio") and len(s["plan"]["years"]) > 1:
                raise ValueError("需要逐年计算并比较；单个比率不足以回答多期问题")
            if requested and (len(requested) != 1 or sel.left.period != f"Q{requested[0]}"):
                raise ValueError("计算期间与问题指定季度不一致")
            if sel.metric == "period_sum" and set(s["plan"]["years"]) != {f["year"] for f in facts}:
                raise ValueError("汇总操作数未完全覆盖问题指定的年份")
            result = calculate_financial_metric(sel.metric, sel.left, sel.right, sel.additional)
        except (ValueError, InvalidOperation) as exc:
            return {"status": "clarify", "answer": str(exc), "facts": facts}
        a, b = sel.left.number, sel.right.number
        formula = f"({a} − {b}) ÷ {b}" if sel.metric == "growth" else f"{a} ÷ {b}"
        if sel.metric == "percentage_point_change":
            formula = f"{a}% − {b}%"
        elif sel.metric == "period_sum":
            formula = " + ".join(f["number"] for f in facts)
        return {"status": "answered", "answer": f"{formula} = {result}", "facts": facts}

    graph = StateGraph(AgentState)
    graph.add_node("search_reports", search_node)
    graph.add_node("select_operands", select_node)
    graph.add_node("calculate", calculation)
    graph.add_edge(START, "search_reports")
    graph.add_conditional_edges("search_reports", lambda s: "select_operands" if s["status"] == "search_ok" else END)
    graph.add_conditional_edges("select_operands", lambda s: "calculate" if s["status"] == "selected" else END)
    graph.add_edge("calculate", END)
    return graph.compile()

