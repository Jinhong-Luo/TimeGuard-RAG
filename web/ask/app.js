/* 离线演示只展示选中原题的历史回答。输入关键词时由用户选择题目。 */
(function () {
  "use strict";
  const questions = JSON.parse(document.getElementById("ask-data").textContent);
  const byId = new Map(questions.map(q => [q.id, q]));
  const get = id => document.getElementById(id);
  const replayPath = get("replay").getAttribute("href");
  if (questions[0]?.latest) get("batch").textContent = "6.2 完整版 · 离线实录";
  const examples = {
    financebench_id_01079: "AMCOR 三个财年有哪些重大收购？",
    financebench_id_02024: "Verizon 预计 2024 年支付多少退休福利？",
    financebench_id_05915: "CVS 的固定资产周转率如何复算？",
    financebench_id_00540: "AES 2022 财年存货周转了多少次？"
  };
  const aliases = {沃尔玛:"walmart",百事:"pepsico",亚马逊:"amazon",波音:"boeing",营收:"revenue",营业利润率:"operating",养老金:"pension",现金流:"cash",存货:"inventory"};
  const recent = [];
  let current;
  function button(label, css, select) {
    const el = document.createElement("button");
    el.type = "button"; el.className = css; el.textContent = label;
    el.addEventListener("click", select);
    return el;
  }
  function choice(q, css, label) {
    const el = button(label, css, () => navigate(q.id));
    const company = document.createElement("small");
    company.textContent = q.company;
    el.prepend(company);
    return el;
  }
  function find(text) {
    const tokens = text.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return questions.filter(q => {
      const content = [q.q, q.id, q.company, examples[q.id] || ""].join(" ").toLowerCase();
      return tokens.every(t => content.includes(t) || (aliases[t] && content.includes(aliases[t])));
    });
  }
  function results(submit) {
    const text = get("query").value.trim();
    const matches = find(text);
    if (submit && text && matches.length === 1) { navigate(matches[0].id); return; }
    const show = Boolean(text) || submit;
    get("matches").hidden = !show;
    get("count").textContent = matches.length ? "找到 " + matches.length + " 个问题" : "未收录这个问题，可换用公司名或指标查找。";
    get("results").replaceChildren(...(show ? matches.map(q => choice(q, "match", q.q)) : []));
  }
  function navigate(id) {
    const hash = id ? "#q=" + id : "";
    if (location.hash === hash) render();
    else location.hash = hash;
  }
  function openSource(n) {
    const source = current.sources[String(n)];
    get("source-title").textContent = "引用 [" + n + "]";
    get("document").textContent = source ? [source.doc, source.pages.length ? "第 " + source.pages.join("、") + " 页" : ""].filter(Boolean).join(" · ") : "";
    get("status").textContent = !source ? "本次记录无法定位这个引用编号。" : source.notice;
    get("excerpt").hidden = !source || !source.text;
    get("excerpt").textContent = source ? source.text : "";
    get("source").showModal();
  }
  function render() {
    const match = location.hash.match(/^#q=(financebench_id_\d+)$/);
    current = match ? byId.get(match[1]) : null;
    get("query").value = "";
    get("matches").hidden = true;
    get("welcome").hidden = get("examples").hidden = Boolean(current);
    get("conversation").hidden = !current;
    get("replay").href = replayPath + (current ? "#q=" + current.id : "");
    if (current) {
      const g = current.latest;
      get("assessment").hidden = !g;
      if (g) {
        const verdict = v => v === true ? "是" : v === false ? "否" : "未知";
        const pages = g.pdf_pages.map(([doc,page]) => doc + " 第 " + page + " 页");
        get("assessment").textContent = "独立模型盲评 · 答对：" + verdict(g.answer_correct) + " · 引用支持：" + verdict(g.citation_support) +
          "。原页回读：" + (pages.length ? pages.join("、") : g.pdf_trigger ? "已触发，未送达" : "未触发") + "。";
      }
      const index = recent.indexOf(current.id);
      if (index >= 0) recent.splice(index, 1);
      recent.unshift(current.id); recent.splice(8);
      get("company").textContent = current.company + " · 原始提问";
      get("question").textContent = current.q;
      get("answer").innerHTML = window.renderFinancialAnswer(current.answer || "本题没有可展示的历史回答。");
      const numbers = [...new Set([...get("answer").querySelectorAll(".cite")].map(c => c.dataset.n))];
      get("references").replaceChildren(...numbers.map(n => button("[" + n + "] " + (current.sources[n]?.doc || "出处待核"), "ref", () => openSource(n))));
      get("sources").hidden = !numbers.length;
      get("question").focus({preventScroll:true});
    }
    get("history").hidden = recent.length === 0;
    get("recent").replaceChildren(...recent.map(id => {
      const el = button(examples[id] || byId.get(id).q, "past", () => navigate(id));
      el.title = byId.get(id).q;
      el.setAttribute("aria-current", String(id === current?.id));
      return el;
    }));
    window.scrollTo(0, 0);
  }
  get("cards").replaceChildren(...Object.entries(examples).filter(([id]) => byId.has(id)).map(([id,title]) => choice(byId.get(id),"example",title)));
  get("query").addEventListener("input", () => results(false));
  get("form").addEventListener("submit", e => { e.preventDefault(); results(true); });
  get("new").addEventListener("click", () => { navigate(""); get("query").focus(); });
  get("answer").addEventListener("click", e => { const el = e.target.closest(".cite"); if (el) openSource(el.dataset.n); });
  get("answer").addEventListener("keydown", e => {
    if (e.target.matches(".cite") && ["Enter"," "].includes(e.key)) { e.preventDefault(); openSource(e.target.dataset.n); }
  });
  get("close").addEventListener("click", () => get("source").close());
  window.addEventListener("hashchange", render);
  render();
})();
