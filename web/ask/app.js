/* TimeGuard-RAG · 三栏财报问答工作台（离线实录演示 + 可选本机 FastAPI 联调） */
const aliases = {
  "三美": "3m", "爱依斯": "aes", "超威": "amd", "动视暴雪": "activision", "奥多比": "adobe",
  "亚马逊": "amazon", "安姆科": "amcor", "美国运通": "american express", "美国水务": "american water",
  "百思买": "best buy", "布洛克": "block", "波音": "boeing", "西维斯": "cvs", "可口可乐": "coca-cola",
  "康宁": "corning", "好市多": "costco", "富乐客": "foot locker", "通用磨坊": "general mills",
  "摩根大通": "jpmorgan", "强生": "johnson", "卡夫亨氏": "kraft", "洛克希德": "lockheed",
  "美高梅": "mgm", "微软": "microsoft", "奈飞": "netflix", "耐克": "nike", "贝宝": "paypal",
  "百事": "pepsico", "辉瑞": "pfizer", "尤尔塔": "ulta", "威瑞森": "verizon", "沃尔玛": "walmart",
  "营收": "revenue", "毛利率": "gross", "营业利润率": "operating", "现金流": "cash",
  "资本开支": "capital", "存货": "inventory", "应收账款": "receivable", "固定资产": "fixed",
  "养老金": "pension", "退休福利": "pension", "债务": "debt", "股息": "dividend",
  "收购": "acquisition", "流动性": "liquidity", "周转率": "turnover"
};

