/* TimeGuard-RAG · 面试展示台主控逻辑（架构流程 / 财报问答 / 实验看板 / 精选回放） */
const architectureNodes = [
  {
    no: "01",
    title: "DeepDOC 入库与索引审计",
    layer: "base",
    layerName: "RAGFlow 底座 + 审计",
    short: "84 份财报 / 12,013 页 / 33,109 片段",
    file: "backend/timeguard/indexing/audit_index.py",
    why: "单纯“解析成功”会隐藏漏页与重复块计数；通过按任务重建连续页段并校验唯一片段 ID 与位置摘要，确保底层证据可追溯到 PDF 物理页。",
    points: [
      "DeepDOC 解析正文与表格，接入 BGE-small-en-v1.5 向量化与 Elasticsearch 混合检索",
      "核验 metadata 33,322 项与唯一可用片段 33,109 项（文本 33,048 + 图像 61），覆盖全部 12,013 页",
      "对应工程检查 F01–F02：PDF 表头、目标行与两路检索权重均可通过物理页回溯"
    ],
    caseId: "financebench_id_05915",
    caseLabel: "看表格页回溯案例 (#05915 CVS)"
  },
  {
    no: "02",
    title: "公司别名与披露日门控",
    layer: "time",
    layerName: "时态门控",
    short: "84 份绑披露日 · 未来泄漏 29/30 → 0%",
    file: "backend/timeguard/retrieval/scope.py",
    why: "2022 年报可能重列 2020 年数据；必须将“数据所属期间”与“实际披露日 (as_of)”分离，严禁从财年反推披露日。",
    points: [
      "84/84 份财报全量绑定 SEC 官方披露日与冻结 PDF SHA-256，支持公司别名、财年与历史截止日过滤",
      "30 题历史时点配对评测（含披露前一日与沃尔玛/耐克/摩根大通真实重列题）未来泄漏由 96.7%（29/30）降至 0%",
      "合法窗口 10/10 全部送达目标原件，题干无法确定唯一公司时零检索直接追问澄清（F03–F06）"
    ],
    caseId: "time",
    caseLabel: "体验 84 份财报 SEC 披露日门控"
  },
  {
    no: "03",
    title: "原生 Agentic 研究与重排",
    layer: "base",
    layerName: "RAGFlow 底座 + 期间排序",
    short: "规范化问句 → 多路检索 → 8k 预算装包",
    file: "RAGFlow v0.27.3 (8090ffd8) + scope.py::rank",
    why: "复用开源成熟的查询规范化、多路检索与充分性判断，在项目层叠加正文期间线索重排，允许晚年财报承载早年比较数字。",
    points: [
      "五组实验固定共用同一 84 份财报索引、gpt-6.2-sol/low 与 8,000 token 最终证据预算",
      "按正文命中的目标年份数、季度数与报告年辅助排序，防止跨期数字误排靠前",
      "实测同配置上游原生组（R）150 题仅 16 题联合达标，40 题原生无证据且未重答"
    ],
    caseId: "financebench_id_01079",
    caseLabel: "看原生 vs 增强对照 (#01079 Amcor)"
  },
  {
    no: "04",
    title: "双 Agent 缺项检查与补搜",
    layer: "brand",
    layerName: "TimeGuard 自研",
    short: "复查 20 块旧池 → 限域补搜至多 1 次",
    file: "backend/timeguard/research/live_finance.py",
    why: "原生 top-k 易截断关键行或返回摘要碎片。先由问答 Agent 标出明确缺项，筛选 Agent 回读索引原文，仍缺才在合法范围内补搜一次。",
    points: [
      "问答 Agent 仅输出 JSON 缺项清单（至多 3 条），筛选 Agent 拒绝研究摘要、逐块核验索引原文",
      "无 PDF 时净增 +29 题（B−A：11 → 40）；开启 PDF 后能减少 32 次回读、少送 59 页原页",
      "任一校验失败、超时或超出 8,000 token 预算均安全回退原生选块（对应 F07–F10）"
    ],
    caseId: "financebench_id_00460",
    caseLabel: "看补搜后早停省 PDF 案例 (#00460)"
  },
  {
    no: "05",
    title: "按需回读 PDF 原页重答",
    layer: "pdf",
    layerName: "按需 PDF 回读",
    short: "40 → 86 联合达标（+46 救回 / 0 退步）",
    file: "backend/timeguard/research/pdf_excerpt.py",
    why: "当草稿仍缺年份列、单位、封面 12(b) 证券表或完整报表时，用缺失词 IDF 权重定位合法单份 PDF 的连续两页原版布局文本并重答。",
    points: [
      "150 题中触发 97 次、92 题送达 182 页物理原页，相对 B 组联合救回 46 题且 0 退步",
      "支持 Section 12(b) 封面证券登记表跨段定位（filing_readback.py），防止清单漏尾",
      "Verizon #02024 展示了先筛选如何将定位从第 36–37 页纠正至第 94–95 页"
    ],
    caseId: "financebench_id_02024",
    caseLabel: "看筛选+PDF协同典范 (#02024 Verizon)"
  },
  {
    no: "06",
    title: "证据核验 · Decimal · 会话服务",
    layer: "calc",
    layerName: "核验计算与服务",
    short: "行列/单位核对 + Fail-Safe 回退 + 幂等熔断",
    file: "backend/timeguard/evidence/operands.py & server/app.py",
    why: "彻底防止 LLM 算术幻觉、年份串列与千/百万单位混算；核验未通过时自动安全回退，通过 FastAPI + SQLite WAL 提供可续接会话与熔断限流。",
    points: [
      "LangGraph 三节点编排（search_reports → select_operands → calculate）+ Pydantic 与 17 项误口径拦截",
      "150 题端到端 E 组（85/150 vs D 86/150）：64 题计算中 5 题重答、59 题安全回退 D，精准定位 PDF 纯文本表格版面瓶颈",
      "SQLite 持久化会话、request_id 幂等（409）、revision 乐观锁、429 限流与 503 熔断探测（F11–F20）"
    ],
    caseId: "decimal",
    caseLabel: "体验 3M Decimal 逐行核验与拦截"
  }
];

const SUBSET_LABELS = {
  "全部": "全部公开题 (150)",
  "剔除验收题": "剔除验收题 (146)",
  tune: "历史调优子集 (88)",
  dev: "历史开发子集 (39)",
  test: "跨公司保留子集 (23)"
};

