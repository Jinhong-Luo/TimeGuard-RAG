"""在已校对的财报行上执行三个投研模板。每次只读一个公司、一项指标、一个财年。"""
from datetime import date
from decimal import Decimal, localcontext
import re


def key(ticker, metric, fy):
    return f"{ticker}/{metric}/{fy}"


def lookup(rows, ticker, metric, fy, as_of, backfill):
    cutoff = date.fromisoformat(as_of)
    visible = [r for r in rows if r["ticker"] == ticker and r["filed"]
               and date.fromisoformat(r["filed"]) <= cutoff]
    visible.sort(key=lambda r: r["filed"], reverse=True)
    visits = []
    for doc in dict.fromkeys(r["doc"] for r in visible):
        visits.append(doc)
        hits = [r for r in visible if r["doc"] == doc and r["metric"] == metric
                and int(r["fy"]) == fy]
        if len(hits) > 1:
            raise ValueError("报表内指标不唯一")
        if hits:
            return visits, hits[0]
        if not backfill:
            break
    return visits, None


def verifies(rows, query, as_of, ref, strict=True):
    if not ref:
        return False
    if not strict:
        return any(Decimal(row["value"]) == Decimal(ref["value"]) for row in rows)
    ticker, metric, fy = query.split("/")
    _, expected = lookup(rows, ticker, metric, int(fy), as_of, True)
    return bool(expected and expected.keys() == ref.keys() and
                all(ref[k] == expected[k] for k in expected if k != "value") and
                Decimal(ref["value"]) == Decimal(expected["value"]))


def requirements(question):
    tickers = re.findall(r"(?:NASDAQ|NYSE):\s*([A-Z]+)\b", question)
    years = sorted({int(x) for x in re.findall(r"20\d\d", question)})
    text = question.lower()
    if "revenue cagr" in text and len(years) == len(tickers) == 2:
        return "growth", tickers, years, [(t, "revenue", y) for t in tickers for y in years]
    if "ebitdar" in text and len(years) == 2 and len(tickers) == 1:
        span = list(range(years[0], years[1]+1))
        metrics = ("adjusted_ebitda", "glpi_principal", "glpi_interest", "vici_principal", "vici_interest")
        return "lease", tickers, span, [(tickers[0], m, y) for y in span for m in metrics]
    if "inventory" in text and len(tickers) == 2 and len(years) == 1:
        y = years[0]
        return "turnover", tickers, years, [(t, m, fy) for t in tickers for m, fy in
                                             (("weeks", y), ("inventory", y-1),
                                              ("inventory", y), ("cost_of_sales", y))]
    raise ValueError("不支持的问题模板")


def calculate(kind, tickers, years, values):
    """金额统一到百万美元。比率使用小数，基点与周转天数单列。"""
    result = {}
    if kind == "lease":
        amounts = []
        for y in years:
            amount = sum(v for k, v in values.items() if k.endswith("/" + str(y)))
            result[f"ebitdar_{y}"] = amount
            if amounts:
                result[f"yoy_{y}"] = amount / amounts[-1] - 1
            amounts.append(amount)
        result["cagr"] = (amounts[-1] / amounts[0]) ** (Decimal(1) / (len(years)-1)) - 1
    elif kind == "growth":
        for t in tickers:
            first, last = [values[key(t, "revenue", y)] for y in years]
            result[t] = (last / first) ** (Decimal(1) / (years[-1] - years[0])) - 1
        result["higher"] = max(tickers, key=result.get)
        result["bp"] = abs(result[tickers[0]] - result[tickers[1]]) * 10000
    else:
        y = years[0]
        for t in tickers:
            average = (values[key(t, "inventory", y-1)] + values[key(t, "inventory", y)]) / 2
            days = values[key(t, "weeks", y)] * 7
            result[t + "_days"] = days
            result[t + "_avg"] = average
            result[t + "_dio"] = average * days / values[key(t, "cost_of_sales", y)]
        result["faster"] = min(tickers, key=lambda t: result[t + "_dio"])
        result["gap"] = abs(result[tickers[0] + "_dio"] - result[tickers[1] + "_dio"])
    return {k: str(v) for k, v in result.items()}


def research(question, rows, as_of, backfill):
    kind, tickers, years, needs = requirements(question)
    calls, values = [], {}
    for t, m, y in needs:
        visits, ref = lookup(rows, t, m, y, as_of, backfill)
        query = key(t, m, y)
        calls.append({"query": query, "visited": visits, "source": ref})
        if ref is None:
            continue
        if not verifies(rows, query, as_of, ref):
            raise ValueError("引文与查询条件不符")
        unit = ref["unit"]
        if unit not in (("week",) if m == "weeks" else ("USD_m", "USD_k")):
            raise ValueError("未支持的单位")
        values[query] = Decimal(ref["value"]) / (1000 if unit == "USD_k" else 1)
    result = {}
    status = "missing"
    if len(values) == len(needs):
        try:
            with localcontext() as ctx:
                ctx.prec = 28
                result = calculate(kind, tickers, years, values)
            status = "ok"
        except ArithmeticError:
            status = "arithmetic"
    return {"as_of": as_of, "kind": kind, "calls": calls, "result": result, "status": status}


def distortions(trace, rows):
    """只改一处声明，保留数值和可追溯的原件，未更动别的运行。"""
    call = trace["calls"][0]
    ref = call["source"]
    other = next(r["ticker"] for r in rows if r["ticker"] != ref["ticker"])
    new_value = ref["value"] + ("0" if "." in ref["value"] else ".0")
    return {"original": ref, "equal": dict(ref, value=new_value),
            "future": dict(ref, filed="2099-01-01"), "issuer": dict(ref, ticker=other),
            "unit": dict(ref, unit="USD_m" if ref["unit"] != "USD_m" else "USD_k")}
