"""按缺项定位单份允许报告的原文页；页码从一开始计数。"""
import hashlib
import math
from pathlib import Path
import re
import subprocess


def read_pages(root, filename, allowed, terms):
    if filename not in allowed or not terms or not all(isinstance(t, str) for t in terms):
        return []
    root = Path(root).resolve()
    path = (root / filename).resolve()
    if path.parent != root or path.suffix.lower() != ".pdf" or not path.is_file():
        return []
    raw = subprocess.check_output(["pdftotext", "-layout", str(path), "-"], timeout=40)
    pages = raw.decode("utf8").split("\f")
    compact = [" ".join(p.casefold().split()) for p in pages]
    scores = [0.0] * len(pages)
    for term in {t.strip().casefold() for t in terms if len(t.strip()) >= 3}:
        hits = [i for i, text in enumerate(compact) if term in text]
        for i in hits:
            scores[i] += math.log1p(len(pages) / len(hits))
    if not any(scores):
        return []
    first = max(range(len(scores)), key=scores.__getitem__)
    fingerprint = hashlib.sha256(path.read_bytes()).hexdigest()
    return [{"文件": filename, "物理页": i + 1, "文件指纹": fingerprint, "正文": pages[i].strip()}
            for i in range(first, min(first + 2, len(pages))) if compact[i]]
