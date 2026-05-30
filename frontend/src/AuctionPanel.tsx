import { useCallback, useEffect, useState } from "react";

type VolumeTemplate = {
  id: string;
  name: string;
  description?: string;
  volumes: number[];
};

type AuctionStock = {
  code: string;
  name: string;
  open_gap_pct: number;
  sector_change_pct: number;
  industry: string;
  open?: number;
  prev_close?: number;
  price?: number;
  change_pct?: number;
  similarity?: number;
  matched_template?: string;
  volume_bars?: number[];
};

type ScanResult = {
  fetched_at?: string;
  window?: { hint?: string; after_925?: boolean; is_weekend?: boolean };
  match_count?: number;
  total_scanned?: number;
  stocks?: AuctionStock[];
  volume_matches?: AuctionStock[];
  volume_match_count?: number;
  volume_templates_used?: string[];
};

async function parseJson(r: Response): Promise<unknown> {
  const text = await r.text();
  try {
    return JSON.parse(text);
  } catch {
    throw new Error(text.slice(0, 200) || `HTTP ${r.status}`);
  }
}

function errMsg(data: unknown, status: number): string {
  if (typeof data === "object" && data !== null && "detail" in data) {
    const d = (data as { detail: unknown }).detail;
    return typeof d === "string" ? d : JSON.stringify(d);
  }
  return `请求失败 (${status})`;
}

function MiniVolumeBars({ values }: { values: number[] }) {
  if (!values?.length) return <span>—</span>;
  const max = Math.max(...values, 1);
  return (
    <div className="vol-bars" title={values.join(", ")}>
      {values.map((v, i) => (
        <span
          key={i}
          className="vol-bar"
          style={{ height: `${Math.max(8, (v / max) * 100)}%` }}
        />
      ))}
    </div>
  );
}

