/* qrisk 本地演示前端
 * 原则：
 * - 所有后端/用户数据一律用 textContent 写入，不拼 innerHTML（防 XSS）；
 * - 不使用 cookie / localStorage / sessionStorage / IndexedDB，页面无持久存储；
 * - 只调用同源 /scan，不访问任何第三方域。
 */
(function () {
  "use strict";

  var form = document.getElementById("scan-form");
  var input = document.getElementById("address");
  var submit = document.getElementById("submit");
  var statusBox = document.getElementById("status");
  var resultBox = document.getElementById("result");

  var riskLabelMap = {
    HIGH: "高风险",
    MEDIUM: "中风险",
    LOW: "低风险",
    UNKNOWN: "未知"
  };

  function el(id) {
    return document.getElementById(id);
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  function setStatus(text, kind) {
    statusBox.textContent = text;
    statusBox.className = "status" + (kind ? " " + kind : "");
    statusBox.hidden = !text;
  }

  function cell(tag, text, className) {
    var node = document.createElement(tag);
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (className) node.className = className;
    return node;
  }

  function buildTable(headers, rows, emptyText, className) {
    var wrap = document.createElement("div");
    if (!rows.length) {
      wrap.appendChild(cell("p", emptyText || "无", "empty"));
      return wrap;
    }
    var table = document.createElement("table");
    if (className) table.className = className;
    var thead = document.createElement("thead");
    var tr = document.createElement("tr");
    headers.forEach(function (h) { tr.appendChild(cell("th", h)); });
    thead.appendChild(tr);
    table.appendChild(thead);

    var tbody = document.createElement("tbody");
    rows.forEach(function (cols) {
      var row = document.createElement("tr");
      cols.forEach(function (c) {
        if (c && typeof c === "object" && c.nodeType) row.appendChild(c);
        else row.appendChild(cell("td", c));
      });
      tbody.appendChild(row);
    });
    table.appendChild(tbody);
    wrap.appendChild(table);
    return wrap;
  }

  function renderResult(data) {
    var badge = el("risk-badge");
    badge.textContent = "● " + (data.risk_label || riskLabelMap[data.risk] || data.risk);
    badge.className = "badge risk-" + data.risk;

    el("risk-meta").textContent =
      data.chain + " · " + data.address_type +
      " · 扫描 " + data.tx_scanned + " 笔交易" +
      (data.evidence_incomplete ? " · ⚠ 证据不完整" : "") ;

    // 概览
    var kv = el("kv");
    clear(kv);
    var facts = [
      ["地址", data.address],
      ["链", data.chain],
      ["地址类型", data.address_type],
      ["当前余额", data.balance_desc],
      ["暴露证据数", String((data.exposures || []).length)],
      ["扫描时间", data.scanned_at]
    ];
    facts.forEach(function (pair) {
      kv.appendChild(cell("dt", pair[0]));
      kv.appendChild(cell("dd", pair[1]));
    });

    // 判定依据
    var notes = el("notes");
    clear(notes);
    (data.notes || []).forEach(function (n) {
      notes.appendChild(cell("li", n));
    });
    if (!(data.notes || []).length) {
      notes.appendChild(cell("li", "（无）"));
    }

    // 证据
    var expBox = el("exposures");
    clear(expBox);
    var expRows = (data.exposures || []).slice(0, 10).map(function (e) {
      // 校验列：span 必须包在 td 里，否则整行列数不齐、fixed 布局会错位
      var markCell = document.createElement("td");
      markCell.appendChild(cell(
        "span",
        e.verified ? "✓ 通过" : "⚠ 未通过",
        e.verified ? "ok-mark" : "warn-mark"
      ));
      return [
        cell("td", e.txid, "mono"),
        cell("td", e.mechanism, "mono"),
        markCell,
        e.detail
      ];
    });
    expBox.appendChild(buildTable(
      ["交易哈希", "暴露机制", "校验", "说明"],
      expRows,
      "未发现公钥暴露证据（不代表绝对安全）",
      "evi"
    ));
    if ((data.exposures || []).length > 10) {
      expBox.appendChild(cell("p",
        "… 另有 " + (data.exposures.length - 10) + " 条未展示（完整结果请用 CLI --json）",
        "empty"));
    }

    // 置信度
    var conf = data.confidence || {};
    el("conf-lead").textContent =
      "置信等级：" + (conf.label || "—") + "（" + (conf.level || "—") + "）— " +
      (conf.summary || "");

    var facBox = el("conf-factors");
    clear(facBox);
    facBox.appendChild(buildTable(
      ["证据来源", "权重", "条数", "说明"],
      (conf.factors || []).map(function (f) {
        return [cell("td", f.source, "mono"), f.weight, String(f.count), f.detail];
      }),
      "无可量化证据因子",
      "fac"
    ));

    var uncBox = el("conf-uncertainty");
    clear(uncBox);
    if ((conf.uncertainty_sources || []).length) {
      uncBox.appendChild(cell("p", "不确定性来源：", "block-lead"));
      var ul = document.createElement("ul");
      ul.className = "notes";
      conf.uncertainty_sources.forEach(function (u) {
        ul.appendChild(cell("li", u));
      });
      uncBox.appendChild(ul);
    }

    // 迁移建议
    var tipsBox = el("tips");
    clear(tipsBox);
    (data.migration_tips || []).forEach(function (t) {
      var card = document.createElement("div");
      card.className = "tip p-" + (t.priority || "info");
      var title = document.createElement("div");
      title.className = "tip-title";
      title.appendChild(cell("span", "[" + (t.priority_label || t.priority) + "]", "tip-pri"));
      title.appendChild(document.createTextNode(t.title));
      card.appendChild(title);
      card.appendChild(cell("div", t.detail, "tip-detail"));
      tipsBox.appendChild(card);
    });
    if (!(data.migration_tips || []).length) {
      tipsBox.appendChild(cell("p", "（无）", "empty"));
    }

    resultBox.hidden = false;
    resultBox.scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function showError(payload) {
    resultBox.hidden = true;
    var err = (payload && payload.error) || {};
    var msg = err.message || "未知错误";
    if (err.hint) msg += "\n提示：" + err.hint;
    setStatus("✗ " + msg, "error");
  }

  function setBusy(busy) {
    submit.disabled = busy;
    submit.textContent = busy ? "扫描中…" : "扫描";
  }

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var address = input.value.trim();
    if (!address) {
      setStatus("请输入地址后再扫描。", "error");
      input.focus();
      return;
    }

    setBusy(true);
    setStatus("正在扫描 " + address + " …（首次请求需访问链上数据源，可能稍慢）", "loading");

    fetch("/scan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ address: address, chain: "auto" })
    })
      .then(function (res) {
        return res.json().then(function (data) {
          return { ok: res.ok, status: res.status, data: data };
        });
      })
      .then(function (r) {
        if (!r.ok) {
          showError(r.data);
          return;
        }
        setStatus("扫描完成 · " + r.data.chain + " · " +
          (r.data.risk_label || r.data.risk), "ok");
        renderResult(r.data);
      })
      .catch(function () {
        showError({
          error: {
            code: "network_error",
            message: "无法连接本地服务，请确认 qrisk web 仍在运行。"
          }
        });
      })
      .then(function () {
        setBusy(false);
      });
  });

  // 示例按钮：只填入输入框，不自动提交
  Array.prototype.forEach.call(document.querySelectorAll(".chip"), function (btn) {
    btn.addEventListener("click", function () {
      input.value = btn.getAttribute("data-addr") || "";
      input.focus();
    });
  });
})();