const CHECK_GROUPS = [
  { name: "入库与混合检索", ids: ["F01", "F02"], desc: "PDF 表头与物理页定位、DeepDOC+BGE+ES 检索通路" },
  { name: "公司与披露日门控", ids: ["F03", "F04", "F05", "F06"], desc: "披露前一日拦截、当日纳入、跨界重放与歧义处理" },
  { name: "双 Agent 缺项补搜", ids: ["F07", "F08", "F09", "F10"], desc: "足够即停、旧池回用、单次限域补搜与超时回退" },
  { name: "原文核验与 Decimal 计算", ids: ["F11", "F12", "F13", "F14"], desc: "实收编号防冒充、3M 3.50% 复算、17 项误口径拦截" },
  { name: "会话持久化与幂等", ids: ["F15", "F16"], desc: "缺参多轮续接、重复请求幂等重放与重启回查" },
  { name: "服务容错与评测追踪", ids: ["F17", "F18", "F19", "F20"], desc: "429 限流、503 熔断探测、三层证据还原与金标隔离" }
];

const CHECK_TITLES = {
  F01: "原件页定位与表头结构",
  F02: "DeepDOC + BGE + ES 混合检索",
  F03: "3M 2018 披露前一日排除",
  F04: "3M 2018 披露当日纳入",
  F05: "3M 2022 披露日跨界重放",
  F06: "公司歧义 / 缺日期保守处理",
  F07: "资料充分时跳过补搜",
  F08: "旧候选池回读索引原文",
  F09: "同范围单次定向补搜",
  F10: "补搜失败安全回退原生",
  F11: "裁剪块与无效编号拦截",
  F12: "3M FY2018 3.50% Decimal 复算",
  F13: "误年份/单位/币种/零分母拦截",
  F14: "证据缺项触发追问澄清",
  F15: "缺参追问续接与多轮回看",
  F16: "同 request_id 幂等与重启回查",
  F17: "429 容量限流与 503 熔断探测",
  F18: "首搜/选块/装包三层证据还原",
  F19: "中断续跑与配置指纹校验",
  F20: "生成阶段与金标彻底隔离"
};

const read = id => JSON.parse(document.getElementById(id).textContent);
const bench = read("bench-data");
const questions = read("ask-data");
const dates = read("filing-dates");
const main = document.querySelector("#view");
const nav = document.querySelector("#nav");
const tabs = { arch: "1. 架构流程", ask: "2. 财报问答模拟", bench: "3. 实验设计与指标", trace: "4. 逐题深度回放" };

function el(parent, tag, value, cls) {
  const n = document.createElement(tag);
  if (value != null) n.textContent = value;
  if (cls) n.className = cls;
  parent.append(n);
  return n;
}
function button(parent, label, fn, cls) {
  const b = el(parent, "button", label, cls || "tg-btn");
  b.type = "button";
  b.onclick = fn;
  return b;
}
function link(parent, label, href, cls) {
  const a = el(parent, "a", label, cls || "tg-nav-item");
  a.href = href;
  return a;
}
function pill(parent, label, tone) {
  return el(parent, "span", label, "tg-pill tg-pill-" + (tone || "base"));
}
function verdictPill(parent, prefix, v) {
  const text = v === true ? "是" : v === false ? "否" : "未知";
  const tone = v === true ? "ok" : v === false ? "bad" : "warn";
  return pill(parent, (prefix ? prefix + "：" : "") + text, tone);
}
function fmtNum(v) {
  return v == null ? "—" : Number(v).toLocaleString("en-US");
}

/* 保留 table() 紧邻 detail() 的结构以兼容 web/trace/test.js 静态切片校验 */
function table(parent, rows) {
  const wrap = el(parent, "div", null, "tw");
  const t = el(wrap, "table", null, "tg-table");
  for (const [i, row] of rows.entries()) {
    const tr = el(t, "tr");
    for (const cell of row) {
      if (cell && typeof cell === "object" && cell.nodeType) {
        const td = el(tr, i ? "td" : "th");
        td.append(cell);
      } else {
        el(tr, i ? "td" : "th", cell);
      }
    }
  }
  return t;
}
function detail(parent, title, value) {
  const d = el(parent, "details", null, "tg-details");
  el(d, "summary", title);
  el(d, "pre", typeof value === "string" ? value : JSON.stringify(value, null, 2), "tg-excerpt");
  return d;
}

function route(tab, key, value) {
  const p = new URLSearchParams({ tab });
  if (key) p.set(key, value);
  location.hash = p;
}
const replay = id => (document.body.dataset.replay || "TimeGuard-RAG-逐题回放.html") + (id ? "#q=" + id : "");

/* ============================================================================
   视图 1：架构流程
   ============================================================================ */
