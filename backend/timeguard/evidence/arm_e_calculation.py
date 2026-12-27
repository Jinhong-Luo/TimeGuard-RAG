"""E 组在已送达材料上核对操作数和布局列，再按 Decimal 运算。"""
from decimal import Decimal
from html import escape
import re

from timeguard.evidence.operands import amount, calculate_financial_metric, verify_operand
from timeguard.evidence.table_rows import evidence_lines


ADDED = {"difference", "average_turnover", "quick_ratio", "quick_assets_ratio", "average", "cagr"}
VALUE = re.compile(r"(?<![\w.,])(?:\(\d[\d,]*(?:\.\d+)?\)|-?\d[\d,]*(?:\.\d+)?)(?:%)?(?![\w.,])")
YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")


def calculate(metric, ops):
    if len(ops) < 2:
        raise ValueError("至少需要两个操作数")
    first = ops[0]
    if metric not in ADDED:
        if metric not in {"growth", "margin", "ratio", "percentage_point_change", "period_sum"}:
            raise ValueError("不支持的公式")
        return calculate_financial_metric(metric, first, ops[1], ops[2:])
    if any((o.currency, o.scale, o.period, o.kind) !=
           (first.currency, first.scale, first.period, "money") for o in ops):
        raise ValueError("金额币种、单位或期间类型不同")
    if first.currency == "XXX" and len({o.chunk_id for o in ops}) != 1:
        raise ValueError("币种未明只允许同表运算")
    years = [o.year for o in ops]
    labels = [o.row_label.strip().casefold() for o in ops]
    if not all(labels):
        raise ValueError("缺少指标名称")
    values = [amount(o) for o in ops]
    a, b = values[:2]
    unit = ""
    if metric == "difference":
        if len(ops) != 2 or (years[0] != years[1] and (labels[0] != labels[1] or years[0] <= years[1])):
            raise ValueError("差额需要同期操作数或同指标本期减前期")
        value, unit = a - b, f" {first.currency} {first.scale}"
    elif metric == "average":
        if len(set(labels)) != 1 or len(set(years)) != len(years):
            raise ValueError("均值需要不同年度的同一指标")
        value, unit = sum(values) / len(values), f" {first.currency} {first.scale}"
    elif metric == "cagr":
        if len(ops) != 2 or labels[0] != labels[1] or years[0] <= years[1] or a < 0 or b <= 0:
            raise ValueError("复合增长率需要正的基期和较晚的同指标终值")
        value, unit = ((a / b) ** (Decimal(1) / (years[0] - years[1])) - 1) * 100, "%"
    else:
        if metric == "average_turnover":
            if len(ops) != 3 or labels[1] != labels[2] or sorted(years[1:]) != [years[0]-1, years[0]]:
                raise ValueError("周转率需要同一余额的期初期末两值")
            numerator, denominator = a, (b + values[2]) / 2
        else:
            if len(set(years)) != 1 or len(set(labels)) != len(labels):
                raise ValueError("速动比率需要同年不同项目")
            if metric == "quick_ratio" and len(ops) != 3:
                raise ValueError("速动比率依次需要流动资产、存货和流动负债")
            numerator = a-b if metric == "quick_ratio" else sum(values[:-1])
            denominator = values[-1]
        if not denominator:
            raise ValueError("分母为零")
        value = numerator / denominator
    return format(value, "f") + unit


def layout_cell(op, text):
    """查同一布局区域的表头，再用列内数值和行名双重定位。"""
    rows = [line for line in text.splitlines() if line.strip()]
    expected = " ".join(op.quote.split())
    matches = [i for i, r in enumerate(rows) if expected and " ".join(r.split()) == expected]
    if len(matches) != 1:
        raise ValueError("布局原文行不唯一")
    i = matches[0]
    line = rows[i]
    before = rows[max(0, i-36):i]
    row_year = re.match(r"^\s*((?:19|20)\d{2})\s{2,}", line)
    if row_year:
        if row_year[1] != str(op.year):
            raise ValueError("布局行年份不符")
        values = list(VALUE.finditer(line, row_year.end()))
        header = next((r for r in reversed(before) if re.match(r"^\s*Year\s{2,}", r, re.I)), "")
        hit = list(re.finditer(re.escape(op.row_label.strip()), header, re.I))
        if len(hit) != 1:
            raise ValueError("布局指标表头不唯一")
        # 金额按右侧对齐，允许一个字宽的排版偏移。
        selected = [v for v in values if hit[0].start()-1 <= v.end()-1 <= hit[0].end()+1]
    else:
        values = list(VALUE.finditer(line))
        if not values or line[:values[0].start()].strip().rstrip("$ ").strip().casefold() != op.row_label.strip().casefold():
            raise ValueError("布局指标行名不符")
        headers = []
        for r in reversed(before):
            years = list(YEAR.finditer(r))
            if len(years) >= 2 and all(re.fullmatch(r"[\s$]*", r[x.end():y.start()]) for x,y in zip(years, years[1:])):
                headers = years
                break
        if len(headers) != len(values) or len({h[0] for h in headers}) != len(headers):
            raise ValueError("布局表头列数不符")
        selected = []
        for n,(h,v) in enumerate(zip(headers,values)):
            centers = [(x.start()+x.end())/2 for x in headers]
            pos = (v.start()+v.end())/2
            if (n and pos <= (centers[n-1]+centers[n])/2) or (n+1<len(centers) and pos >= (centers[n]+centers[n+1])/2):
                raise ValueError("布局列位置不符")
            if h[0] == str(op.year):
                selected.append(v)
    wanted = op.number + ("%" if op.kind == "percentage" else "")
    if len(selected) != 1 or selected[0][0] != wanted:
        raise ValueError("数值未落在指定行列")
    # 只把已证实的单元格规范成既有验证器可读的单列表，保留原文中的币种和单位线索。
    table = (f"<table><tr><th>指标</th><th>{op.year}</th></tr>"
             f"<tr><td>{escape(op.row_label)}</td><td>{wanted}</td></tr></table>")
    context = "\n".join(r for r in rows if re.search(r"millions?|thousands?|billions?|dollars?|USD|EUR|GBP|[$€£]|Q[1-4]", r, re.I))
    canonical = table + "\n" + context
    shown = [{"number": n, "text": s} for n,s in enumerate(evidence_lines(canonical),1)]
    return verify_operand(op.model_copy(update={"line_number":2}), {"content":canonical}, shown)


def verify(op, chunks):
    text = chunks[op.chunk_id]["content"]
    lines = evidence_lines(text)
    shown = [{"number": n, "text": s} for n,s in enumerate(lines,1)]
    if "<table" not in text.lower() and "|" not in op.quote and re.search(r"\s{3,}", op.quote):
        return layout_cell(op, text)
    if op.line_number is None and ("<table" in text.lower() or "|" in op.quote):
        matches = [i for i,s in enumerate(lines,1) if s == " ".join(op.quote.split())]
        if len(matches) == 1:
            op = op.model_copy(update={"line_number": matches[0]})
    return verify_operand(op, {"content":text}, shown)
