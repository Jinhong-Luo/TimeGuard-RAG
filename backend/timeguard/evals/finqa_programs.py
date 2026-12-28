"""FinQA 无金标程序基线及评分分歧分流。只把问题、表格和可见文本交给生成端。"""
import re


def words(text):
    return set(re.findall(r"[a-z]{3,}", text.lower())) - {
        "and", "the", "what", "for", "with", "from", "that", "was", "were", "this", "how", "much"}


def number(cell):
    raw = cell.strip().replace(",", "").replace("$", "").strip()
    raw = re.sub(r"^\(\s*(.+?)\s*\)$", r"-\1", raw)
    raw = raw.replace(" ", "")
    if re.fullmatch(r"-?\d+(?:\.\d+)?%?", raw):
        return raw
    return None


def program(question, table, text, ranked):
    """同题生成两种候选。只按文本重叠、年份和运算触发词选择，未训练模型。"""
    if not table:
        return ["EOF"]
    q = question.lower()
    header = table[0]
    pairs = []
    for index, row in enumerate(table[1:]):
        if not row:
            continue
        cells = [(i, number(s)) for i, s in enumerate(row[1:], start=1) if number(s)]
        if len(cells) >= 2:
            w = words(row[0])
            hits = len(w & words(q)) / max(1, len(w)) if ranked else 0
            pairs.append((-hits, index, row[0], cells))
    if not pairs:
        fallback = re.findall(r"(?<!\w)-?\d[\d,]*(?:\.\d+)?%?", " ".join(text))
        values = [number(v) for v in fallback if number(v) and not re.fullmatch(r"(?:19|20)\d\d", v)]
        if len(values) < 2:
            return ["EOF"]
        label, cells = "", list(enumerate(values[:2]))
    else:
        _, _, label, cells = min(pairs)
    current, prior = cells[0][1], cells[1][1]
    if ranked and pairs:
        requested = set(re.findall(r"\b(?:19|20)\d\d\b", q))
        dated = []
        for col, num in cells:
            years = re.findall(r"(?:19|20)\d\d", header[col]) if col < len(header) else []
            if years:
                dated.append((years[-1], num))
        selected = sorted((x for x in dated if not requested or x[0] in requested), reverse=True)
        if len(selected) >= 2:
            current, prior = selected[0][1], selected[1][1]
        if re.search(r"\b(average|mean)\b", q) and label and len(requested) in (0, len(cells)):
            return ["table_average(", label, "none", ")", "EOF"]
    if ranked and re.search(r"\b(is|did|was|were)\b", q.split(" ")[0]):
        return ["greater(", current, prior, ")", "EOF"]
    if ranked and re.search(r"decreas|declin|reduc|drop|lower", q):
        first, second = prior, current
    else:
        first, second = current, prior
    result = ["subtract(", first, second, ")"]
    if ranked and re.search(r"percent|%|growth rate", q) and not re.search(r"percentage point", q):
        result += ["divide(", "#0", prior, ")"]
    elif ranked and not re.search(r"chang|increas|decreas|differ|grew|declin", q):
        if re.search(r"ratio|divided", q):
            result = ["divide(", current, prior, ")"]
        elif re.search(r"sum|combined", q):
            result = ["add(", current, prior, ")"]
    return result + ["EOF"]


def canonical(tokens):
    """展开步骤依赖，只允许加法和乘法两侧互换。常量、数值原文和表行分别保留。"""
    if not tokens or tokens[-1] != "EOF" or len(tokens) < 5 or (len(tokens) - 1) % 4:
        raise ValueError("缺少完整计算步骤")
    prior = []

    def arg(token):
        if not token.startswith("#"):
            return ("literal", token)
        if not token[1:].isdigit() or int(token[1:]) >= len(prior):
            raise ValueError("无效步骤指针")
        return prior[int(token[1:])]

    for i in range(0, len(tokens) - 1, 4):
        op, left, right, end = tokens[i:i + 4]
        if not op.endswith("(") or end != ")":
            raise ValueError("无效程序")
        a, b = arg(left), arg(right)
        if op in {"add(", "multiply("} and a > b:
            a, b = b, a
        prior.append((op, a, b))
    return prior[-1]


def triage(gold, predicted, executable, hit):
    """不使用上游符号等价标签。无效程序与数值偶合都交给复核。"""
    if not executable:
        return "review_invalid"
    if not hit:
        return "reject"
    try:
        if canonical(gold) == canonical(predicted):
            return "accept"
    except ValueError:
        return "review_invalid"
    return "review_conflict"
