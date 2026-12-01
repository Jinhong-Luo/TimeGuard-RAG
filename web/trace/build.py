"""从同一批 FinanceBench 记录构建财报问答和逐题回放两个离线页面。

构建器读取同目录的 data.json 和项目中的 data/financebench/gold.jsonl。
可直接打开的页面生成在 web/，分文件的开发版生成在 web/trace/dist/。
"""
import datetime
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
HERE = Path(__file__).resolve().parent
WEB = HERE.parent
ASK = WEB / "ask"
ROOT = WEB.parent
GOLD = os.environ.get("FINANCEBENCH_GOLD") or os.path.join(ROOT, "data", "financebench", "gold.jsonl")
OUT_SINGLE = os.path.join(HERE, "..", "TimeGuard-RAG-逐题回放.html")
DIST = os.path.join(HERE, "dist")


def sha256(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def load():
    data = json.load(open(os.path.join(HERE, "data.json"), encoding="utf-8"))
    dataset = {}
    for line in open(GOLD, encoding="utf-8"):
        if not line.strip():
            continue
        g = json.loads(line)
        # FinanceBench 的 evidence_page_num 从 0 开始(已用内容重叠度对照索引片段核实),页面按 PDF 页号显示,所以加 1。
        dataset[g["id"]] = {
            "company": g.get("company"), "doc": g.get("doc_name"), "answer": g.get("answer"),
            "type": g.get("question_type"), "reasoning": g.get("question_reasoning"),
            "evidence": [{"doc": e.get("doc_name") or g.get("doc_name"), "page": e.get("evidence_page_num"), "text": e.get("evidence_text")}
                         for e in g.get("evidence") or []],
        }
    missing = [q for q in data["questions"] if q not in dataset]
    extra = [q for q in dataset if q not in data["questions"]]
    if missing or extra:
        raise SystemExit(f"题库和运行记录对不上:运行里有、题库里没有 {missing[:3]};题库里有、运行里没有 {extra[:3]}")
    data["dataset"] = dataset
    # 构建信息只写进页面,不回写 data.json:数据文件保持导出时的原样,它的指纹才稳定、可用来核对。
    data["meta"]["build"] = {
        "gold_sha256": sha256(GOLD), "data_sha256": sha256(os.path.join(HERE, "data.json")),
        "gold_file": "data/financebench/gold.jsonl", "built_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
    }
    return data


def main():
    data = load()
    source = Path(os.environ.get("TIMEGUARD_FIVE62_DISPLAY", Path(HERE, "five62-display.json")))
    latest = json.loads(source.read_text(encoding="utf-8-sig")) if source.exists() else {}
    if latest:
        if set(latest) != set(data["questions"]):
            raise ValueError("6.2 展示数据和历史题号不一致")
        for ident, entry in latest.items():
            if set(entry["arms"]) != set("RABCD"):
                raise ValueError("本题五组不全：" + ident)
            data["questions"][ident]["five62"] = entry["arms"]
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tpl = open(os.path.join(HERE, "index.html"), encoding="utf-8").read()
    css = open(os.path.join(HERE, "style.css"), encoding="utf-8").read()
    shared = (WEB / "shared" / "markdown.js").read_text(encoding="utf-8") + "\n"
    app = shared + Path(HERE, "app.js").read_text(encoding="utf-8")
    for marker in ("<!--STYLE-->", "<!--DATA-->", "<!--APP-->"):
        if tpl.count(marker) != 1:
            raise SystemExit(f"模板里应当恰好有一个 {marker}")

    single = (tpl.replace("<!--STYLE-->", "<style>" + css + "</style>")
                 .replace("<!--DATA-->", '<script type="application/json" id="trace-data">' + payload + "</script>")
                 .replace("<!--APP-->", "<script>" + app + "</script>"))
    with open(OUT_SINGLE, "w", encoding="utf-8", newline="\n") as f:
        f.write(single)

    os.makedirs(DIST, exist_ok=True)
    Path(DIST, "benchmark.html").write_bytes(Path(HERE, "..", "benchmark.html").read_bytes())
    dev = (tpl.replace("TimeGuard-RAG-财报问答.html", "ask.html").replace("<!--STYLE-->", '<link rel="stylesheet" href="style.css">')
              .replace("<!--DATA-->", '<script src="data.js"></script>')
              .replace("<!--APP-->", '<script src="app.js"></script>'))
    with open(os.path.join(DIST, "index.html"), "w", encoding="utf-8", newline="\n") as f:
        f.write(dev)
    with open(os.path.join(DIST, "style.css"), "w", encoding="utf-8", newline="\n") as f:
        f.write(css)
    with open(os.path.join(DIST, "app.js"), "w", encoding="utf-8", newline="\n") as f:
        f.write(app)
    with open(os.path.join(DIST, "data.js"), "w", encoding="utf-8", newline="\n") as f:
        f.write("window.TRACE_DATA=" + payload + ";")

    # 用户页面仅嵌入增强版回答及其实际引用编号，不嵌入参考答案或评测轨迹。
    public = []
    for ident, q in data["questions"].items():
        if ident in latest:
            entry = latest[ident]
            public.append(dict(id=ident, q=q["q"], company=data["dataset"][ident]["company"],
                               answer=entry["answer"], sources=entry["sources"], latest=entry["arms"]["D"]))
            continue
        arm = q["arms"]["A1"]
        numbers = {int(n) for n in re.findall(r"\[(?:ID:)?([0-9]+)\]", arm["answer"] or "")}
        sources = {}
        for b in arm["blocks"]:
            if b["n"] not in numbers:
                continue
            text = b.get("received_text")
            if text:
                notice = "本次回答收到的财报摘录。"
                if b.get("check") not in ("intact", "verbatim_excerpt", "native_table_view"):
                    notice += "冻结记录未确认它与索引原文的对应关系。"
            else:
                notice = "此编号的完整实收摘录无法从本次记录确认。"
            sources[b["n"]] = dict(doc=b["doc"] or "未知报告", pages=b["pages"] or [], notice=notice, text=text or "")
        public.append(dict(id=ident, q=q["q"], company=data["dataset"][ident]["company"],
                           answer=arm["answer"], sources=sources))
    ask_json = json.dumps(public, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    ask = ((ASK / "index.html").read_text(encoding="utf-8")
           .replace("<!--STYLE-->", "<style>" + (ASK / "style.css").read_text(encoding="utf-8") + "</style>")
           .replace("<!--APP-->", "<script>" + shared + (ASK / "app.js").read_text(encoding="utf-8") + "</script>")
           .replace("<!--DATA-->", '<script id="ask-data" type="application/json">' + ask_json + "</script>"))
    Path(HERE, "..", "TimeGuard-RAG-财报问答.html").write_text(ask, encoding="utf-8")
    Path(DIST, "ask.html").write_text(ask.replace('href="TimeGuard-RAG-逐题回放.html"', 'href="index.html"'), encoding="utf-8")

    def joint(arm):
        x, y = arm["judge"].get("answer_correct"), arm["judge"].get("citation_support")
        if x is False or y is False:
            return "fail"
        return "pass" if (x is True and y is True) else "unknown"

    qs = data["questions"]
    print(f"题目 {len(qs)} 道 | 有正文的片段 {len(data['chunks'])} 块 | 运行 {data['meta']['run']} | 导出于 {data['meta']['exported_at']}")
    for arm in ("A0", "A1"):
        c = {"pass": 0, "fail": 0, "unknown": 0}
        for q in qs.values():
            c[joint(q["arms"][arm])] += 1
        print(f"  {arm}: 答对且引用支持 {c['pass']} | 未达标 {c['fail']} | 无法判断 {c['unknown']}")
    print(f"单文件 {os.path.getsize(OUT_SINGLE) / 1e6:.2f} MB -> {os.path.normpath(OUT_SINGLE)}")
    print(f"开发版 -> {DIST}")
    print(f"数据指纹 {data['meta']['build']['data_sha256'][:16]}… | 题库指纹 {data['meta']['build']['gold_sha256'][:16]}… | 构建于 {data['meta']['build']['built_at']}")


main()
