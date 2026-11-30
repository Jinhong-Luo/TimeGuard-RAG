"""将财务操作数绑定到原文、期间与单位，并按统一口径计算指标。"""
from decimal import Decimal
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from timeguard.evidence.table_rows import evidence_lines


Metric = Literal["growth", "margin", "ratio", "percentage_point_change", "period_sum"]


class Operand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    chunk_id: str = Field(min_length=1, max_length=128)
    line_number: int | None = Field(default=None, ge=1)
    quote: str = Field(default="", max_length=2400)
    number: str = Field(max_length=64, pattern=r"^(?:-?\d[\d,]*(?:\.\d+)?|\(\d[\d,]*(?:\.\d+)?\))$")
    year: int = Field(ge=1900, le=2100)
    period: str = Field(pattern=r"^(FY|Q[1-4])$")
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    scale: Literal["ones", "thousands", "millions", "billions"]
    kind: Literal["money", "percentage"]
    row_label: str = Field(default="", max_length=200)

    @model_validator(mode="after")
    def require_evidence(self):
        if self.line_number is None and not self.quote.strip():
            raise ValueError("操作数须提供展示行号或逐字原句")
        return self


def amount(operand):
    number = operand.number
    if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", number.strip("()-")):
        raise ValueError("金额分隔符无效")
    value = Decimal(number.strip("()-").replace(",", ""))
    return -value if number.startswith(("-", "(")) else value


def calculate_financial_metric(metric, left, right, additional=()):
    operands = [left, right, *additional]
    if additional and metric != "period_sum":
        raise ValueError("此公式只允许两个操作数")
    if metric in ("percentage_point_change", "period_sum"):
        if not left.row_label or any(o.row_label.casefold() != left.row_label.casefold() or o.period != left.period for o in operands):
            raise ValueError("多期比较需要同一指标和同类期间")
        if len({o.year for o in operands}) != len(operands):
            raise ValueError("多期操作数出现重复年份")
        if metric == "percentage_point_change":
            if left.year <= right.year or any(o.kind != "percentage" for o in operands):
                raise ValueError("百分点差需要本期和较早期间的两个百分数")
            return f"{amount(left) - amount(right):f} 个百分点"
        if any((o.kind, o.currency, o.scale) != ("money", left.currency, left.scale) for o in operands):
            raise ValueError("汇总需要统一币种与单位的金额")
        if not re.search(r"sales|revenue|income|profit|expense|cash flow|销售|收入|利润|费用|现金流", left.row_label, re.I):
            raise ValueError("汇总仅支持已识别的期间流量指标")
        if left.currency == "XXX" and any(o.chunk_id != left.chunk_id for o in operands):
            raise ValueError("币种未知时仅允许在同一表内汇总")
        return f"{sum(map(amount, operands)):f} {left.currency} {left.scale}"
    if left.kind != "money" or right.kind != "money":
        raise ValueError("该工具需要两个金额，不能混入百分比")
    if (left.currency, left.scale) != (right.currency, right.scale):
        raise ValueError("须先统一币种和金额单位")
    if left.currency == "XXX" and left.chunk_id != right.chunk_id:
        raise ValueError("币种未明时，两个数值必须来自同一张财务表")
    if left.period != right.period or left.year != right.year + int(metric == "growth"):
        raise ValueError("增长率需要相邻年度的同一期间，其他比率需要同一期间")
    if metric == "growth" and left.row_label.casefold() != right.row_label.casefold():
        raise ValueError("增长率的两个操作数需要相同指标")
    if metric == "margin" and right.row_label and not re.search(r"revenue|sales|营收|收入|销售", right.row_label, re.I):
        raise ValueError("利润率分母必须为对应期间的收入")
    a, b = amount(left), amount(right)
    if b == 0:
        raise ValueError("分母为零，无法计算")
    value = (a-b)/b if metric == "growth" else a/b
    if metric != "ratio":
        value *= 100
    return f"{value:.4f}".rstrip("0").rstrip(".") + ("%" if metric != "ratio" else "")