function livePanel(center, drawer, prefillQuestion, prefillAsOf) {
  const form = el(center, "div", null, "live-form");
  const fHead = el(form, "div", null, "row-between");
  el(fHead, "strong", "实时直连本机 FastAPI 财报计算服务 (/turn)");
  pill(fHead, "LangGraph + SQLite + 幂等熔断", "calc");

  const grid = el(form, "div", null, "live-grid");
  const addrLbl = el(grid, "label", "本机服务地址");
  addrLbl.style.fontSize = "12px";
  addrLbl.style.color = "var(--ink-3)";
  const address = el(addrLbl, "input", null, "tg-input");
  address.style.width = "100%";
  address.style.marginTop = "4px";
  address.value = "http://127.0.0.1:8000";

  const dateLbl = el(grid, "label", "历史截止日 as_of（可选）");
  dateLbl.style.fontSize = "12px";
  dateLbl.style.color = "var(--ink-3)";
  const date = el(dateLbl, "input", null, "tg-input");
  date.style.width = "100%";
  date.style.marginTop = "4px";
  date.type = "date";
  if (prefillAsOf) date.value = prefillAsOf;

  const question = el(form, "textarea");
  question.placeholder = "输入英文或中文财报计算问题，例如：For 3M compute the growth in consolidated net sales from FY2017 to FY2018.";
  if (prefillQuestion) question.value = prefillQuestion;

  const btnBar = el(form, "div", null, "btn-row");
  const output = el(center, "div", null, "stack");

  let last = null, revision = 0, busy = false;
  const session = (typeof crypto !== "undefined" && crypto.randomUUID) ? crypto.randomUUID() : "demo-" + Date.now();

  const statusMeta = el(form, "div", `当前会话 session_id = ${session.slice(0, 8)}… · revision = 0`, "muted");
  statusMeta.style.fontSize = "12px";

  function renderLiveHelp() {
    drawer.replaceChildren();
    el(drawer, "h3", "本机服务启动与容错说明", "tg-card-title");
    const info = el(drawer, "div", null, "callout-info");
    info.textContent = "在仓库根目录配置好 RAGFlow 与模型桥环境变量后启动 FastAPI，即可在此现场发包测试真实 LangGraph 工具调用与多轮续接。";
    el(drawer, "pre", "uvicorn timeguard.server.app:create_app --factory --host 127.0.0.1 --port 8000", "tg-excerpt");
    table(drawer, [
      ["HTTP 状态码", "工程容错机制"],
      ["200 OK", "返回答案、操作数 facts、trace 与 SQLite 新 revision"],
      ["409 Conflict", "同 request_id 不同输入拦截 / 会话 revision 乐观锁冲突"],
      ["429 Too Many", "超出并发容量限制（含 Retry-After 头）"],
      ["503 Unavailable", "上游连续失败 3 次触发熔断冷却，到期放行单请求探测"],
      ["502 / 504", "上游超时或未通过原文核验，不写入脏会话状态"]
    ]);
  }
  renderLiveHelp();

  async function send(action) {
    if (busy) return;
    busy = true;
    try {
      const url = new URL(address.value);
      if (!["localhost", "127.0.0.1"].includes(url.hostname) || !["http:", "https:"].includes(url.protocol)) {
        throw Error("安全限制：仅允许连接 localhost 或 127.0.0.1 本机服务地址");
      }
      const metrics = action === "metrics";
      if (action === "new") {
        if (!question.value.trim()) throw Error("请输入要提问的财报问题");
        last = {
          session_id: session,
          request_id: (typeof crypto !== "undefined" && crypto.randomUUID) ? crypto.randomUUID() : "req-" + Date.now(),
          revision,
          question: question.value.trim(),
          as_of: date.value || null
        };
      }
      if (!metrics && !last) throw Error("请先发送一次请求，再测试同 request_id 幂等重放");
      const res = await fetch(url.origin + (metrics ? "/metrics" : "/turn"), metrics ? {} : {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(last)
      });
      if (!res.ok) {
        const msgMap = { 409: "会话版本或幂等键冲突", 429: "并发容量已满", 503: "上游熔断冷却中", 502: "上游响应未通过原文核验", 504: "上游超时" };
        throw Error(`${res.status} · ${msgMap[res.status] || "服务请求失败"}`);
      }
      const result = await res.json();
      output.replaceChildren();
      if (metrics) {
        const mCard = el(output, "section", null, "tg-card");
        el(mCard, "h3", "FastAPI 服务运行指标 (/metrics)", "tg-card-title");
        table(mCard, [
          ["总请求数", "错误数", "限流/熔断拒绝", "在途请求", "连续错误", "累计 Token"],
          [String(result.requests), String(result.errors), String(result.rejected), String(result.in_flight), String(result.consecutive_errors), fmtNum(result.total_tokens)]
        ]);
        return;
      }
      revision = result.revision;
      statusMeta.textContent = `当前会话 session_id = ${session.slice(0, 8)}… · revision = ${revision} · request_id = ${result.request_id.slice(0, 8)}…`;

      const uBubble = el(output, "div", null, "chat-user");
      el(uBubble, "div", `revision ${revision - 1} → ${revision}${result.as_of ? " · as_of=" + result.as_of : ""}`, "chat-user-meta");
      el(uBubble, "div", last.question);

      const aBubble = el(output, "div", null, "chat-assistant");
      const aHead = el(aBubble, "div", null, "row-between");
      const aLeft = el(aHead, "div", null, "btn-row");
      el(aLeft, "strong", "FastAPI 实时返回");
      pill(aLeft, result.status === "answered" ? "计算完成" : "追问澄清", result.status === "answered" ? "ok" : "warn");
      if (result.elapsed_seconds != null) pill(aHead, `${result.elapsed_seconds}s`, "base");

      if ((result.trace || []).length) {
        const strip = el(aBubble, "div", null, "tg-trace-strip");
        el(strip, "strong", "LangGraph 实际执行轨迹");
        const steps = el(strip, "div", null, "tg-trace-steps");
        result.trace.forEach((ev, idx) => {
          const chip = el(steps, "span", null, "tg-trace-chip");
          pill(chip, String(idx + 1), "brand");
          el(chip, "span", ev.stage || String(ev));
        });
      }

      const body = el(aBubble, "div", null, "ans-body");
      body.innerHTML = window.renderFinancialAnswer(result.answer || "");

      if ((result.facts || []).length) {
        const calc = el(aBubble, "div", null, "tg-calc-card");
        el(calc, "strong", `已核验操作数（${result.facts.length} 项）`);
        table(calc, [
          ["指标行", "年份/期间", "原文数值", "单位", "报告名"],
          ...result.facts.map(f => [f.row_label || "—", `${f.year} ${f.period}`, f.number, `${f.currency} ${f.scale}`, f.document_name || "—"])
        ]);
      }

      drawer.replaceChildren();
      el(drawer, "h3", "实时返回元数据与原文摘录", "tg-card-title");
      if ((result.facts || []).length) {
        for (const f of result.facts) {
          pill(drawer, `${f.year} · ${f.number}`, "calc");
          el(drawer, "pre", f.quote || "(无原句)", "tg-excerpt");
        }
      } else {
        detail(drawer, "查看完整响应 JSON", result);
      }
    } catch (e) {
      output.replaceChildren();
      const err = el(output, "div", null, "live-error");
      err.textContent = e instanceof TypeError
        ? "未检测到本机 FastAPI 服务（或端口未启动）。可直接切回「离线实录演示」模式，或先在本地启动 uvicorn 服务。"
        : e.message;
    } finally {
      busy = false;
    }
  }

  button(btnBar, "发送提问 (/turn)", () => send("new"), "tg-btn tg-btn-primary");
  button(btnBar, "重发同 request_id（测试幂等）", () => send("retry"), "tg-btn");
  button(btnBar, "查看 /metrics", () => send("metrics"), "tg-btn");
}