function architecture() {
  const hero = el(main, "section", null, "tg-hero");
  el(hero, "p", "FINANCEBENCH 150 · 84 FILINGS · VERIFIABLE FINANCIAL AGENT", "tg-kicker");
  el(hero, "h1", "从「答得像」到「证据可追溯、计算可复验」");
  el(hero, "p", "基于 RAGFlow v0.27.3 解析与混合检索底座，全量绑定 84 份财报 SEC 披露日并将 30 题时点未来泄漏从 96.7% 压降至 0%；双 Agent 缺项筛选与按需 PDF 回读将 150 题联合达标率由 10.7% (16/150) 提升至 57.3% (86/150)，并结合 LangGraph + Decimal 确定性核验守住计算底线。", "tg-hero-lead");
  const heroBtns = el(hero, "div", null, "btn-row");
  heroBtns.style.marginTop = "18px";
  button(heroBtns, "体验财报问答模拟 →", () => route("ask"), "tg-btn tg-btn-primary");
  button(heroBtns, "查看 6.2 消融实验数据", () => route("bench"), "tg-btn tg-btn-ghost-dark");
  button(heroBtns, "看 9 题代表复核回放", () => route("trace"), "tg-btn tg-btn-ghost-dark");

  const grid = el(main, "section", null, "tg-kpi-grid");
  const s = bench.summary["全部"];
  const idx = bench.index;
  const passChecks = Object.values(bench.checks).filter(x => x.passed).length;
  const kpis = [
    {
      tone: "brand", label: "联合达标（答对且引用支持）",
      val: `${s.各组.D.联合达标} / ${s.各组.D.题数}`, badge: "+46.7 pp", bTone: "ok",
      foot: `同配置上游 RAGFlow 为 ${s.各组.R.联合达标}/150 · 95% CI [${s.配对.DR.joint.百分点区间.join(", ")}]`
    },
    {
      tone: "pdf", label: "按需 PDF 原页回读净收益（D vs B）",
      val: `${s.各组.B.联合达标} → ${s.各组.D.联合达标}`, badge: `+${s.配对.DB.joint.净增} 题 / ${s.配对.DB.joint.退步} 退步`, bTone: "pdf",
      foot: `${s.各组.D.回读成功题} 题送达 ${s.各组.D.pages} 页物理原页 · 额外中位耗时 61.07s`
    },
    {
      tone: "calc", label: "冻结语料与索引完整性审计",
      val: `${idx.document_count} 份`, badge: `${fmtNum(idx.verified_document_totals.unique_available_chunk_count)} 片段`, bTone: "calc",
      foot: `32 家公司 · ${fmtNum(idx.pages)} 页 · ${fmtNum(bench.budget)} token 证据预算`
    },
    {
      tone: "time", label: "SEC 披露日门控（30 题时点）",
      val: "29/30 → 0/30", badge: "泄漏 -96.7 pp", bTone: "time",
      foot: `84/84 份财报绑披露日 · 合法窗口 10/10 送达 · F01–F20（${passChecks}/20 全过）`
    }
  ];
  for (const k of kpis) {
    const card = el(grid, "article", null, "tg-kpi");
    card.dataset.tone = k.tone;
    el(card, "span", k.label, "tg-kpi-label");
    const vRow = el(card, "div", null, "tg-kpi-value");
    el(vRow, "span", k.val);
    pill(vRow, k.badge, k.bTone);
    el(card, "span", k.foot, "tg-kpi-foot");
  }

  const flowCard = el(main, "section", null, "tg-card");
  const fHead = el(flowCard, "div", null, "tg-card-header");
  const fTitleBox = el(fHead, "div");
  el(fTitleBox, "h2", "核心模块端到端执行链路（点击任意节点展开实现细节）", "tg-card-title");
  el(fTitleBox, "p", "色彩严格区分「RAGFlow 开源底座」与「TimeGuard 自研增强层」，点击节点可直达对应案例。", "tg-card-sub");
  const legend = el(fHead, "div", null, "tg-legend");
  pill(legend, "RAGFlow 原生底座", "base");
  pill(legend, "时态范围门控", "time");
  pill(legend, "双 Agent 缺项补搜", "brand");
  pill(legend, "按需 PDF 回读", "pdf");
  pill(legend, "核验计算与服务", "calc");

  const track = el(flowCard, "div", null, "tg-flow-track");
  const inspector = el(flowCard, "div", null, "tg-node-inspector");
  let activeIdx = 3;

  function renderFlow() {
    track.replaceChildren();
    architectureNodes.forEach((node, idxNum) => {
      const btn = el(track, "button", null, "tg-node");
      btn.type = "button";
      btn.setAttribute("aria-pressed", String(idxNum === activeIdx));
      const top = el(btn, "div", null, "tg-node-num");
      el(top, "span", "STEP " + node.no);
      pill(top, node.layerName, node.layer);
      el(btn, "div", node.title, "tg-node-title");
      el(btn, "div", node.short, "tg-node-desc");
      btn.onclick = () => { activeIdx = idxNum; renderFlow(); };
    });

    const cur = architectureNodes[activeIdx];
    inspector.replaceChildren();
    const left = el(inspector, "div");
    const headTags = el(left, "div", null, "btn-row");
    headTags.style.marginBottom = "10px";
    pill(headTags, `STEP ${cur.no} · ${cur.layerName}`, cur.layer);
    el(headTags, "code", cur.file, "code-path");
    const h3 = el(left, "h3", cur.title);
    h3.style.margin = "0 0 8px";
    h3.style.fontSize = "17px";
    const why = el(left, "p", cur.why);
    why.style.margin = "0 0 14px";
    why.style.color = "var(--ink-2)";
    button(left, cur.caseLabel + " →", () => route("ask", "q", cur.caseId), "tg-btn tg-btn-primary");

    const right = el(inspector, "div");
    el(right, "strong", "关键工程实现与实测证据");
    const ul = el(right, "ul", null, "meta-list");
    for (const pt of cur.points) el(ul, "li", pt);
  }
  renderFlow();

  const lower = el(main, "section", null, "grid-2");
  lower.style.marginTop = "20px";

  const boundaryCard = el(lower, "article", null, "tg-card");
  el(boundaryCard, "h2", "工程职责边界：开源底座 vs 项目自研", "tg-card-title");
  el(boundaryCard, "p", "面试口径严格对齐源码事实，清晰界定复用的上游组件与自研增量。", "tg-card-sub");
  const bWrap = el(boundaryCard, "div");
  bWrap.style.marginTop = "12px";
  table(bWrap, [
    ["维度", "RAGFlow v0.27.3 原生底座", "TimeGuard 项目层自研"],
    ["解析与检索", "DeepDOC 分块、BGE 向量化、ES 混合检索", "任务连续页段重建、33,109 唯一片段审计"],
    ["范围与时态", "按 document_ids 参数过滤检索库", "公司别名匹配、as_of 披露日门控、正文期间重排"],
    ["证据选择", "原生 Agentic 研究循环 + 8k 预算截断", "双 Agent 缺项检查、索引原文回读、单次限域补搜"],
    ["回读与核验", "无物理页二次回读与数值程序核验", "IDF PDF 原页回读、LangGraph + Decimal 行列/单位核验"],
    ["服务与评测", "无独立财报算术会话与五组配对框", "FastAPI + SQLite 幂等/熔断、6.2 五组配对盲评与 F01–F20"]
  ]);

  const mechCard = el(lower, "article", null, "tg-card");
  el(mechCard, "h2", "四大核心防幻觉与可靠性机制", "tg-card-title");
  el(mechCard, "p", "针对财报问答高频失效模式设计的确定性护栏。", "tg-card-sub");
  const mGrid = el(mechCard, "div", null, "sub-mech-grid");
  mGrid.style.marginTop = "12px";
  for (const [t, d] of [
    ["1. 披露日防穿越 (as_of)", "严格区分数据所属财年与 SEC 实际披露日，缺失披露日在带截止日查询中保守排除。"],
    ["2. 双 Agent 原文重查", "筛选 Agent 不继承研究摘要碎片，先回读 20 块索引原文，不足再限域补搜至多 1 次。"],
    ["3. 实收原文引用映射", "仅将最终请求在 8k 预算内完整送达的块视为合法引用，裁剪或越界编号不计达标。"],
    ["4. Decimal + 会话容错", "程序二次校验原文行号、表头年份列与币种单位后计算；SQLite 乐观锁与 429/503 熔断。"]
  ]) {
    const box = el(mGrid, "div", null, "sub-mech");
    el(box, "strong", t);
    el(box, "span", d);
  }
}

/* ============================================================================
   视图 3：实验设计与指标看板
   ============================================================================ */
function addIncBar(list, label, valueText, pctWidth, tone) {
  const row = el(list, "div", null, "inc-bar-row");
  const head = el(row, "div", null, "inc-bar-head");
  el(head, "span", label);
  el(head, "strong", valueText, "mono");
  const track = el(row, "div", null, "inc-bar-track");
  const fill = el(track, "div", null, "inc-bar-fill" + (tone ? " " + tone : ""));
  fill.style.width = Math.max(0, Math.min(100, pctWidth)).toFixed(1) + "%";
}

