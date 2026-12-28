"""只从问题和原表生成 FinQA 数值程序。表内序号从 0 开始，首行、首列为标题。"""
from decimal import Decimal, InvalidOperation
import re


def number(raw):
    """保留百分号，负数括号和原始精度，歧义数字不猜测。"""
    s = str(raw).strip().replace("$", "").replace(",", "").replace(" ", "").replace("−", "-")
    if s.startswith("(") and s.endswith(")"):
        s = "-" + s[1:-1]
    return s if re.fullmatch(r"-?(?:\d+(?:\.\d*)?|\.\d+)%?", s) else None


def value(s):
    return Decimal(s.rstrip("%")) / (100 if s.endswith("%") else 1)


def terms(s):
    stop = set("the of a an for as in to on is it at and was by what how much with year years "
               "during ended million millions billion billions total company fiscal".split())
    return {w.rstrip("s") for w in re.findall(r"[a-z]+|\d{4}", s.lower()) if w not in stop}


def cells(table):
    if not table:
        return []
    return [[i, j, token] for i, row in enumerate(table[1:], 1)
            for j, s in enumerate(row[1:len(table[0])], 1) if (token := number(s))]


def label(t, cell):
    return (t[cell[0]][0] + " " + t[0][cell[1]]).lower()


def year(s):
    found = re.findall(r"(?:19|20)\d\d", s)
    return int(found[-1]) if found else 0


def intent(q):
    if re.search(r"(average|mean)", q) and " per " not in q:
        return "mean"
    if re.search(r"return|growth|increase|decreas|change|grew|declin|differ|reduction|gain|loss from", q):
        if re.search(r"percent|rate|%|growth|return|proport|fraction", q) and "percentage point" not in q:
            return "change"
        return "subtract"
    if re.search(r"percent|ratio|fraction|proportion|share|portion| per |%|times", q):
        return "divide"
    if re.search(r"sum|combined|total|together", q):
        return "add"
    return "subtract"


def select(q, table, mode, op):
    options = cells(table)
    if len(options) < 2 or mode == "order":
        return options[:2]
    years = sorted(set(map(int, re.findall(r"(?:19|20)\d\d", q))))
    keys = terms(q)
    split = re.split(r"\b(?:to|per|divided by|represented by|attributable to|from)\b", q, maxsplit=1)
    labels = [terms(label(table, c)) for c in options]

    def score(k):
        shared = keys & labels[k]
        return 3 * len(shared) - .28 * len(labels[k] - keys) + (
            1.8 if year(label(table, options[k])) in years else 0)

    best = max(range(len(options)), key=score)
    first = options[best]
    period = op in ("change", "subtract", "mean") and (len(years) >= 2 or not years or
              bool(re.search("return|increase|decreas|growth|change|grew|declin|prior", q)))
    if period:
        axis = 0 if year(table[0][first[1]]) else 1
        dated = [c for c in options if c[axis] == first[axis] and year(label(table, c))]
        if len({year(label(table, c)) for c in dated}) >= 2:
            dated.sort(key=lambda c: year(label(table, c)))
            match = [c for c in dated if year(label(table, c)) in years]
            end = match[-1] if match else dated[-1]
            earlier = [c for c in dated if year(label(table, c)) < year(label(table, end))]
            if earlier:
                start = match[0] if len(match) > 1 else earlier[0 if "return" in q else -1]
                if year(label(table, start)) < year(label(table, end)):
                    return [end, start]

    def complement(k):
        c = options[k]
        aligned = int(c[0] == first[0] or c[1] == first[1])
        return score(k) + 2.7 * len((labels[k] - labels[best]) & keys) + 2.2 * aligned

    other = max((k for k in range(len(options)) if k != best), key=complement)
    second = options[other]
    if op == "divide":
        if len(split) == 2:
            balance = terms(split[0]) - terms(split[1])
            if len(labels[other] & balance) > len(labels[best] & balance):
                return [second, first]
        if abs(value(first[2])) > abs(value(second[2])) and " per " not in q and "ratio" not in q:
            return [second, first]
    return [first, second]


def propose(question, table, mode):
    if mode not in ("order", "header"):
        raise ValueError("未知取数策略")
    q = question.lower()
    op = intent(q)
    selected = select(q, table, mode, op)
    if len(selected) < 2:
        return {"refs": [], "op": "short", "predicted": ["skip(", "0", "0", ")", "EOF"]}
    a, b = (c[2] for c in selected)
    initial = {"change": "subtract", "mean": "add"}.get(op, op)
    prog = [initial + "(", a, b, ")"]
    if op in ("change", "mean"):
        prog += ["divide(", "#0", b if op == "change" else "const_2", ")"]
    return {"refs": selected, "op": op, "predicted": prog + ["EOF"]}


def check(table, plan, strict):
    """弱检查只要求程序里的数出现在表中，强检查要求每个取数坐标都绑定数值。"""
    if plan["op"] == "short":
        return False
    args = plan["predicted"][1:3]
    if not strict:
        pool = {value(cell[2]) for cell in cells(table)}
        return all(value(x) in pool for x in args)
    if len(plan["refs"]) != 2:
        return False
    try:
        for (i, j, literal), arg in zip(plan["refs"], args):
            if not (0 < i < len(table) and 0 < j < len(table[i])):
                return False
            actual = number(table[i][j])
            if not actual or value(actual) != value(literal) or value(actual) != value(arg):
                return False
    except (TypeError, ValueError, InvalidOperation):
        return False
    return True


def rerender(x):
    normalized = format(Decimal(x.rstrip("%")), "f")
    return normalized + ("0" if "." in normalized else ".0") + ("%" if x.endswith("%") else "")


def column_fault(table, refs):
    for k, (i, j, literal) in enumerate(refs):
        for r, c, token in cells(table):
            if r == i and c != j and value(token) != value(literal):
                return k, c
    return None


def variants(table, plan):
    swap = column_fault(table, plan["refs"])
    if not swap:
        return {}
    k, c = swap
    refs = [x[:] for x in plan["refs"]]
    refs[k][1] = c
    return {"original": plan, "column": dict(plan, refs=refs), "missing": dict(plan, refs=[]),
            "equal": dict(plan, refs=[[i, j, rerender(v)] for i, j, v in plan["refs"]])}
