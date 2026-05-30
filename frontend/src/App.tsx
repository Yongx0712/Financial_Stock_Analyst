import { useCallback, useEffect, useState } from "react";
import AuctionPanel from "./AuctionPanel";
import "./App.css";

type Tab = "analyze" | "auction";

type AnalyzeResponse = {
  stock_code?: string;
  query?: string;
  plan?: string;
  graph_data?: Record<string, unknown>;
  analysis?: string;
  reflection?: string;
  final_report?: string;
};

type SyncResponse = {
  stock_code?: string;
  company_name?: string;
  status?: string;
  message?: string;
  errors?: string[];
};

async function parseJsonResponse(r: Response): Promise<unknown> {
  const text = await r.text();
  try {
    return JSON.parse(text) as unknown;
  } catch {
    throw new Error(text.slice(0, 200) || `HTTP ${r.status}`);
  }
}

function formatErrorDetail(data: unknown, status: number): string {
  if (
    typeof data === "object" &&
    data !== null &&
    "detail" in data &&
    (data as { detail?: unknown }).detail != null
  ) {
    const detail = (data as { detail: unknown }).detail;
    return typeof detail === "string" ? detail : JSON.stringify(detail);
  }
  return `请求失败 (${status})`;
}

function formatGraphData(data: Record<string, unknown> | undefined): string {
  if (!data || Object.keys(data).length === 0) {
    return "（无）";
  }
  try {
    return JSON.stringify(data, null, 2);
  } catch {
    return String(data);
  }
}

export default function App() {
  const [tab, setTab] = useState<Tab>("auction");
  const [stockCode, setStockCode] = useState("600519");
  const [query, setQuery] = useState(
    "从短线角度，分析明日（下一交易日）的买点和卖点，并给出依据",
  );
  const [loading, setLoading] = useState(false);
  const [syncing, setSyncing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [syncMessage, setSyncMessage] = useState<string | null>(null);
  const [result, setResult] = useState<AnalyzeResponse | null>(null);
  const [health, setHealth] = useState<"idle" | "ok" | "err">("idle");

  const checkHealth = useCallback(async () => {
    try {
      const r = await fetch("/api/health");
      if (!r.ok) throw new Error(String(r.status));
      setHealth("ok");
    } catch {
      setHealth("err");
    }
  }, []);

  useEffect(() => {
    void checkHealth();
  }, [checkHealth]);

  async function onSync() {
    const code = stockCode.trim();
    if (!code) return;
    setError(null);
    setSyncMessage(null);
    setSyncing(true);
    try {
      const r = await fetch(`/api/sync/${encodeURIComponent(code)}?force=true`, {
        method: "POST",
      });
      const data = (await parseJsonResponse(r)) as SyncResponse;
      if (!r.ok) {
        throw new Error(formatErrorDetail(data, r.status));
      }
      const name = data.company_name ? `（${data.company_name}）` : "";
      const extra = data.message ? ` ${data.message}` : "";
      setSyncMessage(`已同步 ${code}${name}，状态：${data.status ?? "ok"}。${extra}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSyncing(false);
    }
  }

  async function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setSyncMessage(null);
    setLoading(true);
    try {
      const r = await fetch("/api/analyze", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          stock_code: stockCode.trim(),
          query: query.trim(),
        }),
      });
      const data = await parseJsonResponse(r);
      if (!r.ok) {
        throw new Error(formatErrorDetail(data, r.status));
      }
      setResult(data as AnalyzeResponse);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }

  const busy = loading || syncing;

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark">研</div>
          <div>
            <h1>金融股票多智能体分析台</h1>
            <span>单股深度分析 · 9:25 竞价扫描</span>
          </div>
        </div>
        <nav className="tabs">
          <button
            type="button"
            className={tab === "auction" ? "tab active" : "tab"}
            onClick={() => setTab("auction")}
          >
            竞价扫描
          </button>
          <button
            type="button"
            className={tab === "analyze" ? "tab active" : "tab"}
            onClick={() => setTab("analyze")}
          >
            单股分析
          </button>
        </nav>
        <button
          type="button"
          className={`api-pill ${health === "ok" ? "ok" : health === "err" ? "err" : ""}`}
          title="点击重新检测后端连接"
          onClick={() => void checkHealth()}
        >
          {health === "ok"
            ? "API 已连接"
            : health === "err"
              ? "API 未连接"
              : "API 检测中…"}
        </button>
      </header>

      <div className="main">
        {tab === "auction" ? (
          <AuctionPanel />
        ) : (
          <>
            <aside className="panel">
              <h2>分析请求</h2>
              <form onSubmit={onSubmit}>
                <div className="field">
                  <label htmlFor="code">股票代码</label>
                  <input
                    id="code"
                    value={stockCode}
                    onChange={(e) => setStockCode(e.target.value)}
                    placeholder="例如 600519"
                    autoComplete="off"
                    inputMode="numeric"
                  />
                </div>
                <div className="field">
                  <label htmlFor="q">分析需求</label>
                  <textarea
                    id="q"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                  />
                </div>
                <div className="actions">
                  <button
                    className="submit secondary"
                    type="button"
                    disabled={busy || !stockCode.trim()}
                    onClick={() => void onSync()}
                  >
                    {syncing ? "同步中…" : "同步到 Neo4j"}
                  </button>
                  <button className="submit" type="submit" disabled={busy || !stockCode.trim()}>
                    {loading ? (
                      <>
                        <span className="spinner" aria-hidden />
                        多智能体分析中…
                      </>
                    ) : (
                      "开始分析"
                    )}
                  </button>
                </div>
              </form>
              {syncMessage && <p className="sync-ok">{syncMessage}</p>}
              <p className="hint">
                终端运行后端 <code>python main.py</code>，前端 <code>npm run dev</code>
              </p>
            </aside>

            <section className="results">
              {error && <div className="error-banner">{error}</div>}

              {!result && !error && !loading && (
                <div className="empty-state">
                  <strong>等待提交</strong>
                  填写股票代码后点击「开始分析」。
                </div>
              )}

              {loading && (
                <div className="empty-state">
                  <strong>正在运行工作流</strong>
                  规划 → 检索 → 分析 → 反思，请稍候。
                </div>
              )}

              {result && (
                <>
                  <article className="card highlight">
                    <div className="card-head">分析结论（终稿）</div>
                    <div className="card-body">{result.final_report || "（无）"}</div>
                  </article>
                  <article className="card">
                    <div className="card-head">实时行情摘要</div>
                    <div className="card-body compact">
                      {typeof result.graph_data === "object" &&
                      result.graph_data !== null &&
                      "market_context_text" in result.graph_data
                        ? String(
                            (result.graph_data as { market_context_text?: string })
                              .market_context_text || "（无）",
                          )
                        : "（无）"}
                    </div>
                  </article>
                  <article className="card">
                    <div className="card-head">规划步骤</div>
                    <div className="card-body compact">{result.plan || "（无）"}</div>
                  </article>
                  <article className="card">
                    <div className="card-head">初稿分析</div>
                    <div className="card-body">{result.analysis || "（无）"}</div>
                  </article>
                  <details className="card">
                    <summary className="card-head">图谱原始数据（可展开）</summary>
                    <div className="card-body">{formatGraphData(result.graph_data)}</div>
                  </details>
                </>
              )}
            </section>
          </>
        )}
      </div>
    </div>
  );
}