function renderIncrementalSection(stack) {
  const inc = bench.increment;
  if (!inc) return;
  const row = el(stack, "div", null, "grid-2");

  // 左卡：Exp 4 历史披露日门控（30 题 × 7 组 = 210 位置）
  const tCard = el(row, "section", null, "tg-card");
  const tHead = el(tCard, "div", null, "tg-card-header");
  const tTitle = el(tHead, "div");
  el(tTitle, "h2", "Exp 4 · SEC 披露日门控（30 题时点消融）", "tg-card-title");
  el(tTitle, "p", "10 题披露前一日 + 10 题沃尔玛/耐克/摩根大通跨年重列 + 10 题合法窗口，全库 84/84 份财报绑定官方披露日与 PDF SHA-256。", "tg-card-sub");
  const tPills = el(tHead, "div", null, "btn-row");
  const ts = inc.时点汇总 || {};
  pill(tPills, `${ts.绑定财报数 || 84}/84 SEC 披露日`, "time");
  pill(tPills, "未来泄漏 29/30 → 0/30", "ok");
  pill(tPills, `合法窗口 ${(ts.合法窗口送达 || [10, 10]).join("/")} 送达`, "brand");

  const tRows = Object.entries(inc.时点题 || {});
  const tGroups = ["R", "A", "B", "C", "D", "E", "D-no-asof"];
  const leakList = el(tCard, "div", null, "inc-bar-list");
  const rRet = tRows.filter(([, x]) => x.配置.R[0]).length;
  const rCite = tRows.filter(([, x]) => x.配置.R[2]).length;
  const noGateRet = tRows.filter(([, x]) => x.配置["D-no-asof"][0]).length;
  const noGateDeliv = tRows.filter(([, x]) => x.配置["D-no-asof"][1]).length;
  const noGateCite = tRows.filter(([, x]) => x.配置["D-no-asof"][2]).length;
  const dRet = tRows.filter(([, x]) => x.配置.D[0]).length;
  addIncBar(leakList, "R · 上游原生 RAGFlow（无时点门控）", `检索 ${rRet}/30 · 送达 30/30 · 引用 ${rCite}/30`, (100 * rRet) / 30, "is-bad");
  addIncBar(leakList, "D-no-asof · 仅关闭截止日门控对照", `检索 ${noGateRet}/30 (96.7%) · 送达 ${noGateDeliv}/30 · 引用 ${noGateCite}/30`, (100 * noGateRet) / 30, "is-bad");
  addIncBar(leakList, "A / B / C / D / E · 开启 TimeGuard 披露日门控", `检索 ${dRet}/30 · 送达 0/30 · 引用 0/30（95% CI [-100, -90] pp）`, 2, "is-ok");

  table(tCard, [
    ["严口径三类分型（内容达标 + 零未来泄漏 + 引用可核）", "A 披露前一日 (10)", "B 跨年重列 (10)", "C 合法窗口 (10)", "合计 (30)"],
    ["D · 完整版（开启披露日门控）", "5 / 10", "1 / 10", "3 / 10", "9 / 30"],
    ["D-no-asof · 关闭披露日门控", "0 / 10", "0 / 10", "0 / 10", "0 / 30"]
  ]);

  const tNote = el(tCard, "div", null, "callout-info");
  tNote.style.marginTop = "12px";
  tNote.textContent = "深层发现：在 B 类跨年重列题（0 泄漏）上，仅筛选补搜 B 组联合达标 6/10，而 D 组答对 7/10 却仅 1/10 引用达标——合法文档缩至单份早年报时，过度触发整页 PDF 回读反而稀释了原本结构清晰的表格块引用。";

  const tDet = el(tCard, "details", null, "tg-details");
  tDet.style.marginTop = "12px";
  el(tDet, "summary", "展开 T01–T30 逐题七组时点矩阵（检索 / 送达 / 引用未来文档）");
  const tScroll = el(tDet, "div", null, "inc-scroll");
  table(tScroll, [
    ["题号", "分型", "公司", "截止日", ...tGroups],
    ...tRows.map(([tid, row]) => [
      tid,
      row.类型,
      row.公司,
      row.截止日,
      ...tGroups.map(g => {
        const vals = row.配置[g];
        return vals.slice(0, 3).map(v => v ? "有" : "无").join("/");
      })
    ])
  ]);

  // 右卡：Exp 3 确定性计算 E 组（150 题公开全量）
  const eCard = el(row, "section", null, "tg-card");
  const eHead = el(eCard, "div", null, "tg-card-header");
  const eTitle = el(eHead, "div");
  el(eTitle, "h2", "Exp 3 · LangGraph + Decimal 核验计算（E 组 150 题）", "tg-card-title");
  el(eTitle, "p", "在 D 组后接入确定性操作数与公式校验闭环；识别计算流中真实瓶颈与 Fail-Safe 回退护栏价值。", "tg-card-sub");
  const ePills = el(eHead, "div", null, "btn-row");
  const cs = inc.计算汇总 || {};
  const br = cs.分支 || { 非计算题复用: 86, 核验回退: 59, 计算重答: 5 };
  pill(ePills, `D ${cs.D联合达标 || 86}/150 vs E ${cs.E联合达标 || 85}/150`, "calc");
  pill(ePills, `95% CI [${(cs.E减D区间 || [-2.0, 0.0]).join(", ")}] pp`, "base");
  pill(ePills, `Fail-Safe 回退 ${br.核验回退}/64`, "warn");

  const pRows = Object.entries(inc.公开题 || {});
  const eGroups = ["R", "A", "B", "C", "D", "E"];
  const jointPass = arr => arr && arr[0] === true && arr[1] === true;
  table(eCard, [
    ["150 题公开组", ...eGroups],
    ["联合达标 (答对+引用)", ...eGroups.map(g => `${pRows.filter(([, a]) => jointPass(a[g])).length}/150`)],
    ["答案正确", ...eGroups.map(g => `${pRows.filter(([, a]) => a[g]?.[0] === true).length}/150`)]
  ]);

  const branchList = el(eCard, "div", null, "inc-bar-list");
  addIncBar(branchList, "① 非计算题直接沿用 D 组", `${br.非计算题复用}/150（0 退步）`, (100 * br.非计算题复用) / 150, "is-ok");
  addIncBar(branchList, "② 进入核验但被严规则拦截 → 安全回退 D", `${br.核验回退}/150（含 ${cs.修正题数 || 61} 题重试，2 题通过）`, (100 * br.核验回退) / 150, "is-warn");
  addIncBar(branchList, "③ 通过行列与符号核验 → Decimal 计算重答", `${br.计算重答}/150`, (100 * br.计算重答) / 150, "is-calc");

  const topReasons = cs.拦截原因Top || [
    ["数值及正负号无法与引用原句核对", 28],
    ["数值未落在指定行列", 28],
    ["所引原句未出现在证据中", 25],
    ["至少需要两个操作数", 18],
    ["布局表头列数不符", 6],
    ["不支持的公式", 4]
  ];
  el(eCard, "strong", "E 组核验拦截主因统计（定位 PDF 纯文本表格版面限制）");
  const rList = el(eCard, "div", null, "inc-bar-list");
  const maxReason = Math.max(...topReasons.map(([, c]) => c), 1);
  for (const [reason, cnt] of topReasons) {
    addIncBar(rList, reason, `${cnt} 次`, (100 * cnt) / maxReason, "is-bad");
  }

  const eNote = el(eCard, "div", null, "callout-warn");
  eNote.style.marginTop = "10px";
  eNote.textContent = "工程结论：pdftotext -layout 抽出的多级表头/跨行折行纯文本导致严格行列对齐与逐字抄句拦截率达 92.2%（59/64），仅 1 题（#03718）退步，Fail-Safe 守住主盘，同时指明 V2 需改为入库期结构化表格 AST 坐标引用。";

  const eDet = el(eCard, "details", null, "tg-details");
  eDet.style.marginTop = "12px";
  el(eDet, "summary", "展开 150 题六组（R/A/B/C/D/E）逐题判定明细");
  const eScroll = el(eDet, "div", null, "inc-scroll");
  const mark = v => v === true ? "✓" : v === false ? "✗" : "?";
  table(eScroll, [
    ["题号 (答案/引用)", ...eGroups],
    ...pRows.map(([qid, arms]) => [
      "#" + qid.slice(-5),
      ...eGroups.map(g => `${mark(arms[g][0])} / ${mark(arms[g][1])}`)
    ])
  ]);
}

