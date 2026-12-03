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


def load_showcase():
    reports = ROOT / "reports" / "FinanceBench"
    frozen = reports / "6.2五组"
    rows = {}
    for line in (frozen / "典型题复核.md").read_text(encoding="utf-8-sig").splitlines():
        match = re.fullmatch(r"\|\s*(\d{5})\s*·([^|]+)\|([^|]+)\|([^|]+)\|\s*", line)
        if match:
            ident, title, comparison, note = (value.strip() for value in match.groups())
            rows["financebench_id_" + ident] = dict(title=title, comparison=comparison, note=note)
    if len(rows) != 9:
        raise ValueError("典型题复核表格式或行数有变")
    def read(path):
        return json.loads(path.read_text(encoding="utf-8-sig"))
    return dict(summary=read(frozen / "summary.json"), spotlights=rows,
                checks=read(reports / "financebench-checks-20261125-v2.json")), read(ROOT / "configs/filing_dates.json")

def main():
    data = load()
    bench, filing_dates = load_showcase()
    inc_path = HERE / "increment-results.json"
    if inc_path.exists():
        increment = json.loads(inc_path.read_text(encoding="utf-8"))
        if set(increment["公开题"]) != set(data["questions"]) or any(
            set(arms) != set("RABCDE") for arms in increment["公开题"].values()
        ):
            raise ValueError("增量公开题与冻结的六组题号不一致")
        if len(increment["时点题"]) != 30 or any(
            set(row["配置"]) != set("RABCDE") | {"D-no-asof"} for row in increment["时点题"].values()
        ):
            raise ValueError("时点实验位置不完整")
        bench["increment"] = increment
    data["spotlights"] = bench["spotlights"]
    source = Path(os.environ.get("TIMEGUARD_FIVE62_DISPLAY", Path(HERE, "five62-display.json")))
    latest = json.loads(source.read_text(encoding="utf-8-sig"))
    if set(latest) != set(data["questions"]):
        raise ValueError("6.2 展示数据和历史题号不一致")
    for ident, entry in latest.items():
        if set(entry["arms"]) != set("RABCD"):
            raise ValueError("本题五组不全：" + ident)
        data["questions"][ident]["five62"] = entry["arms"]
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    tpl = open(os.path.join(HERE, "index.html"), encoding="utf-8").read()
    css = open(os.path.join(HERE, "style.css"), encoding="utf-8").read()
    css = (WEB / "shared/theme.css").read_text(encoding="utf-8") + "\n" + css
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
    dev = (tpl.replace("TimeGuard-RAG-面试展示台.html", "showcase.html").replace("TimeGuard-RAG-财报问答.html", "ask.html").replace("<!--STYLE-->", '<link rel="stylesheet" href="style.css">')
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
    public = [
        dict(id=ident, q=data["questions"][ident]["q"], company=data["dataset"][ident]["company"],
             answer=entry["answer"], sources=entry["sources"], latest=entry["arms"]["D"])
        for ident, entry in latest.items()
    ]
    calculation = json.loads((ROOT / "reports/r1-final.json").read_text(encoding="utf-8"))["app_check"]
    http_trial_path = ROOT / "reports/agentic-app-http-20261111.json"
    http_trial = json.loads(http_trial_path.read_text(encoding="utf-8")) if http_trial_path.exists() else None
    bench["calculation"] = dict(
        answer=calculation["answers"][-1],
        states=calculation.get("states", []),
        answers=calculation.get("answers", []),
        usage=calculation.get("usage", []),
        same_request_replay=calculation.get("same_request_replay", True),
        check=calculation["business_check"],
        http_trial=http_trial,
    )
    bench["index"] = json.loads((ROOT / "reports/index_freeze.json").read_text(encoding="utf-8"))
    bench["splits"] = {ident: q["split"] for ident, q in data["questions"].items()}
    positions = json.loads((ROOT / "reports/FinanceBench/6.2五组/positions.json").read_text(encoding="utf-8"))
    bench["pilots"] = sorted({row["id"] for row in positions if row["pilot"]})
    bench["replays"] = {}
    for ident in bench["spotlights"]:
        stages = {}
        for key, arm in data["questions"][ident]["arms"].items():
            stages[key] = {"范围": arm.get("plan"), "检索与调用": arm.get("timeline"),
                           "增强": arm.get("enh"), "证据送达": [
                               {"编号": block["n"], "报告": block["doc"], "物理页": block["pages"],
                                "完整送达": block["delivered"]} for block in arm["blocks"]],
                           "回答": arm["answer"], "引用映射": (arm.get("judge") or {}).get("mapping")}
        bench["replays"][ident] = stages
    bench["budget"] = data["meta"]["budget"]
    bench["arms"] = {ident: entry["arms"] for ident, entry in latest.items()}
    showcase = WEB / "showcase"
    template = (showcase / "index.html").read_text(encoding="utf-8")
    theme = (WEB / "shared/theme.css").read_text(encoding="utf-8")
    scripts = [WEB / "shared" / name for name in ("markdown.js", "charts.js", "scenarios.js")]
    scripts.extend([ASK / "app.js", showcase / "app.js"])
    def embed(name, value):
        encoded = json.dumps(value, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
        return f'<script id="{name}" type="application/json">{encoded}</script>'
    shell = (template.replace("<!--STYLE-->", "<style>" + theme + (showcase / "style.css").read_text(encoding="utf-8") + "</style>")
             .replace("<!--APP-->", "<script>" + "\n".join(p.read_text(encoding="utf-8") for p in scripts) + "</script>")
             .replace("<!--DATA-->", embed("bench-data", bench) + embed("ask-data", public) + embed("filing-dates", filing_dates)))
    for directory, name, tab in [(WEB,"TimeGuard-RAG-面试展示台.html","arch"),(WEB,"TimeGuard-RAG-实验导览.html","arch"),
            (WEB,"TimeGuard-RAG-财报问答.html","ask"),(WEB,"benchmark.html","bench"),
            (Path(DIST),"showcase.html","arch"),(Path(DIST),"benchmark.html","bench"),(Path(DIST),"ask.html","ask")]:
        if directory == WEB and name == "benchmark.html":
            target = "TimeGuard-RAG-面试展示台.html"
            landing = ('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>6.2 实验看板</title>'
                       f'<a href="{target}#tab=bench">打开实验看板</a>'
                       f'<script>const route=new URLSearchParams(location.hash.slice(1));route.set("tab","bench");'
                       f'location.replace("{target}#"+route)</script></html>')
            (directory / name).write_text(landing, encoding="utf-8", newline="\n")
            continue
        replay = "index.html" if directory == Path(DIST) else "TimeGuard-RAG-逐题回放.html"
        (directory / name).write_text(shell.replace("<header", f'<body data-tab="{tab}" data-replay="{replay}"><header', 1), encoding="utf-8", newline="\n")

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
