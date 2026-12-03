/* TimeGuard-RAG · 面试精选演示剧本与时态门控工具 */
const scenarios = [
  {
    id: "02024",
    qid: "financebench_id_02024",
    title: "#02024 Verizon 退休福利",
    tag: "筛选+PDF协同",
    tone: "pdf",
    summary: "仅 D 组达标：先筛选补搜将回读定位从 p.36–37 修正至 p.94–95，补齐养老金与医疗寿险总额。"
  },
  {
    id: "05915",
    qid: "financebench_id_05915",
    title: "#05915 CVS 固定资产周转率",
    tag: "原页回读+复算",
    tone: "calc",
    summary: "B 组缺净固定资产失败；D 组回读 2018 10-K 第 304–305 页复算 17.98x。"
  },
  {
    id: "decimal",
    qid: "decimal",
    title: "3M FY2018 营收增长率验算",
    tag: "LangGraph+Decimal",
    tone: "calc",
    summary: "展示真实 6 步 LangGraph 轨迹、逐行 Operand 原文核验表与 F13 误口径拦截。"
  },
  {
    id: "time",
    qid: "time",
    title: "84 份财报 SEC 披露日门控",
    tag: "泄漏 29/30 → 0/30",
    tone: "time",
    summary: "切换 as_of 截止日（含 3M、PepsiCo 及沃尔玛/耐克/摩根大通重列边界），观察 84 份财报实时门控。"
  },
  {
    id: "00288",
    qid: "financebench_id_00288",
    title: "#00288 缺公司先追问续接",
    tag: "多轮会话容错",
    tone: "base",
    summary: "首轮识别缺公司零检索拦截追问，模拟补充 Best Buy 进入 revision=1 范围锁定。"
  },
  {
    id: "01079",
    qid: "financebench_id_01079",
    title: "#01079 Amcor 边界与退步复盘",
    tag: "引用边界/复盘",
    tone: "brand",
    summary: "C 组超范围否定失分、D 组克制达标；内含 #00460 早停及 #00882/#07661 误差复盘。"
  }
];

const COMPANY_NAME_MAP = {
  "3M": "3M",
  ACTIVISIONBLIZZARD: "Activision Blizzard",
  ADOBE: "Adobe",
  AES: "AES",
  AMAZON: "Amazon",
  AMCOR: "Amcor",
  AMD: "AMD",
  AMERICANEXPRESS: "American Express",
  AMERICANWATERWORKS: "American Water Works",
  BESTBUY: "Best Buy",
  BLOCK: "Block",
  BOEING: "Boeing",
  COCACOLA: "Coca-Cola",
  CORNING: "Corning",
  COSTCO: "Costco",
  CVSHEALTH: "CVS Health",
  FOOTLOCKER: "Foot Locker",
  GENERALMILLS: "General Mills",
  JOHNSON: "Johnson & Johnson",
  JPMORGAN: "JPMorgan",
  KRAFTHEINZ: "Kraft Heinz",
  LOCKHEEDMARTIN: "Lockheed Martin",
  MGMRESORTS: "MGM Resorts",
  MICROSOFT: "Microsoft",
  NETFLIX: "Netflix",
  NIKE: "Nike",
  PAYPAL: "PayPal",
  PEPSICO: "PepsiCo",
  PFIZER: "Pfizer",
  ULTABEAUTY: "Ulta Beauty",
  VERIZON: "Verizon",
  WALMART: "Walmart"
};

function inferCompanyFromDoc(doc) {
  const head = String(doc || "").split("_")[0].toUpperCase();
  return COMPANY_NAME_MAP[head] || String(doc || "").split("_")[0];
}

function visibleFilings(dates, cutoff) {
  return Object.entries(dates).map(([doc, item]) => [
    doc,
    item.published_at,
    !cutoff || item.published_at <= cutoff ? "允许" : "拦截",
    inferCompanyFromDoc(doc),
    item.event_date || "",
    item.source || ""
  ]);
}

/* F12/F13 真实核验操作数元数据（源自 backend/timeguard/evals/trials/app_trial.py & reports/r1-final.json） */
const DECIMAL_DEMO_OPERANDS = [
  {
    role: "left（本期）",
    chunk_id: "ddf0478121f5a2df",
    row_label: "Net sales",
    year: 2018,
    period: "FY",
    number: "32,765",
    currency: "USD ($)",
    scale: "millions",
    doc: "3M_2018_10K",
    checks: ["块 ID 回读 SHA-256 一致", "可见表头 2018 列对齐", "同表币种与百万美元单位确认"]
  },
  {
    role: "right（基期）",
    chunk_id: "ddf0478121f5a2df",
    row_label: "Net sales",
    year: 2017,
    period: "FY",
    number: "31,657",
    currency: "USD ($)",
    scale: "millions",
    doc: "3M_2018_10K",
    checks: ["块 ID 回读 SHA-256 一致", "可见表头 2017 列对齐", "增长率相邻年度 & 同指标匹配"]
  }
];

const DECIMAL_GUARD_MODES = [
  {
    key: "pass",
    label: "正常核验通过（F12）",
    ok: true,
    title: "全部 5 项原文与口径核验通过，执行 Decimal 确定性计算",
    detail: "Metric = growth · left(2018) = 32,765 · right(2017) = 31,657 · 均来自已回读块 ddf0478121f5a2df（3M_2018_10K）。",
    result: "(32,765 − 31,657) ÷ 31,657 = 3.5000%（展示 3.5%）"
  },
  {
    key: "unit",
    label: "模拟：单位/币种不统一（F13）",
    ok: false,
    title: "拦截拒绝计算：须先统一币种和金额单位",
    detail: "当 left.scale = 'millions' 而 right.scale = 'thousands'（或币种不一致）时，operands.py::calculate_financial_metric 抛出 ValueError，退回追问状态。",
    result: "status = clarify · 阻止跨量级错误除法"
  },
  {
    key: "year",
    label: "模拟：表头年份列错位（F13）",
    ok: false,
    title: "拦截拒绝计算：所选数值与可见表头的年份列不一致",
    detail: "verify_operand 解析 HTML/管线表表头年份跨度，若模型误把 2016 列数值报作 2017 年，立即触发核验失败。",
    result: "status = clarify · 防止 LLM 财务表格串列幻觉"
  },
  {
    key: "zero",
    label: "模拟：分母为零 / 缺合并口径（F13）",
    ok: false,
    title: "拦截拒绝计算：分母为零或缺少问题要求的合并报表口径",
    detail: "financial_agent.py 同时核对 consolidated/合并口径标注，calculate_financial_metric 检查基期/分母非零与括号负数解析。",
    result: "status = clarify · 不输出未经核查的计算结果"
  }
];