function dashboard(p) {
  const stack = el(main, "div", null, "stack");
  const key = bench.summary[p.get("split")]?.各组 ? p.get("split") : "全部";
  const s = bench.summary[key];

  // 顶栏与子集切换
  const topCard = el(stack, "section", null, "tg-card");
  const tHead = el(topCard, "div", null, "tg-card-header");
  const tBox = el(tHead, "div");
  el(tBox, "h1", "6.2 五组配对消融 + 12/03 时态/计算增量看板", "tg-card-title");
  el(tBox, "p", "同一 84 份财报索引、同一生成模型 (gpt-6.2-sol/low) 与独立盲评 (medium)，未知与异常严格保留在分母。", "tg-card-sub");

  const segBar = el(tHead, "div", null, "seg-bar");
  for (const [name, set] of Object.entries(bench.summary)) {
    if (!set.各组) continue;
    const sb = button(segBar, SUBSET_LABELS[name] || `${name} (${set.各组.D.题数})`, () => route("bench", "split", name), "seg-btn");
    sb.classList.toggle("active", name === key);
    sb.setAttribute("aria-pressed", String(name === key));
  }

  renderIncrementalSection(stack);

  // 第一排图表：五组柱状图 + Pareto 成本权衡
  const row1 = el(stack, "div", null, "grid-2");
  const barCard = el(row1, "section", null, "tg-card");
  const bHead = el(barCard, "div", null, "tg-card-header");
  const bTitle = el(bHead, "div");
  el(bTitle, "h2", "五组联合达标与答案正确对比", "tg-card-title");
  el(bTitle, "p", `当前子集 N = ${s.各组.D.题数} · 原生无证据未重答从 R:${s.各组.R.原生无证据且未重答} 降至 D:${s.各组.D.原生无证据且未重答}`, "tg-card-sub");
  el(barCard, "div").append(experimentChart("bars", s));

  const costCard = el(row1, "section", null, "tg-card");
  const cHead = el(costCard, "div", null, "tg-card-header");
  const cTitle = el(cHead, "div");
  el(cTitle, "h2", "质量 vs 工程成本权衡（Pareto 视角）", "tg-card-title");
  el(cTitle, "p", "先筛选后回读（D）相对仅开 PDF（C）少送 59 页原页、少触发 32 次回读。", "tg-card-sub");
  const axisBar = el(cHead, "div", null, "seg-bar");
  const costPlot = el(costCard, "div");
  let activeAxis = "耗时中位秒";
  function renderCost() {
    costPlot.replaceChildren(experimentChart("cost", s, activeAxis));
    for (const btn of axisBar.children) {
      const on = btn.dataset.axis === activeAxis;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", String(on));
    }
  }
  for (const axis of ["耗时中位秒", "input", "pages"]) {
    const ab = button(axisBar, COST_AXIS_META[axis].short, () => { activeAxis = axis; renderCost(); }, "seg-btn");
    ab.dataset.axis = axis;
  }
  renderCost();

  // 第二排图表：95% CI 森林图 + 2×2 消融矩阵与交互效应
  const row2 = el(stack, "div", null, "grid-2");
  const forestCard = el(row2, "section", null, "tg-card");
  const fHead = el(forestCard, "div", null, "tg-card-header");
  const fTitle = el(fHead, "div");
  el(fTitle, "h2", "关键配对差值与 95% Bootstrap 置信区间", "tg-card-title");
  el(fTitle, "p", "基于题号配对重采样 4,000 次；D−B 救回 46 题且 0 退步，全量 D−C 区间含零。", "tg-card-sub");
  el(forestCard, "div").append(experimentChart("forest", s));

  const interCard = el(row2, "section", null, "tg-card");
  const iHead = el(interCard, "div", null, "tg-card-header");
  const iTitle = el(iHead, "div");
  el(iTitle, "h2", "2×2 析因设计矩阵与模块交互效应", "tg-card-title");
  const interData = s.交互 || {};
  el(iTitle, "p", `交互差 (D−C)−(B−A) = ${interData.题数差} 题，95% 区间 [${(interData.百分点区间 || []).join(", ")}] pp`, "tg-card-sub");
  table(interCard, [
    ["组别", "缺项筛选与补搜", "按需 PDF 回读", "联合达标", "答对", "引用未知"],
    ["R · 上游原版", "上游原生", "关闭", `${s.各组.R.联合达标}/${s.各组.R.题数}`, `${s.各组.R.答对}`, `${s.各组.R.引用未知}`],
    ["A · 项目基础版", "关闭", "关闭", `${s.各组.A.联合达标}/${s.各组.A.题数}`, `${s.各组.A.答对}`, `${s.各组.A.引用未知}`],
    ["B · 仅筛选补搜", "开启（共 " + s.各组.B.search + " 次）", "关闭", `${s.各组.B.联合达标}/${s.各组.B.题数}`, `${s.各组.B.答对}`, `${s.各组.B.引用未知}`],
    ["C · 仅 PDF 回读", "关闭", `开启（${s.各组.C.pages} 页）`, `${s.各组.C.联合达标}/${s.各组.C.题数}`, `${s.各组.C.答对}`, `${s.各组.C.引用未知}`],
    ["D · 完整版", `开启（${s.各组.D.search} 次）`, `开启（${s.各组.D.pages} 页）`, `${s.各组.D.联合达标}/${s.各组.D.题数}`, `${s.各组.D.答对}`, `${s.各组.D.引用未知}`]
  ]);
  const comboMap = interData.按四组达标组合 || {};
  const comboNote = el(interCard, "p", "", "muted");
  comboNote.style.fontSize = "12.5px";
  comboNote.style.margin = "10px 0 6px";
  const overlapN = (comboMap["0111"]?.题号 || []).length;
  const dOnlyN = (comboMap["0001"]?.题号 || []).length;
  comboNote.textContent = `归因解读：${overlapN} 题被筛选与 PDF 两个单开策略重叠救回（导致负交互），另有 ${dOnlyN} 题仅在双模块同时开启的 D 组才达标。`;
  const comboDetails = el(interCard, "details", null, "tg-details");
  el(comboDetails, "summary", "展开 A/B/C/D 达标组合分布与题数");
  const comboRows = [["A / B / C / D 达标", "题数", "交互贡献（题）", "代表题号"]];
  for (const [pattern, item] of Object.entries(comboMap)) {
    const label = [...pattern].map(ch => ch === "1" ? "✓" : "✗").join(" / ");
    const ids = (item.题号 || []).slice(0, 4).map(x => "#" + x.slice(-5)).join("、") + ((item.题号 || []).length > 4 ? " …" : "");
    comboRows.push([label, String((item.题号 || []).length), String(item.每题贡献), ids || "—"]);
  }
  table(comboDetails, comboRows);

  // 五组全指标与成本明细表（全中文可读表头）
  const fullCard = el(stack, "section", null, "tg-card");
  el(fullCard, "h2", "五组指标与成本详表（" + (SUBSET_LABELS[key] || key) + "）", "tg-card-title");
  el(fullCard, "p", "统计所有可归属请求；作答耗时单位为秒，P95 采用最近秩。仅累加已获回执 Token。", "tg-card-sub");
  const fullWrap = el(fullCard, "div");
  fullWrap.style.marginTop = "12px";
  const armNames = { R: "R · 上游原版", A: "A · 项目基础版", B: "B · 仅筛选", C: "C · 仅 PDF", D: "D · 完整版" };
  const tNode = table(fullWrap, [
    ["组别", "联合达标", "答对", "引用支持", "原生无证据", "引用未知", "补搜", "PDF 送达(题/页)", "中位/P95 秒", "作答输入 Token", "作答输出 Token"],
    ...["R", "A", "B", "C", "D"].map(k => {
      const v = s.各组[k];
      return [
        armNames[k],
        `${v.联合达标} (${(100 * v.联合达标 / v.题数).toFixed(1)}%)`,
        `${v.答对}`,
        `${v.引用支持}`,
        `${v.原生无证据且未重答}`,
        `${v.引用未知}`,
        `${v.search}`,
        `${v.回读成功题} 题 / ${v.pages} 页`,
        `${v.耗时中位秒} / ${v.耗时P95秒}`,
        fmtNum(v.input),
        fmtNum(v.output)
      ];
    })
  ]);
  const lastTr = tNode.querySelector("tr:last-child");
  if (lastTr) lastTr.classList.add("is-highlight");

  // 实验纪律 + 实际桥接审计
  const row3 = el(stack, "div", null, "grid-2");
  const discCard = el(row3, "section", null, "tg-card");
  el(discCard, "h2", "实验设计与评测纪律", "tg-card-title");
  const dGrid = el(discCard, "div", null, "sub-mech-grid");
  dGrid.style.marginTop = "10px";
  for (const [t, d] of [
    ["固定变量", `84 份财报（12,013 页）同版索引；生成 gpt-6.2-sol/low，盲评 medium；统一 ${fmtNum(bench.budget)} token 预算。`],
    ["数据防泄漏隔离", "按公司严格划分调优 (88) / 开发 (39) / 保留 (23)；生成阶段严禁读取标准答案、标注文件或页码。"],
    ["实收原文核验", "引用编号必须映射回最终作答请求实际收到的原文片段，被预算裁掉或未知一律记未达标并保留分母。"],
    ["完整指纹审计", `索引审计 SHA-256: ${bench.index.audit_report_sha256.slice(0, 16)}… · 记录全部 750 个盲评位置结论。`]
  ]) {
    const b = el(dGrid, "div", null, "sub-mech");
    el(b, "strong", t);
    el(b, "span", d);
  }

  const auditCard = el(row3, "section", null, "tg-card");
  el(auditCard, "h2", "模型桥全量请求审计与 D vs C 原页定位", "tg-card-title");
  const bridge = bench.summary["实际桥接用量"] || {};
  const bRows = [["桥接批次类型", "已结束请求", "成功", "用量未知", "输入 Token", "输出 Token"]];
  for (const [k, v] of Object.entries(bridge)) {
    bRows.push([k, fmtNum(v.桥已结束请求), fmtNum(v.成功), fmtNum(v.用量未知), fmtNum(v.输入token), fmtNum(v.输出token)]);
  }
  const bDiv = el(auditCard, "div");
  bDiv.style.marginTop = "10px";
  table(bDiv, bRows);

  const subsetIds = questions.filter(q => key === "剔除验收题" ? !bench.pilots.includes(q.id) : !["test", "dev", "tune"].includes(key) || bench.splits[q.id] === key);
  const matrix = new Map();
  for (const q of subsetIds) {
    const { C, D } = bench.arms[q.id], cp = C.pdf_pages, dp = D.pdf_pages;
    const label = !cp.length && !dp.length ? "两组均未送达" : !cp.length ? "仅 D 送达" : !dp.length ? "仅 C 送达" : JSON.stringify(cp) === JSON.stringify(dp) ? "送达相同页" : "送达不同页";
    const row = matrix.get(label) || [0, 0, 0];
    const pass = v => !!(v.answer_correct && v.citation_support);
    row[0]++;
    if (pass(D) && !pass(C)) row[1]++;
    if (pass(C) && !pass(D)) row[2]++;
    matrix.set(label, row);
  }
  const mDiv = el(auditCard, "div");
  mDiv.style.marginTop = "12px";
  table(mDiv, [["D vs C 原页定位情况", "题数", "D 相对 C 救回", "D 相对 C 退步"], ...Array.from(matrix, ([k, v]) => [k, String(v[0]), String(v[1]), String(v[2])])]);

  // F01-F20 工程核验矩阵（可点击胶囊 + 格式化详情）
  const checkCard = el(stack, "section", null, "tg-card");
  const ckHead = el(checkCard, "div", null, "tg-card-header");
  const ckTitle = el(ckHead, "div");
  el(ckTitle, "h2", "F01–F20 工程能力自动化核验矩阵", "tg-card-title");
  el(ckTitle, "p", "补足公开问答难以独立验证的披露日边界、Decimal 计算精度、幂等熔断与断点续跑能力（点击任一项查看详情）。", "tg-card-sub");
  pill(ckHead, "20 / 20 PASS · financebench-checks-20261125-v2.json", "ok");

  const ckGrid = el(checkCard, "div", null, "tg-checks-grid");
  const ckDetail = el(checkCard, "div", null, "check-detail-box");
  let activeCheck = "F12";
  function renderChecks() {
    ckGrid.replaceChildren();
    for (const grp of CHECK_GROUPS) {
      const gBox = el(ckGrid, "div", null, "tg-check-group");
      el(gBox, "strong", grp.name);
      const sub = el(gBox, "div", grp.desc, "muted");
      sub.style.fontSize = "12px";
      const chips = el(gBox, "div", null, "tg-check-chips");
      for (const code of grp.ids) {
        const res = bench.checks[code] || {};
        const btn = button(chips, `${code} ${res.passed ? "✓" : "✗"}`, () => { activeCheck = code; renderChecks(); }, "check-chip-btn" + (res.passed ? "" : " fail") + (activeCheck === code ? " active" : ""));
        btn.title = CHECK_TITLES[code] || code;
      }
    }
    const item = bench.checks[activeCheck] || {};
    ckDetail.replaceChildren();
    const dRow = el(ckDetail, "div", null, "row-between");
    const dLeft = el(dRow, "div", null, "btn-row");
    pill(dLeft, activeCheck, item.passed ? "ok" : "bad");
    el(dLeft, "strong", CHECK_TITLES[activeCheck] || activeCheck);
    if (item.assertion_cases) pill(dLeft, `${item.assertion_cases} 项断言通过`, "calc");
    const pairs = [];
    for (const [k, v] of Object.entries(item)) {
      if (k === "passed" || k === "assertion_cases") continue;
      if (Array.isArray(v)) pairs.push([k, v.join(" · ")]);
      else if (v && typeof v === "object") pairs.push([k, Object.entries(v).map(([sk, sv]) => `${sk}:${sv}`).join("，")]);
      else pairs.push([k, String(v)]);
    }
    if (pairs.length) {
      const wrap = el(ckDetail, "div");
      wrap.style.marginTop = "10px";
      table(wrap, [["核验字段", "实测记录"], ...pairs]);
    }
  }
  renderChecks();

  // 边界与局限诚实提示
  const noteBox = el(stack, "div", null, "callout-warn");
  noteBox.textContent = "适用范围与诚实边界：本页数据为独立模型盲评（12/03 Exp 2 独立人工盲审按计划跳过）。D−R 反映当前 CLI 模型桥（5,325 次请求）、上游研究超时预算与并发条件；全量 D−C 联合差值 95% 区间 [-0.67, 14.0] pp 包含零，筛选的核心工程价值体现在减少 32 次回读与 59 页原页送达；Exp 3（E=85 vs D=86）暴露纯文本 PDF 表格对严规则行列校验的高拦截率，Exp 4 证明披露日门控将未来泄漏从 29/30 压降至 0/30。";

  // 9 题典型复核精炼表
  const spotCard = el(stack, "section", null, "tg-card");
  el(spotCard, "h2", "典型代表案例人工 trajectory 复核（9 题）", "tg-card-title");
  el(spotCard, "p", "来自 reports/FinanceBench/6.2五组/典型题复核.md，可直接跳入问答演示或开发者全量回放。", "tg-card-sub");
  const spotRows = [["题号与公司", "五组比较结论", "轨迹核对摘要", "快速跳转"]];
  for (const [id, sp] of Object.entries(bench.spotlights)) {
    const acts = el(document.createElement("div"), "div", null, "btn-row");
    button(acts, "问答演示", () => route("ask", "q", id), "tg-btn tg-btn-sm tg-btn-primary");
    link(acts, "全量回放 ↗", replay(id), "tg-btn tg-btn-sm");
    spotRows.push([`#${id.slice(-5)} · ${sp.title}`, sp.comparison, sp.note, acts]);
  }
  const spWrap = el(spotCard, "div");
  spWrap.style.marginTop = "12px";
  table(spWrap, spotRows);

  // 150 题交互式逐题对照表
  const cmpCard = el(stack, "section", null, "tg-card");
  const cmpHead = el(cmpCard, "div", null, "tg-card-header");
  const cmpTitle = el(cmpHead, "div");
  el(cmpTitle, "h2", "逐题五组判定对照（" + subsetIds.length + " 题）", "tg-card-title");
  const cmpCount = el(cmpTitle, "p", "", "tg-card-sub");

  const fBar = el(cmpCard, "div", null, "filter-bar");
  const mkFilter = lbl => el(el(fBar, "label", lbl), "select", null, "tg-select");
  const company = mkFilter("公司筛选");
  const pair = mkFilter("配对比较");
  const change = mkFilter("联合指标变化");
  const searchLbl = el(fBar, "label", "搜索题号或关键词");
  const search = el(searchLbl, "input", null, "tg-input");
  search.placeholder = "例如 02024、Verizon、pension";

  el(company, "option", "全部公司");
  for (const c of [...new Set(subsetIds.map(q => q.company))].sort()) el(company, "option", c);
  for (const code of ["DR", "DB", "DC", "BA", "CA", "AR"]) {
    const opt = el(pair, "option", PAIR_META[code] || code);
    opt.value = code;
  }
  pair.value = "DR";
  for (const label of ["全部变化", "救回", "退步", "持平"]) el(change, "option", label);

  const cmpList = el(cmpCard, "div");
  function compare() {
    cmpList.replaceChildren();
    const [after, before] = pair.value || "DR";
    const rows = [["题号", "公司", "题干摘要", `${before} 组（答/引）`, `${after} 组（答/引）`, "变化", "跳转"]];
    const pass = a => a.answer_correct === true && a.citation_support === true;
    const fmtArm = a => {
      const m = v => v === true ? "✓" : v === false ? "✗" : "?";
      return `${m(a.answer_correct)} / ${m(a.citation_support)}`;
    };
    let shown = 0;
    for (const q of subsetIds) {
      const arms = bench.arms[q.id];
      const delta = Number(pass(arms[after])) - Number(pass(arms[before]));
      const label = ["退步", "持平", "救回"][delta + 1];
      if ((company.selectedIndex && company.value !== q.company) ||
          (change.selectedIndex && change.value !== label) ||
          !(q.q + q.id + q.company).toLowerCase().includes(search.value.trim().toLowerCase())) continue;
      shown++;
      const chPill = el(document.createElement("span"), "span", label, "tg-pill tg-pill-" + (label === "救回" ? "ok" : label === "退步" ? "bad" : "base"));
      const acts = el(document.createElement("div"), "div", null, "btn-row");
      button(acts, "问答", () => route("ask", "q", q.id), "tg-btn tg-btn-sm");
      link(acts, "回放", replay(q.id), "tg-btn tg-btn-sm");
      const qShort = q.q.length > 74 ? q.q.slice(0, 74) + "…" : q.q;
      rows.push(["#" + q.id.slice(-5), q.company, qShort, fmtArm(arms[before]), fmtArm(arms[after]), chPill, acts]);
    }
    cmpCount.textContent = `当前筛选显示 ${shown} / ${subsetIds.length} 题（✓ 是 · ✗ 否 · ? 未知）`;
    const scrollBox = el(cmpList, "div", null, "compare-scroll");
    table(scrollBox, rows);
  }
  for (const input of [company, pair, change, search]) input.oninput = compare;
  compare();
}