def verify_operand(operand, evidence, visible_lines=None):
    content = evidence["content"]
    quote = operand.quote
    if operand.line_number is not None:
        lines = evidence_lines(content)
        shown = next((line["text"] for line in visible_lines or () if line["number"] == operand.line_number), None)
        if not shown or operand.line_number > len(lines) or not lines[operand.line_number-1].startswith(shown):
            raise ValueError("所选行号无法在实收资料和回读原文中核对")
        quote = shown
    elif not quote or quote not in content or (visible_lines is not None and
            not any(quote in line["text"] for line in visible_lines)):
        raise ValueError("所引原句未出现在证据中")
    number = re.escape(operand.number)
    ending = r"\s*%" if operand.kind == "percentage" else r"(?![\d.,)%])"
    match = re.compile(r"(?<![\d.,(−\-])" + number + ending)
    if not match.search(quote):
        raise ValueError("数值及正负号无法与引用原句核对")
    html_table = "<table" in content.lower()
    pipe_table = bool(operand.line_number and quote.count("|") >= 2)
    if html_table or pipe_table:
        if (not operand.line_number or (html_table and content.lower().count("<table") != 1)
                or re.search(r"(?:rowspan|colspan)\s*=\s*['\"]?(?:[2-9]|\d{2,})", content, re.I)):
            raise ValueError("表格列对应关系无法核验")
        def cells_of(line):
            line = line.strip()
            if not html_table:
                line = line.removeprefix("|")
            return [c.strip() for c in line.removesuffix("|").split("|")]
        cells = cells_of(quote)
        if operand.row_label and "".join(cells[0].casefold().split()) != "".join(operand.row_label.casefold().split()):
            raise ValueError("指标与所选表格行不一致")
        preceding = [line for line in visible_lines or () if line["number"] < operand.line_number]
        if not html_table:
            # 管线表仅从当前连续表格区间取表头，防止继承前一张表的列年。
            boundary = max((line["number"] for line in preceding if "|" not in line["text"]), default=0)
            preceding = [line for line in preceding if line["number"] > boundary]
        headers = [line["text"] for line in preceding
                   if "|" in line["text"] and re.search(r"\b(?:19|20)\d{2}\b", line["text"])]
        header = cells_of(headers[-1]) if headers else []
        year_columns = [(i, m[1]) for i, cell in enumerate(header)
                        if (m := re.fullmatch(r"(?:FY\s*)?((?:19|20)\d{2})\s*\**", cell, re.I))]
        spans = [(i, next((j for j,_ in year_columns if j > i), len(header)))
                 for i,y in year_columns if y == str(operand.year)]
        if len(spans) != 1 or len(header) != len(cells) or (html_table and not quote.endswith("|")):
            raise ValueError("所选数值与可见表头的年份列不一致")
        start, end = spans[0]
        # 财报解析可能把货币符号单独排成一列。仅合并无标题的相邻列且要求唯一数值。
        values = [v for v in cells[start:end] if v not in ("", "$", "€", "£")]
        if any(header[start+1:end]) or len(values) != 1 or not match.search(values[0]):
            raise ValueError("所选数值与可见表头的年份列不一致")
    elif str(operand.year) not in quote or (operand.row_label and operand.row_label.casefold() not in quote.casefold()):
        raise ValueError("原句缺少对应年份或指标")
    if operand.period.startswith("Q") and operand.period.lower() not in content.lower():
        raise ValueError("证据缺少所选季度")
    if operand.kind == "percentage":
        return quote
    currencies = {"USD": r"\bUSD\b|U\.S\. dollars?|US dollars?|US\$",
                  "EUR": r"\bEUR\b|euros?|€", "GBP": r"\bGBP\b|sterling|£"}
    currency_pattern = currencies.get(operand.currency, r"\b" + operand.currency + r"\b")
    if operand.currency == "XXX":
        if content.lower().count("<table") != 1 or re.search(r"\b(EUR|GBP|CAD|AUD|USD|CNY)\b|€|£", content, re.I):
            raise ValueError("未明确币种的计算需要来自同一张单币种金额表")
        currency_pattern = r"\$"
    if not re.search(currency_pattern, content, re.I):
        raise ValueError("证据缺少明确币种")
    if operand.scale != "ones" and not re.search(operand.scale.rstrip("s"), content, re.I):
        raise ValueError("证据缺少所选金额单位")
    if operand.scale == "ones" and re.search(r"(?:\b|in)(?:million|thousand|billion)s?(?:\b|except)", content, re.I):
        raise ValueError("原文标有缩放单位，无法按基本单位计算")
    return quote
