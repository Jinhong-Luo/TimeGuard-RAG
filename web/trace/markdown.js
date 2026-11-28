/* 两个离线页面共用的财报回答排版；先转义原文，再生成受限标签。 */
(function () {
  "use strict";
  var CITE = /\[(?:ID:)?([0-9]+)\]/g;
  function esc(s) {
    return String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }
  function inline(s) {
    var t = esc(s);
    t = t.replace(/`([^`]+)`/g, function (m, c) { return "<code>" + c + "</code>"; });
    t = t.replace(/\*\*([^*\n]+)\*\*/g, "<strong>$1</strong>");
    t = t.replace(CITE, function (m, n) { return '<span class="cite" data-n="' + n + '" role="button" tabindex="0">[' + n + "]</span>"; });
    return t;
  }
  function cellsOf(r) {
    return r.trim().replace(/^\|/, "").replace(/\|$/, "").split(/(?<!\\)\|/).map(function (c) { return c.trim().replace(/\\\|/g, "|"); });
  }
  function isSep(c) { return /^:?-{2,}:?$/.test(c); }
  function tableHtml(rows) {
    var body = rows.map(cellsOf).filter(function (cs) { return !cs.every(isSep); });
    if (!body.length) return "";
    var w = body[0].length, out = '<div class="tw"><table><thead><tr>';
    body[0].forEach(function (c) { out += "<th>" + inline(c) + "</th>"; });
    out += "</tr></thead><tbody>";
    body.slice(1).forEach(function (r) {
      out += "<tr>";
      for (var i = 0; i < w; i++) out += "<td>" + inline(r[i] || "") + "</td>";
      out += "</tr>";
    });
    return out + "</tbody></table></div>";
  }
  function md(src) {
    var lines = String(src || "").replace(/\r\n?/g, "\n").split("\n"), out = [], para = [], i = 0, m;
    function flush() { if (para.length) { out.push("<p>" + para.map(inline).join("<br>") + "</p>"); para = []; } }
    // 表格行:一行里至少两个竖线,首尾的竖线可以省略(模型的输出两种写法都有)。只有一个竖线的多半是正文里的"a | b",不当表格。
    function isRow(l) {
      var cells = l.trim().replace(/^\|/, "").replace(/\|$/, "").split("|").map(function (c) { return c.trim(); });
      return cells.length >= 3 && cells.filter(Boolean).length >= 2;
    }
    while (i < lines.length) {
      var line = lines[i];
      if (!line.trim()) { flush(); i++; continue; }
      if (isRow(line)) { flush(); var rows = []; while (i < lines.length && isRow(lines[i])) rows.push(lines[i++]); out.push(tableHtml(rows)); continue; }
      if ((m = line.match(/^\s{0,3}(#{1,6})\s+(.*)$/))) { flush(); out.push("<h4>" + inline(m[2]) + "</h4>"); i++; continue; }
      if (/^\s*([-*•]|\d+[.)])\s+/.test(line)) {
        flush();
        var ordered = /^\s*\d+[.)]\s+/.test(line), items = [];
        while (i < lines.length && (m = lines[i].match(/^\s*(?:([-*•])|(\d+[.)]))\s+(.*)$/))) { items.push("<li>" + inline(m[3]) + "</li>"); i++; }
        out.push(ordered ? "<ol>" + items.join("") + "</ol>" : "<ul>" + items.join("") + "</ul>");
        continue;
      }
      para.push(line.trim()); i++;
    }
    flush();
    return out.join("");
  }

  window.renderFinancialAnswer = md;
})();