export default function AuctionPanel() {
  const [minGap, setMinGap] = useState(4);
  const [maxGap, setMaxGap] = useState(10);
  const [autoScan, setAutoScan] = useState(true);
  const [matchVolume, setMatchVolume] = useState(true);
  const [templates, setTemplates] = useState<VolumeTemplate[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [customVol, setCustomVol] = useState("");
  const [customName, setCustomName] = useState("我的量柱模板");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<ScanResult | null>(null);
  const [windowHint, setWindowHint] = useState("");
  const [showVolumeOnly, setShowVolumeOnly] = useState(false);

  const loadTemplates = useCallback(async () => {
    try {
      const r = await fetch("/api/auction/templates");
      const data = (await parseJson(r)) as { templates?: VolumeTemplate[] };
      if (r.ok && data.templates) {
        setTemplates(data.templates);
        setSelectedIds(data.templates.map((t) => t.id));
      }
    } catch {
      /* ignore */
    }
  }, []);

  const checkWindow = useCallback(async () => {
    try {
      const r = await fetch("/api/auction/window");
      const w = (await parseJson(r)) as { hint?: string };
      if (r.ok) setWindowHint(w.hint || "");
    } catch {
      setWindowHint("");
    }
  }, []);

  const runScan = useCallback(async () => {
    setError(null);
    setLoading(true);
    const custom_patterns: { name: string; volumes: number[] }[] = [];
    const nums = customVol
      .split(/[,，\s]+/)
      .map((s) => parseFloat(s.trim()))
      .filter((n) => !Number.isNaN(n));
    if (nums.length >= 5) {
      custom_patterns.push({ name: customName || "自定义", volumes: nums });
    }

    try {
      const r = await fetch("/api/auction/scan", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          min_gap: minGap,
          max_gap: maxGap,
          match_volume: matchVolume,
          template_ids: selectedIds,
          custom_patterns,
          top_n: 40,
          min_similarity: 0.72,
        }),
      });
      const data = await parseJson(r);
      if (!r.ok) throw new Error(errMsg(data, r.status));
      setResult(data as ScanResult);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, [minGap, maxGap, matchVolume, selectedIds, customVol, customName]);

  useEffect(() => {
    void loadTemplates();
    void checkWindow();
    const id = setInterval(() => void checkWindow(), 60_000);
    return () => clearInterval(id);
  }, [loadTemplates, checkWindow]);

  useEffect(() => {
    if (!autoScan) return;
    const tick = () => {
      const now = new Date();
      const h = now.getHours();
      const m = now.getMinutes();
      const day = now.getDay();
      if (day === 0 || day === 6) return;
      if (h === 9 && m >= 25 && m <= 27) {
        void runScan();
      }
    };
    tick();
    const id = setInterval(tick, 30_000);
    return () => clearInterval(id);
  }, [autoScan, runScan]);

  const list = showVolumeOnly
    ? result?.volume_matches || []
    : matchVolume && (result?.volume_matches?.length ?? 0) > 0
      ? result?.volume_matches
      : result?.stocks || [];

  return (
    <>
      <aside className="panel">
        <h2>竞价扫描（9:25 后）</h2>
        <p className="hint auction-hint">{windowHint || "交易日 9:25 集合竞价结束后可扫描"}</p>

        <div className="field row2">
          <label>
            高开下限 %
            <input
              type="number"
              min={0}
              max={20}
              step={0.5}
              value={minGap}
              onChange={(e) => setMinGap(Number(e.target.value))}
            />
          </label>
          <label>
            高开上限 %
            <input
              type="number"
              min={0}
              max={30}
              step={0.5}
              value={maxGap}
              onChange={(e) => setMaxGap(Number(e.target.value))}
            />
          </label>
        </div>

        <label className="check">
          <input
            type="checkbox"
            checked={autoScan}
            onChange={(e) => setAutoScan(e.target.checked)}
          />
          9:25～9:27 自动扫描一次（需本页已打开）
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={matchVolume}
            onChange={(e) => setMatchVolume(e.target.checked)}
          />
          匹配相似成交量柱
        </label>
        <label className="check">
          <input
            type="checkbox"
            checked={showVolumeOnly}
            onChange={(e) => setShowVolumeOnly(e.target.checked)}
          />
          仅看量柱匹配结果
        </label>

        <div className="field">
          <label>量柱模板（可多选）</label>
          <div className="template-list">
            {templates.map((t) => (
              <label key={t.id} className="check template-item">
                <input
                  type="checkbox"
                  checked={selectedIds.includes(t.id)}
                  onChange={(e) => {
                    if (e.target.checked) {
                      setSelectedIds((ids) => [...ids, t.id]);
                    } else {
                      setSelectedIds((ids) => ids.filter((id) => id !== t.id));
                    }
                  }}
                />
                <span>
                  <strong>{t.name}</strong>
                  <small>{t.description}</small>
                  <MiniVolumeBars values={t.volumes} />
                </span>
              </label>
            ))}
          </div>
        </div>

        <div className="field">
          <label htmlFor="customName">自定义量柱（逗号分隔，至少5个数）</label>
          <input
            id="customName"
            value={customName}
            onChange={(e) => setCustomName(e.target.value)}
            placeholder="模板名称"
          />
          <textarea
            id="customVol"
            rows={2}
            value={customVol}
            onChange={(e) => setCustomVol(e.target.value)}
            placeholder="例如：0.6,0.7,0.8,1.0,2.5,3.0"
          />
        </div>

        <button
          type="button"
          className="submit"
          disabled={loading}
          onClick={() => void runScan()}
        >
          {loading ? "全市场扫描中…（约10～20秒）" : "立即扫描"}
        </button>
        <p className="hint">
          结果按<strong>所属行业板块当日涨跌幅</strong>从高到低排序；量柱相似度基于近10日成交量形状。
        </p>
      </aside>

      <section className="results">
        {error && <div className="error-banner">{error}</div>}
        {loading && (
          <div className="empty-state">
            <strong>正在扫描沪深 A 股…</strong>
            筛选竞价高开 {minGap}%～{maxGap}%，并匹配量柱，请稍候。
          </div>
        )}
        {result && !loading && (
          <>
            <article className="card highlight">
              <div className="card-head">扫描摘要</div>
              <div className="card-body compact">
                抓取时间：{result.fetched_at || "—"}
                <br />
                扫描股票数：{result.total_scanned ?? "—"}，高开命中：{result.match_count ?? "—"}
                {matchVolume && (
                  <>
                    <br />
                    量柱相似推荐：{result.volume_match_count ?? 0} 只（模板：
                    {(result.volume_templates_used || []).join("、") || "默认"}）
                  </>
                )}
              </div>
            </article>

            <article className="card">
              <div className="card-head">
                {showVolumeOnly ? "量柱相似 + 板块排序" : "高开列表（按板块涨跌幅排序）"}
              </div>
              <div className="table-wrap">
                <table className="scan-table">
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>代码</th>
                      <th>名称</th>
                      <th>竞价高开%</th>
                      <th>行业</th>
                      <th>板块涨跌%</th>
                      <th>现价</th>
                      <th>当日涨跌%</th>
                      {matchVolume && <th>量柱相似</th>}
                      {matchVolume && <th>匹配模板</th>}
                      {matchVolume && <th>近6日量柱</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {list.length === 0 && (
                      <tr>
                        <td colSpan={10} className="empty-cell">
                          未找到符合条件的股票（或非交易时段数据未更新）
                        </td>
                      </tr>
                    )}
                    {list.map((s, i) => (
                      <tr key={s.code}>
                        <td>{i + 1}</td>
                        <td>{s.code}</td>
                        <td>{s.name}</td>
                        <td className="num up">{s.open_gap_pct}%</td>
                        <td>{s.industry}</td>
                        <td className={`num ${(s.sector_change_pct ?? 0) >= 0 ? "up" : "down"}`}>
                          {s.sector_change_pct}%
                        </td>
                        <td>{s.price ?? "—"}</td>
                        <td>{s.change_pct ?? "—"}%</td>
                        {matchVolume && (
                          <td>{s.similarity != null ? `${(s.similarity * 100).toFixed(0)}%` : "—"}</td>
                        )}
                        {matchVolume && <td>{s.matched_template || "—"}</td>}
                        {matchVolume && (
                          <td>
                            <MiniVolumeBars values={s.volume_bars || []} />
                          </td>
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </article>
          </>
        )}
        {!result && !loading && !error && (
          <div className="empty-state">
            <strong>竞价扫描</strong>
            交易日 9:25 后点击「立即扫描」，或开启自动扫描。
          </div>
        )}
      </section>
    </>
  );
}
