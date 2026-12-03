/* TimeGuard-RAG · 纯离线 SVG 实验可视化图表（零外部依赖） */
const ARM_META = {
  R: { label: "R · 上游原版", color: "#64748b", short: "R 原生" },
  A: { label: "A · 项目基础版", color: "#94a3b8", short: "A 基础" },
  B: { label: "B · 仅筛选补搜", color: "#0d9488", short: "B 筛选" },
  C: { label: "C · 仅PDF回读", color: "#d97706", short: "C PDF" },
  D: { label: "D · 完整版", color: "#0f766e", short: "D 完整" }
};

const PAIR_META = {
  DR: "D − R · 完整 vs 原生",
  CA: "C − A · +PDF（无筛选）",
  DB: "D − B · +PDF（已筛选）",
  BA: "B − A · +筛选（无PDF）",
  DC: "D − C · +筛选（有PDF）",
  AR: "A − R · 基础 vs 原生"
};

const COST_AXIS_META = {
  "耗时中位秒": { label: "单题作答中位耗时（秒，含桥接与并发）", short: "中位耗时 (秒)", fmt: v => Math.round(v) + "s" },
  input: { label: "作答累计输入 Token（百万）", short: "输入 Token", fmt: v => (v / 1e6).toFixed(1) + "M" },
  pages: { label: "累计送达 PDF 物理原页数（页）", short: "送达 PDF 页", fmt: v => Math.round(v) + "页" }
};

