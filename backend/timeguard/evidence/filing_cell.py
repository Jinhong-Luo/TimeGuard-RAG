"""在实收的单张年表内查找操作数。只接受能回指原文的行、列及数值。"""
from dataclasses import dataclass
import re

from timeguard.evidence.operands import Operand, amount
from timeguard.evidence.table_rows import evidence_lines

YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")
NUMBER = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
TOKEN = re.compile(rf"(?:\({NUMBER}\)|[-−]?{NUMBER})(?:[ \t]*%)?|[—–-](?!\d)")
CURRENCY = re.compile(r"\b(?:USD|CAD|AUD|EUR|GBP|CNY|JPY|HKD|CHF)\b|US\$|[€£¥]", re.I)
SCALE = re.compile(r"(?:\b|in)(thousand|million|billion)s?(?=\b|except)", re.I)


@dataclass(frozen=True)
class FilingCell:
    header: int
    row: int
    column: int
    raw: str
    value: str
    layout: str


def _clean(text):
    return " ".join(text.split())


def _label(text):
    return _clean(text.replace("*", "")).casefold()


def _parts(line, html):
    # HTML 转文本保留了首个空单元格，Markdown 左侧竖线只是边界。
    line = line.strip().removesuffix("|")
    if not html:
        line = line.removeprefix("|")
    return [part.strip() for part in line.split("|")]


def _lines(content, op):
    html = "<table" in content.lower()
    if html and (content.lower().count("<table") != 1 or
                 re.search(r"""(?:rowspan|colspan)\s*=\s*['"]?(?:[2-9]|\d{2,})""", content, re.I)):
        raise ValueError("merged_table")
    lines = evidence_lines(content) if html else [s for s in content.splitlines() if s.strip()]
    target = _clean(op.quote)
    rows = [i for i, line in enumerate(lines) if _clean(line) == target] if target else []
    if op.line_number is not None:
        i = op.line_number - 1
        if i >= len(lines) or (target and i not in rows):
            raise ValueError("row_mismatch")
    elif len(rows) == 1:
        i = rows[0]
    else:
        raise ValueError("row_ambiguous" if rows else "row_missing")
    return lines, i, html


def _header(lines, i, pipe, html):
    for j in range(i-1, max(-1, i-41), -1):
        line = lines[j]
        if pipe != ("|" in line):
            break
        if pipe:
            cells = _parts(line, html)
            years = [(k, m[1]) for k, item in enumerate(cells)
                     if (m := re.fullmatch(r"(?:FY\s*)?((?:19|20)\d{2})", _label(item), re.I))]
            if len(years) >= 2:
                return j, years
        else:
            hits = list(YEAR.finditer(line))
            if len(hits) >= 2 and all(b.start()-a.end() >= 2 for a, b in zip(hits, hits[1:])):
                # 两年之间只容许空格或日期，不将普通财务数据当作年份表头。
                gap = r"\s*(?:[A-Za-z]{3,9}\s+\d{1,2},\s*)?"
                if all(re.fullmatch(gap, line[a.end():b.start()]) for a, b in zip(hits, hits[1:])):
                    return j, [((m.start()+m.end())/2, m[0]) for m in hits]
        if YEAR.search(line) or re.search(r"\b(?:quarter|months ended|year ended|years ended)\b", line, re.I):
            break
    raise ValueError("header_missing")


def _pipe_value(line, header, years, n, op, html):
    cells, headings = _parts(line, html), _parts(header, html)
    if len(cells) != len(headings) or _label(cells[0]) != _label(op.row_label):
        raise ValueError("row_shape")
    values = []
    for k, (left, _) in enumerate(years):
        right = years[k+1][0] if k+1 < len(years) else len(cells)
        segment = [x for x in cells[left:right] if x not in {"", "$", "€", "£"}]
        if left == 0 or any(headings[left+1:right]) or len(segment) != 1:
            raise ValueError("column_ambiguous")
        values.append(segment[0].lstrip("$€£ ").strip())
    return values[n]


def _layout_value(line, years, n, op):
    label = re.match(r"^\s*" + r"\s+".join(map(re.escape, op.row_label.split())) + r"(?=\s{2,})", line, re.I)
    if not label:
        raise ValueError("label_mismatch")
    values = list(TOKEN.finditer(line, label.end()))
    tail = TOKEN.sub("", line[label.end():])
    if len(values) != len(years) or re.sub(r"[\s$€£]", "", tail):
        raise ValueError("column_count")
    centers = [x for x, _ in years]
    for k, token in enumerate(values):
        x = token.start()+len(token[0].strip())/2
        if ((k and x <= (centers[k-1]+centers[k])/2) or
                (k+1 < len(centers) and x >= (centers[k]+centers[k+1])/2)):
            raise ValueError("column_offset")
    return values[n][0].strip()


def _check_context(lines, j, i, op):
    # 不在整份财报里跨表借单位。单位须位于相邻表头或其下方的说明行。
    top = "\n".join(lines[max(0, j-4):min(i, j+3)])
    region = "\n".join(lines[max(0, j-4):i+1])
    if op.period != "FY" or re.search(r"quarter|(?:three|six|nine|\d+) months ended|\bQ[1-4]\b", region, re.I):
        raise ValueError("period_ambiguous")
    if op.kind == "percentage":
        if op.scale != "ones":
            raise ValueError("scale_mismatch")
        return
    if re.search(r"per share|shares outstanding|earnings per|^(basic|diluted)$", op.row_label, re.I):
        raise ValueError("non_monetary")
    scales = {m[1].casefold()+"s" for m in SCALE.finditer(top)}
    if scales != {op.scale}:
        raise ValueError("scale_mismatch")
    units = {m[0].upper() for m in CURRENCY.finditer(region)}
    units = {{"US$": "USD", "€": "EUR", "£": "GBP", "¥": "?"}.get(u, u) for u in units}
    if op.currency == "XXX":
        if units or "$" not in region:
            raise ValueError("currency_ambiguous")
    elif units != {op.currency} or ("$" in region and op.currency not in {"USD", "CAD", "AUD", "HKD"}):
        raise ValueError("currency_mismatch")


def locate_cell(op: Operand, content: str, *, equivalent=True) -> FilingCell:
    """等值只放宽数值写法。年份、单位、行名和完整单元格须独立成立。"""
    if not op.row_label.strip():
        raise ValueError("label_missing")
    lines, i, html = _lines(content, op)
    pipe = "|" in lines[i]
    j, years = _header(lines, i, pipe, html)
    labels = [year for _, year in years]
    if len(set(labels)) != len(labels) or str(op.year) not in labels:
        raise ValueError("year_mismatch")
    n = labels.index(str(op.year))
    raw = (_pipe_value(lines[i], lines[j], years, n, op, html) if pipe
           else _layout_value(lines[i], years, n, op))
    if not TOKEN.fullmatch(raw) or not any(c.isdigit() for c in raw):
        raise ValueError("invalid_cell")
    if raw.endswith("%") != (op.kind == "percentage"):
        raise ValueError("kind_mismatch")
    _check_context(lines, j, i, op)
    printed = raw.removesuffix("%").strip()
    value = amount(op.model_copy(update={"number": printed.replace("−", "-")}))
    if value != amount(op) or (not equivalent and printed != op.number):
        raise ValueError("amount_mismatch")
    return FilingCell(j+1, i+1, n+1, raw, str(value), "pipe" if pipe else "pdf")