function renderDecimalScenario(center, drawer) {
  const trial = (bench.calculation.http_trial && bench.calculation.http_trial.rows && bench.calculation.http_trial.rows[0]) || null;
  const f12 = bench.checks.F12 || {};
  const f13 = bench.checks.F13 || {};

  const uBubble = el(center, "div", null, "chat-user");
  el(uBubble, "div", "场景剧本 03 · LangGraph + Pydantic + Decimal 确定性计算（F12 / F13）", "chat-user-meta");
  el(uBubble, "div", "For 3M compute the growth in consolidated net sales from FY2017 to FY2018. Use the selected financial data table.");

  const aBubble = el(center, "div", null, "chat-assistant");
  const head = el(aBubble, "div", null, "row-between");
  const hLeft = el(head, "div", null, "btn-row");
  el(hLeft, "strong", "TimeGuard 财报计算 Agent");
  pill(hLeft, "F12 实测核验通过", "ok");
  pill(hLeft, `真实算式：${bench.calculation.answer}`, "calc");
  if (trial) pill(head, `HTTP 端到端 ${trial.seconds.toFixed(2)}s · ${fmtNum(trial.usage?.total_tokens)} tokens`, "base");

  // 真实 6 步 LangGraph 轨迹条
  const traceSteps = (trial && trial.trace) || ["范围", "检索", "工具选择", "原文回读", "原文回读", "计算结果"];
  const strip = el(aBubble, "div", null, "tg-trace-strip");
  const sTop = el(strip, "div", null, "row-between");
  el(sTop, "strong", `LangGraph 真实执行轨迹（${traceSteps.length} 步 · ${trial ? "来自 agentic-app-http 实测" : "标准链路"}）`);
  if (trial?.usage?.prompt_tokens_details?.cached_tokens) {
    pill(sTop, `提示词缓存命中 ${fmtNum(trial.usage.prompt_tokens_details.cached_tokens)} tokens`, "brand");
  }
  const stepsBox = el(strip, "div", null, "tg-trace-steps");
  traceSteps.forEach((name, idx) => {
    const chip = el(stepsBox, "span", null, "tg-trace-chip");
    pill(chip, String(idx + 1), idx >= 3 ? "calc" : "brand");
    el(chip, "span", name);
  });

  // 逐行 Operand 核验表
  const calcCard = el(aBubble, "div", null, "tg-calc-card");
  const cTop = el(calcCard, "div", null, "row-between");
  el(cTop, "strong", "逐行 Operand 原文核验与 Decimal 确定性计算");
  pill(cTop, `目标精度 ${f12.growth_percent || "3.5000"}%`, "ok");
  const formula = el(calcCard, "div", `${bench.calculation.answer}  （预期精确值 ${f12.growth_percent || "3.5000"}%）`, "tg-calc-formula");
  formula.style.margin = "8px 0 10px";

  table(calcCard, [
    ["操作数角色", "稳定块 ID", "原文指标行", "年份/期间", "原文数值", "币种与单位", "程序二次核验项"],
    ...DECIMAL_DEMO_OPERANDS.map(op => [
      op.role,
      op.chunk_id,
      op.row_label,
      `${op.year} ${op.period}`,
      op.number,
      `${op.currency} · ${op.scale}`,
      op.checks.join(" ✓；") + " ✓"
    ])
  ]);

  // 交互式 F13 误口径拦截模拟器
  const guardCard = el(aBubble, "div", null, "tg-card");
  guardCard.style.padding = "14px 16px";
  el(guardCard, "strong", "交互式 F13 防幻觉拦截演练（切换不同异常输入）");
  const seg = el(guardCard, "div", null, "seg-bar");
  seg.style.margin = "8px 0 10px";
  const verdictBox = el(guardCard, "div");
  let activeGuard = "pass";

  function paintGuard() {
    for (const b of seg.children) {
      const on = b.dataset.key === activeGuard;
      b.classList.toggle("active", on);
      b.setAttribute("aria-pressed", String(on));
    }
    const mode = DECIMAL_GUARD_MODES.find(m => m.key === activeGuard) || DECIMAL_GUARD_MODES[0];
    verdictBox.replaceChildren();
    verdictBox.className = mode.ok ? "callout-info" : "callout-warn";
    el(verdictBox, "strong", mode.title);
    const p1 = el(verdictBox, "p", mode.detail);
    p1.style.margin = "4px 0";
    const resP = el(verdictBox, "div", mode.result, "mono");
    resP.style.fontWeight = "700";
  }
  for (const mode of DECIMAL_GUARD_MODES) {
    const b = button(seg, mode.label, () => { activeGuard = mode.key; paintGuard(); }, "seg-btn");
    b.dataset.key = mode.key;
  }
  paintGuard();

  // 右侧抽屉展示 r1-final.json 与 F12/F13 核验档案
  drawer.replaceChildren();
  el(drawer, "h3", "计算证据与会话验收档案", "tg-card-title");
  const dPills = el(drawer, "div", null, "btn-row");
  pill(dPills, "3M_2018_10K", "base");
  pill(dPills, `块 ${f12.source_sha256 ? bench.calculation.check.reference_chunk : "ddf0478121f5a2df"}`, "calc");
  pill(dPills, `F13 拦截 ${f13.assertion_cases || 17} 项全过`, "ok");

  el(drawer, "p", "r1-final.json 三轮真实回环会话记录：", "muted");
  const states = bench.calculation.states || ["clarify", "clarify", "answered"];
  const answers = bench.calculation.answers || [];
  table(drawer, [
    ["轮次", "状态", "返回结果"],
    ...states.map((st, i) => [`第 ${i + 1} 轮`, st === "answered" ? "已计算 (answered)" : "拦截追问 (clarify)", answers[i] || "—"])
  ]);
  el(drawer, "p", `参考块 SHA-256：${bench.calculation.check?.reference_content_sha256 || f12.source_sha256 || "—"}`, "muted");
  el(drawer, "p", `同 request_id 幂等重放验证：${bench.calculation.same_request_replay ? "已验证通过" : "未通过"}`, "muted");
}

