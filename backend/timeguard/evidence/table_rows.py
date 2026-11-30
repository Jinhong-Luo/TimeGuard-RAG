"""从财报片段提取有顺序的原文行，生成模型可见的行号与文本。"""
from html.parser import HTMLParser


class TableText(HTMLParser):
    """按原顺序保留表题、行和单元格，包括空列。"""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("tr", "caption", "br"):
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in ("td", "th"):
            self.parts.append(" | ")
        elif tag in ("tr", "caption"):
            self.parts.append("\n")

    def handle_data(self, data):
        self.parts.append(data)


def evidence_lines(content):
    if "<table" in content.lower():
        parser = TableText()
        parser.feed(content)
        parser.close()
        content = "".join(parser.parts)
    return [" ".join(line.split()) for line in content.splitlines() if line.strip()]


def present_evidence(chunks):
    budget = 18000
    result = []
    for chunk in chunks:
        available = min(4000, budget)
        shown = []
        for i, line in enumerate(evidence_lines(chunk["content"]), 1):
            if available <= 0:
                break
            fragment = line[:available]
            shown.append({"number": i, "text": fragment})
            available -= len(fragment) + 1
            budget -= len(fragment) + 1
        if shown:
            result.append({**chunk, "visible_lines": shown})
    return result