function experimentChart(kind, subset, axis) {
  const NS = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(NS, "svg");
  svg.setAttribute("role", "img");
  svg.style.display = "block";
  svg.style.width = "100%";
  svg.style.height = "auto";
  function draw(tag, attrs, label) {
    const node = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
    if (label != null) node.textContent = label;
    svg.append(node);
    return node;
  }

  const arms = ["R", "A", "B", "C", "D"].filter(k => subset.各组[k]).map(k => [k, subset.各组[k]]);

  if (kind === "bars") {
    svg.setAttribute("viewBox", "0 0 680 272");
    svg.setAttribute("aria-label", "五组配对消融联合达标与答案正确对比柱状图");
    draw("rect", { x: 132, y: 10, width: 12, height: 10, rx: 3, fill: "#0f766e" });
    draw("text", { x: 149, y: 19, "font-size": 11.5, "font-weight": 600, fill: "#334155" }, "答对且引用支持（联合达标）");
    draw("rect", { x: 332, y: 10, width: 12, height: 10, rx: 3, fill: "#cbd5e1" });
    draw("text", { x: 349, y: 19, "font-size": 11.5, "font-weight": 600, fill: "#64748b" }, "仅答案正确");

    const x0 = 132, plotW = 398, yTop = 34, rowH = 44;
    for (const pct of [0, 25, 50, 75, 100]) {
      const gx = x0 + (plotW * pct) / 100;
      draw("line", { x1: gx, x2: gx, y1: yTop, y2: yTop + arms.length * rowH - 6, stroke: pct ? "#e2e8f0" : "#cbd5e1", "stroke-dasharray": pct ? "3 3" : "" });
      draw("text", { x: gx, y: yTop + arms.length * rowH + 10, "text-anchor": "middle", "font-size": 10.5, fill: "#64748b", "font-family": "monospace" }, pct + "%");
    }

    arms.forEach(([key, a], i) => {
      const meta = ARM_META[key] || { label: key, color: "#0f766e" };
      const y = yTop + i * rowH + 6;
      const jointPct = (100 * a.联合达标) / a.题数;
      const ansPct = (100 * a.答对) / a.题数;
      draw("text", { x: x0 - 10, y: y + 15, "text-anchor": "end", "font-size": 12.5, "font-weight": key === "D" ? 700 : 600, fill: key === "D" ? "#0f766e" : "#1e293b" }, meta.label);
      draw("rect", { x: x0, y: y + 1, width: plotW, height: 11, rx: 5.5, fill: "#f1f5f9" });
      draw("rect", { x: x0, y: y + 15, width: plotW, height: 8, rx: 4, fill: "#f1f5f9" });
      draw("rect", { x: x0, y: y + 1, width: Math.max(4, (plotW * a.联合达标) / a.题数), height: 11, rx: 5.5, fill: meta.color });
      draw("rect", { x: x0, y: y + 15, width: Math.max(4, (plotW * a.答对) / a.题数), height: 8, rx: 4, fill: "#cbd5e1" });
      draw("text", { x: x0 + plotW + 10, y: y + 11, "font-size": 12, "font-weight": 700, fill: key === "D" ? "#0f766e" : "#0f172a", "font-family": "monospace" }, `${a.联合达标}/${a.题数} (${jointPct.toFixed(1)}%)`);
      draw("text", { x: x0 + plotW + 10, y: y + 24, "font-size": 10.5, fill: "#64748b", "font-family": "monospace" }, `答对 ${a.答对} (${ansPct.toFixed(1)}%)`);
    });
    return svg;
  }

  if (kind === "forest") {
    svg.setAttribute("viewBox", "0 0 700 282");
    svg.setAttribute("aria-label", "配对净增与 95% 置信区间森林图");
    const order = ["DR", "CA", "DB", "BA", "DC", "AR"].filter(k => subset.配对[k]);
    const pairs = order.map(k => [k, subset.配对[k]]);
    const totalN = arms[0][1].题数;
    const allVals = pairs.flatMap(([, p]) => p.joint.百分点区间);
    const minV = Math.min(-25, Math.floor((Math.min(...allVals) - 5) / 10) * 10);
    const maxV = Math.max(60, Math.ceil((Math.max(...allVals) + 5) / 10) * 10);
    const x0 = 176, plotW = 302, yTop = 26, rowH = 36;
    const xOf = v => x0 + ((v - minV) / (maxV - minV)) * plotW;

    const step = maxV - minV > 90 ? 20 : 15;
    for (let v = Math.ceil(minV / step) * step; v <= maxV; v += step) {
      const gx = xOf(v);
      const isZero = v === 0;
      draw("line", { x1: gx, x2: gx, y1: yTop - 6, y2: yTop + pairs.length * rowH - 6, stroke: isZero ? "#475569" : "#e2e8f0", "stroke-width": isZero ? 1.5 : 1, "stroke-dasharray": isZero ? "4 3" : "2 3" });
      draw("text", { x: gx, y: yTop + pairs.length * rowH + 10, "text-anchor": "middle", "font-size": 10.5, "font-weight": isZero ? 700 : 400, fill: isZero ? "#334155" : "#64748b", "font-family": "monospace" }, (v > 0 ? "+" : "") + v + "pp");
    }
    draw("text", { x: x0 + plotW / 2, y: 270, "text-anchor": "middle", "font-size": 11, fill: "#64748b" }, "联合达标率配对差值与 95% Bootstrap 置信区间（4,000 次重采样）");

    pairs.forEach(([key, p], i) => {
      const y = yTop + i * rowH + 12;
      const [lo, hi] = p.joint.百分点区间;
      const point = (100 * p.joint.净增) / totalN;
      const crossesZero = lo <= 0 && hi >= 0;
      const color = key === "DB" ? "#d97706" : crossesZero ? "#64748b" : point > 0 ? "#0f766e" : "#be123c";

      if (i % 2 === 0) draw("rect", { x: 4, y: y - 16, width: 692, height: rowH, rx: 6, fill: "#f8fafc" });
      draw("text", { x: 164, y: y + 4, "text-anchor": "end", "font-size": 12, "font-weight": 650, fill: "#1e293b" }, PAIR_META[key] || key);
      draw("line", { x1: xOf(lo), x2: xOf(hi), y1: y, y2: y, stroke: color, "stroke-width": 3.5, "stroke-linecap": "round" });
      draw("line", { x1: xOf(lo), x2: xOf(lo), y1: y - 5, y2: y + 5, stroke: color, "stroke-width": 1.8 });
      draw("line", { x1: xOf(hi), x2: xOf(hi), y1: y - 5, y2: y + 5, stroke: color, "stroke-width": 1.8 });
      draw("circle", { cx: xOf(point), cy: y, r: 5.5, fill: color, stroke: "#ffffff", "stroke-width": 2 });

      const sign = p.joint.净增 > 0 ? "+" : "";
      const tag = p.joint.退步 === 0 && p.joint.净增 > 0 ? " · 零退步" : crossesZero && key === "DC" ? " · 含零" : "";
      draw("text", { x: 492, y: y - 1, "font-size": 11, "font-weight": 700, fill: color, "font-family": "monospace" }, `${sign}${p.joint.净增} 题 (${p.joint.救回}↑/${p.joint.退步}↓)${tag}`);
      draw("text", { x: 492, y: y + 12, "font-size": 10.5, fill: "#64748b", "font-family": "monospace" }, `[${lo.toFixed(1)}, ${hi.toFixed(1)}] pp`);
    });
    return svg;
  }

  // kind === "cost": Pareto 散点图
  svg.setAttribute("viewBox", "0 0 680 274");
  svg.setAttribute("aria-label", "五组联合达标率与成本权衡散点图");
  const axisMeta = COST_AXIS_META[axis] || { label: axis, fmt: v => String(v) };
  const x0 = 56, y0 = 18, plotW = 592, plotH = 196;
  draw("rect", { x: x0, y: y0, width: plotW, height: plotH, rx: 8, fill: "#f8fafc", stroke: "#e2e8f0" });

  const xVals = arms.map(([, a]) => Number(a[axis] || 0));
  const rawMaxX = Math.max(1, ...xVals);
  const rawMinX = axis === "耗时中位秒" ? Math.max(0, Math.floor((Math.min(...xVals) - 60) / 50) * 50) : 0;
  const maxX = rawMaxX * 1.12;
  const maxY = Math.min(100, Math.max(70, Math.ceil((Math.max(...arms.map(([, a]) => (100 * a.联合达标) / a.题数)) + 14) / 10) * 10));

  const xOf = v => x0 + 24 + ((v - rawMinX) / Math.max(1e-6, maxX - rawMinX)) * (plotW - 60);
  const yOf = pct => y0 + plotH - 16 - (pct / maxY) * (plotH - 32);

  for (let p = 0; p <= maxY; p += 20) {
    const gy = yOf(p);
    draw("line", { x1: x0, x2: x0 + plotW, y1: gy, y2: gy, stroke: "#e2e8f0", "stroke-dasharray": "3 3" });
    draw("text", { x: x0 - 8, y: gy + 4, "text-anchor": "end", "font-size": 10.5, fill: "#64748b", "font-family": "monospace" }, p + "%");
  }
  for (let i = 0; i <= 4; i++) {
    const v = rawMinX + ((maxX - rawMinX) * i) / 4;
    const gx = xOf(v);
    draw("line", { x1: gx, x2: gx, y1: y0, y2: y0 + plotH, stroke: "#eef2f6", "stroke-dasharray": "3 3" });
    draw("text", { x: gx, y: y0 + plotH + 16, "text-anchor": "middle", "font-size": 10.5, fill: "#64748b", "font-family": "monospace" }, axisMeta.fmt(v));
  }
  draw("text", { x: x0 + plotW / 2, y: 258, "text-anchor": "middle", "font-size": 11.5, "font-weight": 600, fill: "#475569" }, axisMeta.label);

  const pts = {};
  arms.forEach(([key, a]) => {
    const pct = (100 * a.联合达标) / a.题数;
    pts[key] = { x: xOf(Number(a[axis] || 0)), y: yOf(pct), pct, a };
  });

  if (pts.B && pts.D) {
    draw("path", { d: `M ${pts.B.x} ${pts.B.y} Q ${(pts.B.x + pts.D.x) / 2} ${Math.min(pts.B.y, pts.D.y) - 18} ${pts.D.x} ${pts.D.y}`, fill: "none", stroke: "#d97706", "stroke-width": 1.8, "stroke-dasharray": "4 3" });
  }
  if (pts.C && pts.D && axis === "pages") {
    draw("path", { d: `M ${pts.C.x} ${pts.C.y} L ${pts.D.x} ${pts.D.y}`, fill: "none", stroke: "#0f766e", "stroke-width": 1.6, "stroke-dasharray": "3 3" });
  }

  const offsets = {
    R: { dx: 12, dy: -6, anchor: "start" },
    A: { dx: 12, dy: 14, anchor: "start" },
    B: { dx: 0, dy: 21, anchor: "middle" },
    C: { dx: -12, dy: -8, anchor: "end" },
    D: { dx: -12, dy: -12, anchor: "end" }
  };
  if (axis === "pages") {
    offsets.R = { dx: 14, dy: -8, anchor: "start" };
    offsets.A = { dx: 14, dy: 12, anchor: "start" };
    offsets.B = { dx: 14, dy: -22, anchor: "start" };
    offsets.C = { dx: -10, dy: 18, anchor: "end" };
    offsets.D = { dx: 0, dy: -16, anchor: "middle" };
  }

  arms.forEach(([key]) => {
    const pt = pts[key];
    const meta = ARM_META[key] || { short: key, color: "#0f766e" };
    if (key === "D") {
      draw("circle", { cx: pt.x, cy: pt.y, r: 12, fill: "rgba(15,118,110,0.16)" });
    }
    draw("circle", { cx: pt.x, cy: pt.y, r: key === "D" ? 8 : 6.5, fill: meta.color, stroke: "#ffffff", "stroke-width": 2 });
    const off = offsets[key] || { dx: 10, dy: 4, anchor: "start" };
    let lx = pt.x + off.dx, anchor = off.anchor;
    if (lx > x0 + plotW - 95 && anchor === "start") { lx = pt.x - 12; anchor = "end"; }
    if (lx < x0 + 95 && anchor === "end") { lx = pt.x + 12; anchor = "start"; }
    const costText = axis === "pages" && pt.a.pages ? ` · ${pt.a.pages}页` : axis === "耗时中位秒" ? ` · ${Math.round(pt.a.耗时中位秒)}s` : "";
    draw("text", { x: lx, y: pt.y + off.dy, "text-anchor": anchor, "font-size": 11.5, "font-weight": key === "D" ? 700 : 600, fill: key === "D" ? "#0f766e" : "#1e293b" }, `${meta.short} ${pt.pct.toFixed(1)}%${costText}`);
  });
  return svg;
}