function renderTimeScenario(center, drawer) {
  const card = el(center, "section", null, "tg-card");
  el(card, "h2", "历史披露日时间旅行（TimeGuard as_of 门控）", "tg-card-title");
  el(card, "p", "将「数据所属财年」与「SEC 实际公开披露日」严格分离。切换截止日期，实时观察哪些财报允许检索、哪些因尚未公开而被拦截。", "tg-card-sub");

  const ctrlRow = el(card, "div", null, "btn-row");
  ctrlRow.style.margin = "12px 0";
  const dateLbl = el(ctrlRow, "label", "选择历史截止日 as_of：", "tg-param-group");
  const date = el(dateLbl, "input", null, "tg-input");
  date.type = "date";
  date.value = bench.checks.F04.after;

  const presets = [
    [bench.checks.F04.before_or_as_of, "2019-02-06 · 3M 披露前一日"],
    [bench.checks.F04.after, "2019-02-07 · 3M 披露当日"],
    [bench.checks.F05.after, "2023-02-08 · 3M FY2022 披露日"],
    ["2018-03-31", "2018-03-31 · Walmart 重列边界"],
    ["2018-07-26", "2018-07-26 · Nike 重列边界"],
    ["2022-08-04", "2022-08-04 · JPMorgan 重列边界"],
    ["2023-05-26", "2023-05-26 · PepsiCo 事件日"],
    ["2023-05-30", "2023-05-30 · PepsiCo 披露日"]
  ];
  const coreCompanies = new Set(["3M", "PepsiCo", "Johnson & Johnson", "Walmart", "Nike", "JPMorgan"]);
  let showAllCompanies = false;
  const presetBar = el(card, "div", null, "seg-bar");
  const scopeRow = el(card, "div", null, "row-between");
  scopeRow.style.marginTop = "10px";
  const scopeLabel = el(scopeRow, "span", "公司范围显示（上方汇总始终统计全部 84 份财报）：", "muted");
  scopeLabel.style.fontSize = "12px";
  const scopeBar = el(scopeRow, "div", null, "seg-bar");
  const box = el(card, "div", null, "cutoff-box");
  box.style.marginTop = "10px";
  const groupsWrap = el(card, "div", null, "stack inc-groups-scroll");
  groupsWrap.style.marginTop = "12px";

  function update() {
    const cutoff = date.value;
    for (const b of presetBar.children) {
      const on = b.dataset.day === cutoff;
      b.classList.toggle("active", on);
      b.setAttribute("aria-pressed", String(on));
    }
    for (const b of scopeBar.children) {
      const on = (b.dataset.scope === "all") === showAllCompanies;
      b.classList.toggle("active", on);
      b.setAttribute("aria-pressed", String(on));
    }
    const rows = visibleFilings(dates, cutoff);
    const allowedCount = rows.filter(r => r[2] === "允许").length;

    box.replaceChildren();
    let explain = `当前截止日 as_of = ${cutoff || "未限制"}：共 ${rows.length} 份已核验 SEC 台账文档，允许检索 ${allowedCount} 份、拦截 ${rows.length - allowedCount} 份。`;
    if (cutoff === "2019-02-06") explain += " 3M FY2018 10-K 实际于 2019-02-07 提交，早一天自动排除以防未来信息泄漏（对应 F03）。";
    else if (cutoff === "2019-02-07") explain += " 披露当日立即纳入 3M FY2018 10-K，同时排除可能重列历史的 2022/2023 财报（对应 F04）。";
    else if (cutoff === "2018-03-31") explain += " Walmart 重列边界：仅纳入 2018-03-30 披露的 2018 年报，拦截后续重列历史旧账的 2019/2020 年报。";
    else if (cutoff === "2018-07-26") explain += " Nike 重列边界：2018 财年报于 2018-07-25 披露后可见，拦截 2019/2021/2023 重列版本。";
    else if (cutoff === "2022-08-04") explain += " JPMorgan 重列边界：2022Q2 季报（2022-08-03 披露）可见，2023 年年报尚未披露，禁止未来重列混用。";
    else if (cutoff === "2023-05-26") explain += " 百事信贷协议虽发生于 2023-05-26（event_date），但 8-K 于 2023-05-30 才公开披露，当日尚未可见！";
    else if (cutoff === "2023-05-30") explain += " 2023-05-30 起 PEPSICO_2023_8K 正式公开并进入可检索范围。";
    el(box, "strong", explain);

    groupsWrap.replaceChildren();
    const byCompany = new Map();
    for (const r of rows) {
      if (!showAllCompanies && !coreCompanies.has(r[3])) continue;
      if (!byCompany.has(r[3])) byCompany.set(r[3], []);
      byCompany.get(r[3]).push(r);
    }
    for (const [comp, items] of byCompany) {
      const gCard = el(groupsWrap, "div", null, "tg-check-group");
      el(gCard, "strong", `${comp}（${items.length} 份）`);
      const pills = el(gCard, "div", null, "tg-check-chips");
      for (const [doc, pub, st, , ev] of items) {
        const sp = el(pills, "span", `${st === "允许" ? "✓" : "✗"} ${doc} (披露 ${pub}${ev ? ` · 事件 ${ev}` : ""})`, st === "允许" ? "doc-pill-allow" : "doc-pill-block");
        sp.title = `实际披露日：${pub}`;
      }
    }

    drawer.replaceChildren();
    el(drawer, "h3", `SEC EDGAR 披露日台账核验（${rows.length} 份）`, "tg-card-title");
    el(drawer, "p", "数据源：configs/filing_dates.json（全量绑定 accession / PDF SHA-256）", "muted");
    table(drawer, [["财报文档", "实际披露日", "事件日", "状态"], ...rows.map(([doc, pub, st, , ev]) => [doc, pub, ev || "—", st])]);
  }

  for (const [day, label] of presets) {
    const b = button(presetBar, label, () => { date.value = day; update(); }, "seg-btn");
    b.dataset.day = day;
  }
  for (const [scKey, scLabel] of [["core", "精选 6 家核心公司"], ["all", `全部 32 家公司 (${Object.keys(dates).length} 份)`]]) {
    const sb = button(scopeBar, scLabel, () => { showAllCompanies = scKey === "all"; update(); }, "seg-btn");
    sb.dataset.scope = scKey;
  }
  date.oninput = update;
  update();
}

