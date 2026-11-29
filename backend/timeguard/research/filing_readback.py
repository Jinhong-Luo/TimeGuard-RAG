"""在模型指出登记表缺失时，从已选财报封面回读完整的登记范围。"""
from pathlib import Path
import re
import subprocess


def registration_table(answer, evidence, root):
    if not re.search(r"不足|需补充|无法|不能确定|缺少|未提供", answer):
        return None
    if not re.search(r"12\s*\(b\)|证券登记表|注册证券表", answer, re.I):
        return None
    names = {s["文件"] for s in evidence.values()}
    if len(names) != 1:
        return None
    name, = names
    root = Path(root).resolve()
    path = (root / name).resolve()
    if path.parent != root or path.suffix.lower() != ".pdf" or not path.is_file():
        return None
    try:
        raw = subprocess.check_output(["pdftotext", "-layout", "-f", "1", "-l", "3",
                                       str(path), "-"], timeout=20).decode("utf8")
    except (OSError, subprocess.SubprocessError, UnicodeError):
        return None
    pattern = r"(?im)^.*?securities registered pursuant to section 12\(b\).*?$[\s\S]*?^.*?securities registered pursuant to section 12\(g\).*?$"
    matches = list(re.finditer(pattern, raw))
    if len(matches) != 1:
        return None
    m, = matches
    if not all(re.search(term, m[0], re.I) for term in ("title of each class", "trading symbol", "exchange")):
        return None
    first = 1 + raw[:m.start()].count("\f")
    return {"标题": "封面证券登记表及下一节标题", "文件": name,
            "物理页": list(range(first, first + m[0].count("\f") + 1)), "正文": m[0].strip()}
