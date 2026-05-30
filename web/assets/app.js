const $ = (id) => document.getElementById(id);

function setPill(el, ok, text) {
  el.classList.remove("ok", "err");
  el.classList.add(ok === true ? "ok" : ok === false ? "err" : "");
  el.textContent = text;
}

function formatGraphData(data) {
  if (!data || typeof data !== "object" || Object.keys(data).length === 0) {
    return "（无）";
  }
  try {
    return JSON.stringify(data, null, 2);
  } catch {
    return String(data);
  }
}

function formatErrorDetail(data, status) {
  if (data && typeof data === "object" && data.detail != null) {
    return typeof data.detail === "string" ? data.detail : JSON.stringify(data.detail);
  }
  return `请求失败 (${status})`;
}

function card(title, body, compact) {
  const article = document.createElement("article");
  article.className = "card";
  const head = document.createElement("div");
  head.className = "card-head";
  head.textContent = title;
  const b = document.createElement("div");
  b.className = "card-body" + (compact ? " compact" : "");
  b.textContent = body;
  article.append(head, b);
  return article;
}

async function checkHealth() {
  const pill = $("apiPill");
  try {
    const r = await fetch("/api/health");
    if (!r.ok) throw new Error(String(r.status));
    setPill(pill, true, "API 已连接");
  } catch {
    setPill(pill, false, "API 未连接");
  }
}

function renderResult(data) {
  const out = $("output");
  out.innerHTML = "";
  const highlight = card("分析结论（终稿）", data.final_report || "（无）", false);
  highlight.classList.add("highlight");
  out.append(highlight);
  const marketText =
    data.graph_data && typeof data.graph_data.market_context_text === "string"
      ? data.graph_data.market_context_text
      : "（无）";
  out.append(
    card("实时行情摘要", marketText, true),
    card("规划步骤", data.plan || "（无）", true),
    card("初稿分析", data.analysis || "（无）", false)
  );
  const details = document.createElement("details");
  details.className = "card";
  const summary = document.createElement("summary");
  summary.className = "card-head";
  summary.textContent = "图谱原始数据（可展开）";
  const body = document.createElement("div");
  body.className = "card-body";
  body.textContent = formatGraphData(data.graph_data);
  details.append(summary, body);
  out.append(details);
}

function setBusy(busy) {
  $("submit").disabled = busy || !$("code").value.trim();
  $("syncBtn").disabled = busy || !$("code").value.trim();
}

$("apiPill").addEventListener("click", () => {
  void checkHealth();
});

void checkHealth();

$("syncBtn").addEventListener("click", async () => {
  const code = $("code").value.trim();
  const err = $("error");
  const syncOk = $("syncOk");
  err.hidden = true;
  err.textContent = "";
  syncOk.hidden = true;
  syncOk.textContent = "";
  setBusy(true);
  $("syncBtn").textContent = "同步中…";

  try {
    const r = await fetch(`/api/sync/${encodeURIComponent(code)}?force=true`, { method: "POST" });
    const text = await r.text();
    let data;
    try {
      data = JSON.parse(text);
    } catch {
      throw new Error(text.slice(0, 200) || `HTTP ${r.status}`);
    }
    if (!r.ok) {
      throw new Error(formatErrorDetail(data, r.status));
    }
    const name = data.company_name ? `（${data.company_name}）` : "";
    syncOk.textContent = `已同步 ${code}${name}，状态：${data.status ?? "ok"}。`;
    syncOk.hidden = false;
  } catch (ex) {
    err.textContent = ex instanceof Error ? ex.message : String(ex);
    err.hidden = false;
  } finally {
    $("syncBtn").textContent = "同步到 Neo4j";
    setBusy(false);
  }
});

$("form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const code = $("code").value.trim();
  const q = $("q").value.trim() || "分析股票投资价值与风险";
  const submit = $("submit");
  const err = $("error");
  const loading = $("loading");
  const placeholder = $("placeholder");
  const output = $("output");
  const syncOk = $("syncOk");

  err.hidden = true;
  err.textContent = "";
  syncOk.hidden = true;
  syncOk.textContent = "";
  placeholder.hidden = true;
  loading.hidden = false;
  setBusy(true);
  submit.innerHTML = '<span class="spinner" aria-hidden="true"></span>多智能体分析中…';

  try {
    const r = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ stock_code: code, query: q }),
    });
    const text = await r.text();
    let data;
    try {
      data = JSON.parse(text);
    } catch {
      throw new Error(text.slice(0, 200) || `HTTP ${r.status}`);
    }
    if (!r.ok) {
      throw new Error(formatErrorDetail(data, r.status));
    }
    renderResult(data);
    output.hidden = false;
  } catch (ex) {
    err.textContent = ex instanceof Error ? ex.message : String(ex);
    err.hidden = false;
    if (!output.innerHTML) {
      placeholder.hidden = false;
    }
  } finally {
    loading.hidden = true;
    submit.textContent = "开始分析";
    setBusy(false);
  }
});
