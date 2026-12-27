"""金融短答的结构核验。只看声明、参考口径和预存来源，不能作语义裁判。"""
from dataclasses import dataclass
from decimal import Decimal
import re

from timeguard.common import digest


@dataclass(frozen=True)
class Claim:
    value: str
    period: str
    citations: tuple  # (文件名, 原文) 的序列


@dataclass(frozen=True)
class Target:
    magnitude: Decimal
    amount: Decimal
    dimension: str
    year: int
    filing: str


def fingerprint(doc, body):
    return doc.casefold(), digest(" ".join(body.split()))


# 仅接受完整单值。小数点及千分位按英文财报约定，不猜测逗号小数、区间或多值。
NUMBER = re.compile(
    r"(?P<sign>[-+]?)\s*(?P<usd>USD\s*|\$)?(?P<num>(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)"
    r"(?:\.[0-9]+)?)\s*(?P<unit>[a-z%× ]*)", re.I | re.ASCII)
UNITS = {
    "": ("ratio", 1), "×": ("ratio", 1), "x": ("ratio", 1), "times": ("ratio", 1),
    "%": ("ratio", "0.01"), "percent": ("ratio", "0.01"),
    # 只读取已投影短答的数值。原句中的分母、比较基期仍由语义评审判断。
    "% of revenue": ("ratio", "0.01"), "% year over year": ("ratio", "0.01"),
    "bps": ("ratio", "0.0001"), "basis points": ("ratio", "0.0001"),
    "days": ("time", 24), "hours": ("time", 1),
}
MONEY = {"": 1, "million": 10**6, "mn": 10**6, "billion": 10**9, "bn": 10**9}


def parse(value):
    text = " ".join(value.strip().replace("−", "-").lower().split())
    wrapped = text.startswith("(") and text.endswith(")")
    match = NUMBER.fullmatch(text[1:-1] if wrapped else text)
    if not match or wrapped and match["sign"]:
        return None
    digits = match["num"].replace(",", "")
    if len(digits) > 23:
        return None
    raw = Decimal(digits)
    if wrapped or match["sign"] == "-":
        raw = -raw
    suffix = match["unit"].strip()
    if suffix.endswith(" usd") or suffix == "usd":
        if match["usd"]:
            return None
        unit = ("usd", MONEY.get(suffix[:-3].strip()))
    elif match["usd"]:
        unit = ("usd", MONEY.get(suffix))
    else:
        unit = UNITS.get(suffix)
    if not unit or unit[1] is None:
        return None
    return raw, unit[0], raw * Decimal(unit[1])


def score(claim, target, registry):
    """三个方法共享解析器，按首个未通过项记录原因。待核不并入拒绝。"""
    value = parse(claim.value)
    if value is None:
        return ("review:value",) * 3
    raw, dimension, amount = value
    scalar = "pass" if raw == target.magnitude else "fail:value"
    year = re.fullmatch(r"(?:FY\s*)?([12][0-9]{3})", claim.period.strip(), re.I)
    if dimension != target.dimension:
        rule = "fail:dimension"
    elif amount != target.amount:
        rule = "fail:quantity"
    elif not year:
        rule = "review:period"
    elif int(year[1]) != target.year:
        rule = "fail:period"
    elif not claim.citations or any(not d or not t.strip() for d, t in claim.citations):
        rule = "review:source"
    else:
        expected = target.filing.casefold()
        issuer = expected.rsplit("_", 2)[0]
        names = {d.casefold() for d, _ in claim.citations}
        rule = ("pass" if expected in names and all(d.rsplit("_", 2)[0] == issuer for d in names)
                else "fail:source")
    bound = rule
    if rule == "pass" and any(fingerprint(*c) not in registry for c in claim.citations):
        bound = "fail:binding"
    return scalar, rule, bound
