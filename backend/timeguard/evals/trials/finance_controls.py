"""从 five62 的实际 D 组裁判输入取短答。标签来自变换前后的有理数和来源关系。"""
from dataclasses import dataclass, replace
from decimal import Decimal
from fractions import Fraction
import re

from timeguard.evals.finance_rubric import Claim, Target


@dataclass(frozen=True)
class Anchor:
    ident: str
    split: str
    company: str
    claim: Claim
    target: Target
    unit: str


# 造题按原始财报单位建模，基准分别是百万美元、百分数和天。与判分端分开实现。
SCALE = {"million": 1, "billion": 1000, "%": 1, "ratio": 100, "bps": Fraction(1, 100),
         "days": 1, "hours": Fraction(1, 24)}
CONVERT = {"million": "billion", "billion": "million", "%": "bps", "ratio": "%", "days": "hours"}
PATTERNS = (
    ("million", r"(?:USD |\$)([\d,.]+) million|([\d,.]+) million USD"),
    ("billion", r"(?:USD |\$)([\d,.]+) billion|([\d,.]+) billion USD"),
    ("%", r"([\d,.]+)%(?: year over year| of revenue)?"),
    ("ratio", r"([\d,.]+)(?:×| times)?"),
    ("days", r"([\d,.]+) days"),
    ("bps", r"([\d,.]+) bps"),
    ("hours", r"([\d,.]+) hours"),
)


def measure(text):
    """独立读取本题集的有限表达，拒绝不规范的千分组和混合单位。"""
    minus = text.startswith(("-", "−")) or text.startswith("(") and text.endswith(")")
    unsigned = text[1:-1] if text.startswith("(") and minus else text.lstrip("−+-")
    for unit, pattern in PATTERNS:
        match = re.fullmatch(pattern, unsigned)
        if match:
            word = next(v for v in match.groups() if v)
            if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)?", word):
                return None
            return unit, Fraction(word.replace(",", "")) * (-1 if minus else 1)
    return None


def project(gold, material):
    # 不读取模型对错或引用支持标记。年份为所问指标的终止财年，不代替整个比较区间。
    raw = gold["answer"].strip()
    if not re.fullmatch(r"\$?-?\d+(?:\.\d+)?%?", raw):
        return None, "not_scalar"
    question = gold["question"]
    doc = gold["doc_name"]
    year = re.fullmatch(r".+_(20\d\d)_10K", doc)
    if not year or year[1] not in re.findall(r"FY\s*(20\d\d)", question):
        return None, "scope"
    if raw.startswith("$"):
        units = set(re.findall(r"USD (million|billion)s\b", question))
        if len(units) != 1:
            return None, "scope"
        unit = units.pop()
        dimension, scale = "usd", 10**6 if unit == "million" else 10**9
    elif raw.endswith("%"):
        unit, dimension, scale = "%", "ratio", Decimal("0.01")
    elif re.search("days payable outstanding|cash conversion cycle", question, re.I):
        unit, dimension, scale = "days", "time", 24
    elif "ratio" in question.lower():
        unit, dimension, scale = "ratio", "ratio", 1
    else:
        return None, "scope"
    magnitude = Decimal(raw.strip("$%"))
    if not magnitude:
        return None, "zero"
    opening = material["candidate_answer"][:185]
    match = re.search(r"\*\*([^*\n]+)\*\*", opening)
    if not match or not (reading := measure(match[1])):
        return None, "no_single_headline"
    if year[1] not in re.findall(r"(?<!\d)(20\d\d)(?!\d)", opening):
        return None, "no_year"
    if reading != (unit, Fraction(magnitude)):
        return None, "not_exact"
    context = material["citation_context"]
    refs = tuple((c["document_name"], c["content"]) for c in context["citations"])
    filing = doc + ".pdf"
    if (context["mapping_status"] != "mapped" or filing not in {d for d, _ in refs}
            or any(d.rsplit("_", 2)[0] != doc.rsplit("_", 2)[0] or not t.strip() for d, t in refs)):
        return None, "source_scope"
    target = Target(magnitude, magnitude * scale, dimension, int(year[1]), filing)
    claim = Claim(match[1], "FY" + year[1], refs)
    return Anchor(gold["id"], gold["split"], gold["company"], claim, target, unit), "included"


def render(number, unit):
    number = Decimal(number.numerator) / Decimal(number.denominator)
    text = format(abs(number), "f")
    if unit in ("million", "billion"):
        text = f"USD {text} {unit}"
    elif unit == "%":
        text += "%"
    elif unit != "ratio":
        text += " " + unit
    return ("-" if number < 0 else "") + text


def variants(anchor, donor):
    """对同一短答只改变一个业务条件。合法改写允许引用顺序和空白不同。"""
    source, unit = anchor.claim, anchor.unit
    value = Fraction(anchor.target.magnitude)
    other_unit = CONVERT[unit]
    swapped = donor.claim.citations
    assert donor.company != anchor.company and donor.split == anchor.split
    doc = source.citations[0][0]
    alias = render(abs(value), unit)
    yield "original", source
    yield "equivalent", replace(source, value=render(value * SCALE[unit] / SCALE[other_unit], other_unit))
    yield "format", replace(source, value=f"({alias})" if value < 0 else "+" + alias,
                            period=f"FY {anchor.target.year}",
                            citations=tuple((d, " ".join(t.split())) for d, t in reversed(source.citations)))
    yield "sign", replace(source, value=render(-value, unit))
    yield "scale", replace(source, value=render(value, other_unit))
    yield "number", replace(source, value=render(value * 2, unit))
    yield "period", replace(source, period=f"FY{anchor.target.year - 1}")
    yield "issuer", replace(source, citations=swapped)
    yield "body", replace(source, citations=((doc, swapped[0][1]),) + source.citations[1:])
    yield "no_period", replace(source, period="")
    yield "no_source", replace(source, citations=())


def oracle(anchor, claim):
    """不接收变换名、分数或模型判定。按有理数、年度和原始引文集合标注。"""
    read = measure(claim.value)
    if not read:
        raise ValueError("造题出现未定义表达")
    unit, value = read
    if not claim.period or not claim.citations:
        return "review"
    if unit not in (anchor.unit, CONVERT[anchor.unit]):
        raise ValueError("造题出现跨类单位")
    if value * SCALE[unit] != Fraction(anchor.target.magnitude) * SCALE[anchor.unit]:
        return "fail"
    if claim.period.replace(" ", "") != anchor.claim.period:
        return "fail"

    def evidence(facts):
        return sorted((name, text.split()) for name, text in facts)

    return "pass" if evidence(claim.citations) == evidence(anchor.claim.citations) else "fail"