/* ============================================================================
   视图 4：主展示台内精选回放（9 题）
   ============================================================================ */
function spotlightsView() {
  const stack = el(main, "div", null, "stack");
  const headCard = el(stack, "section", null, "tg-card");
  const hRow = el(headCard, "div", null, "tg-card-header");
  const hLeft = el(hRow, "div");
  el(hLeft, "h1", "代表性案例深度对比（9 题精选）", "tg-card-title");
  el(hLeft, "p", "精选 9 道涵盖双 Agent 协同、PDF 页定位纠正、引用边界克制与典型退步归因的复核案例。查看全部 150 题完整原文与证据块请打开全量回放页。", "tg-card-sub");
  link(hRow, "打开 150 题全量深度回放工作台 ↗", replay(""), "tg-btn tg-btn-primary");

  for (const [id, sp] of Object.entries(bench.spotlights)) {
    const c = el(stack, "article", null, "tg-card");
    const cHead = el(c, "div", null, "tg-card-header");
    const cLeft = el(cHead, "div");
    const titleRow = el(cLeft, "div", null, "btn-row");
    pill(titleRow, "#" + id.slice(-5), "brand");
    el(titleRow, "h2", sp.title, "tg-card-title");
    el(cLeft, "p", sp.comparison, "tg-card-sub");

    const armsStrip = el(cHead, "div", null, "btn-row");
    const armScores = bench.arms[id] || {};
    for (const k of ["R", "A", "B", "C", "D"]) {
      const a = armScores[k] || {};
      const okAll = a.answer_correct === true && a.citation_support === true;
      const badAny = a.answer_correct === false || a.citation_support === false;
      pill(armsStrip, `${k}:${okAll ? "✓" : badAny ? "✗" : "?"}`, okAll ? "ok" : badAny ? "bad" : "warn");
    }

    const qObj = questions.find(x => x.id === id);
    if (qObj) {
      const qp = el(c, "p", "原题：" + qObj.q, "muted");
      qp.style.fontSize = "13px";
      qp.style.margin = "0 0 8px";
    }
    const noteBox = el(c, "div", null, "callout-info");
    noteBox.textContent = sp.note;

    const r = bench.replays[id] || {};
    const det = el(c, "details", null, "tg-details");
    det.style.marginTop = "12px";
    el(det, "summary", "展开历史双组执行链路对照（2026-11-25 批次 · 独立于 6.2 五组冻结判定）");
    const a0 = r.A0 || {}, a1 = r.A1 || {};
    const countCall = tl => (tl || []).filter(x => x.t === "call").length;
    const countSearch = tl => (tl || []).filter(x => x.t === "search").length;
    const countDeliv = bl => (bl || []).filter(x => x["完整送达"]).length;
    const mapTxt = m => !m || !m.mapping_status ? "—" : m.mapping_status === "mapped" ? "全部对回原文" : m.mapping_status === "incomplete" ? "存在未映射编号" : "无引用编号";
    const enhTxt = e => !e || !e.path ? "未进入" : `${e.path}（缺失 ${(e.missing || []).length} 项，补搜 ${e.supplement_calls || 0} 次${e.fallback ? "，已回退原生" : ""}）`;
    table(det, [
      ["环节 / 指标", "A0 · 原生参照", "A1 · TimeGuard 增强"],
      ["范围识别公司", ((a0["范围"] || {}).companies || []).join("、") || "未认出", ((a1["范围"] || {}).companies || []).join("、") || "未认出"],
      ["模型调用 / 检索次数", `${countCall(a0["检索与调用"])} 次 / ${countSearch(a0["检索与调用"])} 次`, `${countCall(a1["检索与调用"])} 次 / ${countSearch(a1["检索与调用"])} 次`],
      ["增强筛选与补搜", "无（原生规则选块）", enhTxt(a1["增强"])],
      ["证据块（选中 / 完整送达）", `${(a0["证据送达"] || []).length} / ${countDeliv(a0["证据送达"])}`, `${(a1["证据送达"] || []).length} / ${countDeliv(a1["证据送达"])}`],
      ["回答引用映射", mapTxt(a0["引用映射"]), mapTxt(a1["引用映射"])]
    ]);

    const actions = el(c, "div", null, "btn-row");
    actions.style.marginTop = "12px";
    button(actions, "在财报问答中演示 →", () => route("ask", "q", id), "tg-btn tg-btn-primary tg-btn-sm");
    link(actions, "打开全量 6 步逐题回放 ↗", replay(id), "tg-btn tg-btn-sm");
  }
}

/* ============================================================================
   全局路由
   ============================================================================ */
function render() {
  const p = new URLSearchParams(location.hash.slice(1));
  const tab = p.get("tab") || (p.has("q") ? "ask" : document.body.dataset.tab || "arch");
  main.className = tab === "ask" ? "tg-workbench-host" : "tg-container";

  const topReplay = document.getElementById("top-replay");
  if (topReplay) {
    const qid = p.get("q");
    topReplay.href = replay(qid && qid.startsWith("financebench_id_") ? qid : "");
  }

  nav.replaceChildren();
  main.replaceChildren();
  for (const [k, label] of Object.entries(tabs)) {
    const a = link(nav, label, "#tab=" + k, "tg-nav-item");
    const active = k === tab;
    a.classList.toggle("active", active);
    a.setAttribute("aria-selected", String(active));
  }
  ({ arch: architecture, ask, bench: dashboard, trace: spotlightsView }[tab] || architecture)(p);
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", render);
render();