function ask(p) {
  const work = el(main, "div", null, "tg-workbench");
  const rail = el(work, "aside", null, "tg-wb-rail");
  const center = el(work, "section", null, "tg-wb-main");
  const drawer = el(work, "aside", null, "tg-wb-drawer");

  const id = p.get("q");
  const currentQ = questions.find(q => q.id === id) || questions.find(q => q.id.endsWith("02024"));
  const activeKey = (id === "time" || id === "decimal") ? id : currentQ.id.slice(-5);

  // 左栏：6 个面试剧本卡片 + 150 题检索
  const rHead = el(rail, "div", null, "row-between");
  el(rHead, "strong", "面试精选演示剧本");
  pill(rHead, `${scenarios.length} 场景`, "brand");

  const presetList = el(rail, "div", null, "preset-list");
  for (const sc of scenarios) {
    const card = el(presetList, "button", null, "preset-card" + (activeKey === sc.id ? " active" : ""));
    card.type = "button";
    const top = el(card, "div", null, "row-between");
    el(top, "span", sc.title, "preset-title");
    pill(top, sc.tag, sc.tone);
    el(card, "span", sc.summary, "preset-sub");
    card.onclick = () => route("ask", "q", sc.qid);
  }

  const searchHead = el(rail, "div", null, "row-between");
  searchHead.style.marginTop = "6px";
  searchHead.style.paddingTop = "10px";
  searchHead.style.borderTop = "1px solid var(--line-1)";
  el(searchHead, "strong", "150 题公开题库搜索");
  const searchCount = el(searchHead, "span", "", "muted");
  searchCount.style.fontSize = "11.5px";

  const search = el(rail, "input", null, "tg-input");
  search.placeholder = "搜公司/中文别名/指标（如 养老金、02024）";
  const list = el(rail, "div", null, "results");

  function refresh() {
    list.replaceChildren();
    const raw = search.value.trim().toLowerCase();
    const kw = aliases[raw] || raw;
    const matched = questions.filter(q => (q.company + " " + q.q + " " + q.id).toLowerCase().includes(kw));
    searchCount.textContent = `${matched.length} 题`;
    for (const q of matched) {
      const btn = el(list, "button", null, "search-row" + (q.id === currentQ.id && activeKey !== "time" && activeKey !== "decimal" ? " active" : ""));
      btn.type = "button";
      const rowTop = el(btn, "div", null, "row-between");
      const meta = el(rowTop, "div", null, "btn-row");
      const dot = el(meta, "span", null, "verdict-dot " + (q.latest.answer_correct === true && q.latest.citation_support === true ? "ok" : q.latest.answer_correct === false || q.latest.citation_support === false ? "bad" : "unk"));
      dot.title = "6.2 完整版 D 联合判定";
      el(meta, "strong", `${q.company} · #${q.id.slice(-5)}`);
      if (q.latest.pdf_trigger) pill(rowTop, "PDF", "pdf");
      el(btn, "div", q.q, "search-row-q");
      btn.onclick = () => route("ask", "q", q.id);
    }
  }
  search.oninput = refresh;
  refresh();

  // 中栏顶栏参数控制条
  const paramBar = el(center, "div", null, "tg-param-bar");
  const modeGroup = el(paramBar, "label", "运行模式 ", "tg-param-group");
  const mode = el(modeGroup, "select", null, "tg-select");
  for (const label of ["离线实录演示（6.2 完整版 D）", "实时直连本机 FastAPI (/turn)"]) el(mode, "option", label);
  const badgeBox = el(paramBar, "div", null, "btn-row");
  badgeBox.style.marginLeft = "auto";
  pill(badgeBox, "8,000 token 证据预算", "brand");

  function switchToLive(prefillQ, prefillAsOf) {
    mode.selectedIndex = 1;
    center.replaceChildren(paramBar);
    drawer.replaceChildren();
    livePanel(center, drawer, prefillQ, prefillAsOf);
  }
  mode.onchange = () => {
    if (mode.selectedIndex === 1) switchToLive("", "");
    else render();
  };

  if (id === "time") {
    renderTimeScenario(center, drawer);
    return;
  }
  if (id === "decimal") {
    renderDecimalScenario(center, drawer);
    return;
  }

  // 标准 150 题三栏对话呈现
  const q = currentQ;
  const g = q.latest;
  const spot = bench.spotlights[q.id];

  const uBubble = el(center, "div", null, "chat-user");
  el(uBubble, "div", `${q.company} · FB-${q.id.slice(-5)} · 原始提问`, "chat-user-meta");
  el(uBubble, "div", q.q);

  const aBubble = el(center, "div", null, "chat-assistant");
  const aHead = el(aBubble, "div", null, "row-between");
  const aLeft = el(aHead, "div", null, "btn-row");
  el(aLeft, "strong", "TimeGuard-RAG 完整版 D");
  verdictPill(aLeft, "答对", g.answer_correct);
  verdictPill(aLeft, "引用支持", g.citation_support);
  if (g.pdf_pages.length) pill(aLeft, `PDF 回读 ${g.pdf_pages.length} 页`, "pdf");
  else if (g.pdf_trigger) pill(aLeft, "PDF 触发未送达", "warn");
  link(aHead, "开发者 6 步对比 ↗", replay(q.id), "tg-btn tg-btn-sm");

  // 五组对比微缩带
  const armsAll = bench.arms[q.id];
  if (armsAll) {
    const miniBar = el(aBubble, "div", null, "btn-row");
    const miniLbl = el(miniBar, "span", "6.2 五组对照：", "muted");
    miniLbl.style.fontSize = "12px";
    for (const k of ["R", "A", "B", "C", "D"]) {
      const arm = armsAll[k];
      const okAll = arm.answer_correct === true && arm.citation_support === true;
      const badAny = arm.answer_correct === false || arm.citation_support === false;
      pill(miniBar, `${k} ${okAll ? "✓" : badAny ? "✗" : "?"}`, okAll ? "ok" : badAny ? "bad" : "warn");
    }
  }

  // 执行链路步骤条 + 单步演示动画
  const strip = el(aBubble, "div", null, "tg-trace-strip");
  const sTop = el(strip, "div", null, "row-between");
  el(sTop, "strong", `执行链路轨迹（补搜 ${g.search} 次 · 送达 PDF ${g.pdf_pages.length} 页）`);
  const demoBtn = button(sTop, "▶ 单步演示执行", null, "tg-btn tg-btn-sm");

  const stepsEl = el(strip, "div", null, "tg-trace-steps");
  const stepDefs = [
    ["1", "范围与公司锁定", "time"],
    ["2", "混合检索与期间重排", "base"],
    ["3", `缺项检查 · 补搜 ${g.search} 次`, "brand"],
    ["4", g.pdf_pages.length ? `PDF 回读 ${g.pdf_pages.map(x => "p." + x[1]).join("/")}` : "按需 PDF（跳过）", "pdf"],
    ["5", "实收引用映射核验", "calc"]
  ];
  const stepChips = stepDefs.map(([no, text, tone]) => {
    const ch = el(stepsEl, "span", null, "tg-trace-chip");
    pill(ch, no, tone);
    el(ch, "span", text);
    return ch;
  });

  if (spot) {
    const spCallout = el(aBubble, "div", null, "callout-info");
    el(spCallout, "strong", `复核亮点（${spot.comparison}）：`);
    el(spCallout, "span", spot.note);
  }

  const answer = el(aBubble, "article", null, "ans-body");
  answer.innerHTML = window.renderFinancialAnswer(q.answer || "本题没有可展示的回答。");

  demoBtn.onclick = async () => {
    demoBtn.disabled = true;
    answer.style.opacity = "0.25";
    for (const ch of stepChips) ch.classList.remove("is-active");
    for (const ch of stepChips) {
      ch.classList.add("is-active");
      await new Promise(done => setTimeout(done, 260));
    }
    answer.style.opacity = "1";
    demoBtn.disabled = false;
  };

  // CVS #05915 计算核验卡
  if (q.id.endsWith("05915")) {
    const calcCard = el(aBubble, "div", null, "tg-calc-card");
    const cHead = el(calcCard, "div", null, "row-between");
    el(cHead, "strong", "CVS Health FY2018 固定资产周转率复算核验");
    pill(cHead, "回读 2018 10-K 第 304–305 页", "pdf");
    el(calcCard, "div", "194,579 ÷ ((11,349 + 10,292) ÷ 2) = 194,579 ÷ 10,820.5 = 17.98x", "tg-calc-formula");
    table(calcCard, [
      ["财务操作数", "年份", "数值（百万美元）", "来源页码"],
      ["营业收入 (Total revenues)", "FY2018", "194,579", "CVSHEALTH_2018_10K 损益表"],
      ["期末净固定资产 (Net PP&E)", "FY2018", "11,349", "资产负债表 · 第 304 页"],
      ["期初净固定资产 (Net PP&E)", "FY2017", "10,292", "资产负债表 · 第 304 页"]
    ]);
  }

  // Amcor #01079 快捷对比（早停 & 误差复盘）
  if (q.id.endsWith("01079")) {
    const quick = el(aBubble, "div", null, "btn-row");
    const ql = el(quick, "span", "同类边界与退步复盘跳转：", "muted");
    ql.style.fontSize = "12.5px";
    button(quick, "#00460 Best Buy（补搜早停省 PDF）", () => route("ask", "q", "financebench_id_00460"), "tg-btn tg-btn-sm");
    button(quick, "#00882 PepsiCo（协议到期日误差）", () => route("ask", "q", "financebench_id_00882"), "tg-btn tg-btn-sm");
    button(quick, "#07661 Block（缺千美元单位退步）", () => route("ask", "q", "financebench_id_07661"), "tg-btn tg-btn-sm");
  }

  // #00288 缺公司多轮追问续接
  if (q.id.endsWith("00288")) {
    const multi = el(center, "section", null, "tg-card");
    const mHead = el(multi, "div", null, "row-between");
    el(mHead, "strong", "多轮追问与会话续接演示（FastAPI revision 状态机）");
    pill(mHead, "Turn 1 · revision 0 → 1 · 零检索拦截", "warn");
    const mDesc = el(multi, "p", "题干仅问“从 FY2023 到 FY2024 Q2 现金及现金等价物是否下降”，未指定公司名称。系统禁止猜测并直接澄清，不浪费任何检索或模型调用。", "muted");
    mDesc.style.margin = "8px 0 12px";
    const followOut = el(multi, "div", null, "stack");
    button(multi, "模拟用户补充：Best Buy →", () => {
      followOut.replaceChildren();
      const u2 = el(followOut, "div", null, "chat-user");
      el(u2, "div", "Turn 2 · 用户补充缺失条件（revision = 1）", "chat-user-meta");
      el(u2, "div", "公司是 Best Buy。请继续回答：Did cash and cash equivalents decrease from FY2023 to Q2 FY2024?");

      const a2 = el(followOut, "div", null, "chat-assistant");
      const a2h = el(a2, "div", null, "row-between");
      el(a2h, "strong", "会话续接状态：已锁定公司范围 Best Buy");
      pill(a2h, "revision = 1 → 2 · 上下文拼接", "ok");
      el(a2, "p", "后端将前轮问题与用户补充的“Best Buy”拼接进入下一轮执行，仅允许检索 BESTBUY 财报并保留两轮引用回看。说明：6.2 冻结离线记录仅包含首轮；点击下方按钮可直接携带此续问进入实时 FastAPI 模式运行第二轮。");
      button(a2, "带入此续问切到实时 FastAPI 模式 →", () => switchToLive(`For Best Buy: ${q.q}`, ""), "tg-btn tg-btn-primary tg-btn-sm");
    }, "tg-btn tg-btn-primary");
  }

  // 右侧常驻分屏：引用原文核验抽屉
  const sourceKeys = Object.keys(q.sources || {});
  function cite(n) {
    drawer.replaceChildren();
    const dHead = el(drawer, "div", null, "row-between");
    el(dHead, "h3", "引用原文核验抽屉", "tg-card-title");
    if (!sourceKeys.length) {
      pill(dHead, "无引用编号", "base");
      const info = el(drawer, "div", null, "callout-info");
      info.textContent = q.id.endsWith("00288")
        ? "本题因缺少公司名称在范围门控阶段即停止并请求澄清，未触发检索与引用。"
        : "本次回答未包含可点击的 [n] 引用编号。";
      return;
    }
    const s = q.sources[n];
    const fromPdf = s && g.pdf_pages.some(([doc, page]) => doc === s.doc && s.pages.includes(page));
    pill(dHead, fromPdf ? "来自按需 PDF 原页回读" : "来自检索索引原文", fromPdf ? "pdf" : "brand");

    const switcher = el(drawer, "div", null, "btn-row");
    for (const k of sourceKeys) {
      const btn = button(switcher, `引用 [${k}]`, () => cite(k), "seg-btn" + (k === n ? " active" : ""));
      btn.setAttribute("aria-pressed", String(k === n));
    }

    if (s) {
      const metaPills = el(drawer, "div", null, "btn-row");
      pill(metaPills, s.doc, "base");
      if ((s.pages || []).length) pill(metaPills, `第 ${s.pages.join("、")} 页`, "ok");
      const noticeP = el(drawer, "p", s.notice || "实收财报摘录。", "muted");
      noticeP.style.margin = "0";
      noticeP.style.fontSize = "12.5px";
      el(drawer, "pre", s.text || "(本次记录未保留该编号原文文本)", "tg-excerpt");
    } else {
      const warn = el(drawer, "div", null, "callout-warn");
      warn.textContent = `未找到编号 [${n}] 的实收原文映射，请从上方按钮切换其他引用。`;
    }
    for (const c of answer.querySelectorAll(".cite")) {
      c.classList.toggle("active", c.dataset.n === n);
    }
  }

  answer.onkeydown = e => {
    if (["Enter", " "].includes(e.key) && e.target.dataset.n) {
      e.preventDefault();
      cite(e.target.dataset.n);
    }
  };
  answer.onclick = e => {
    if (e.target.dataset.n) cite(e.target.dataset.n);
  };
  cite(sourceKeys[0] || "");
}
