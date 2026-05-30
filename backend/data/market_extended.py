"""扩展行情：主力资金、龙虎榜、分时、筹码压力区（东方财富接口）。"""

from __future__ import annotations

from collections import defaultdict
from typing import Any

from backend.data.eastmoney_fetcher import (
    _call_with_retry,
    _market_code,
    _to_float,
    em_http_get,
    normalize_stock_code,
)

FUND_FLOW_DAY_FIELDS = (
    "date",
    "main_net",
    "small_net",
    "medium_net",
    "large_net",
    "super_large_net",
    "main_net_pct",
    "small_net_pct",
    "medium_net_pct",
    "large_net_pct",
    "super_large_net_pct",
    "close",
    "change_pct",
)

# 东方财富 K 线成交量单位为「手」，1 手 = 100 股
LOT_SIZE = 100

MINUTE_KLINE_FIELDS = (
    "datetime",
    "open",
    "close",
    "high",
    "low",
    "volume",
    "amount",
    "amplitude_pct",
    "change_pct",
    "change_amt",
    "turnover_pct",
)


def _parse_csv_line(line: str, fields: tuple[str, ...]) -> dict[str, Any]:
    parts = line.split(",")
    row: dict[str, Any] = {}
    for i, key in enumerate(fields):
        if i >= len(parts):
            break
        val = parts[i]
        if key in ("date", "datetime"):
            row[key] = val
        else:
            row[key] = _to_float(val)
    return row


def fetch_fund_flow_daily(stock_code: str, limit: int = 10) -> list[dict[str, Any]]:
    code = normalize_stock_code(stock_code)
    url = "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get"
    params = {
        "lmt": str(limit),
        "klt": "101",
        "secid": f"{_market_code(code)}.{code}",
        "fields1": "f1,f2,f3,f7",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65",
    }
    payload = _call_with_retry(em_http_get, url, params)
    lines = (payload.get("data") or {}).get("klines") or []
    return [_parse_csv_line(line, FUND_FLOW_DAY_FIELDS) for line in lines]


def fetch_fund_flow_intraday(stock_code: str) -> dict[str, Any] | None:
    """最近一个交易日盘中主力流向汇总（若接口仅返回一行）。"""
    code = normalize_stock_code(stock_code)
    url = "https://push2.eastmoney.com/api/qt/stock/fflow/kline/get"
    params = {
        "lmt": "1",
        "klt": "101",
        "secid": f"{_market_code(code)}.{code}",
        "fields1": "f1,f2,f3,f7",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65",
    }
    payload = _call_with_retry(em_http_get, url, params)
    lines = (payload.get("data") or {}).get("klines") or []
    if not lines:
        return None
    fields = ("date", "main_net", "small_net", "medium_net", "large_net", "super_large_net")
    return _parse_csv_line(lines[-1], fields)


def fetch_lhb_records(stock_code: str, limit: int = 5) -> list[dict[str, Any]]:
    code = normalize_stock_code(stock_code)
    url = "https://datacenter-web.eastmoney.com/api/data/v1/get"
    params = {
        "sortColumns": "TRADE_DATE",
        "sortTypes": "-1",
        "pageSize": str(limit),
        "pageNumber": "1",
        "reportName": "RPT_DAILYBILLBOARD_DETAILS",
        "columns": "TRADE_DATE,SECURITY_NAME_ABBR,EXPLANATION,CLOSE_PRICE,CHANGE_RATE,"
        "BILLBOARD_NET_AMT,BILLBOARD_BUY_AMT,BILLBOARD_SELL_AMT,"
        "DEAL_NET_RATIO,BUY_SEAT,SELL_SEAT",
        "filter": f'(SECURITY_CODE="{code}")',
    }
    payload = _call_with_retry(em_http_get, url, params)
    rows = (payload.get("result") or {}).get("data") or []
    out: list[dict[str, Any]] = []
    for row in rows:
        out.append(
            {
                "date": str(row.get("TRADE_DATE") or "")[:10],
                "name": row.get("SECURITY_NAME_ABBR"),
                "reason": row.get("EXPLANATION"),
                "close": _to_float(row.get("CLOSE_PRICE")),
                "change_pct": _to_float(row.get("CHANGE_RATE")),
                "net_amt": _to_float(row.get("BILLBOARD_NET_AMT")),
                "buy_amt": _to_float(row.get("BILLBOARD_BUY_AMT")),
                "sell_amt": _to_float(row.get("BILLBOARD_SELL_AMT")),
                "net_ratio_pct": _to_float(row.get("DEAL_NET_RATIO")),
                "buy_seats": row.get("BUY_SEAT"),
                "sell_seats": row.get("SELL_SEAT"),
            }
        )
    return out


def fetch_minute_klines(
    stock_code: str,
    *,
    period: str = "5",
    limit: int = 48,
    end_date: str,
) -> list[dict[str, Any]]:
    """period: 1=1分钟 5=5分钟；end_date 格式 YYYYMMDD。"""
    code = normalize_stock_code(stock_code)
    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
    params = {
        "secid": f"{_market_code(code)}.{code}",
        "klt": period,
        "fqt": "1",
        "lmt": str(limit),
        "end": end_date.replace("-", ""),
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
    }
    payload = _call_with_retry(em_http_get, url, params)
    lines = (payload.get("data") or {}).get("klines") or []
    rows: list[dict[str, Any]] = []
    for line in lines:
        parts = line.split(",")
        if len(parts) < 11:
            continue
        row = {MINUTE_KLINE_FIELDS[i]: parts[i] for i in range(len(MINUTE_KLINE_FIELDS))}
        for key in MINUTE_KLINE_FIELDS[1:]:
            if key in row:
                row[key] = _to_float(row[key])
        rows.append(row)
    return rows


def _sum_main_net_last_n(days: list[dict[str, Any]], n: int = 3) -> float | None:
    vals = [d.get("main_net") for d in days[-n:] if d.get("main_net") is not None]
    if not vals:
        return None
    return round(sum(vals), 2)


def _volume_shares(volume_lots: float) -> float:
    return volume_lots * LOT_SIZE


def compute_opening_15m(minute_bars: list[dict[str, Any]]) -> dict[str, Any]:
    """取 5 分钟 K 的前 3 根（约 09:35～09:45）作为开盘 15 分钟统计。"""
    if not minute_bars:
        return {"available": False, "note": "无分时 K 线数据"}
    bars = minute_bars[:3]
    vol_lots = sum(float(b.get("volume") or 0) for b in bars)
    vol = _volume_shares(vol_lots)
    amt = sum(float(b.get("amount") or 0) for b in bars)
    vwap = round(amt / vol, 3) if vol > 0 else None
    o0 = bars[0].get("open")
    c_last = bars[-1].get("close")
    chg_pct = None
    if o0 and c_last and o0 != 0:
        chg_pct = round((c_last - o0) / o0 * 100, 2)
    return {
        "available": True,
        "bars_used": len(bars),
        "time_range": f"{bars[0].get('datetime')} ~ {bars[-1].get('datetime')}",
        "volume_lots": vol_lots,
        "volume_shares": vol,
        "amount": amt,
        "vwap": vwap,
        "open": o0,
        "close_after_15m": c_last,
        "change_pct_from_open": chg_pct,
        "note": "基于 5 分钟 K 前 3 根估算，供短线参考",
    }


def compute_intraday_vwap(minute_bars: list[dict[str, Any]]) -> float | None:
    vol_lots = sum(float(b.get("volume") or 0) for b in minute_bars)
    vol = _volume_shares(vol_lots)
    amt = sum(float(b.get("amount") or 0) for b in minute_bars)
    if vol <= 0:
        return None
    return round(amt / vol, 3)


def compute_volume_pressure(
    daily_klines: list[dict[str, Any]],
    current_price: float | None,
    *,
    lookback: int = 60,
    bin_size: float = 0.05,
) -> dict[str, Any]:
    """
    用近 N 日 K 线成交量在价格区间的分布，估算筹码压力/套牢密集区（非官方 CYQ）。
    """
    rows = daily_klines[-lookback:] if daily_klines else []
    if not rows or not current_price:
        return {"available": False, "note": "缺少 K 线或现价，无法估算筹码压力"}

    hist: dict[float, float] = defaultdict(float)
    for row in rows:
        low = row.get("low")
        high = row.get("high")
        vol = row.get("volume")
        if low is None or high is None or not vol:
            continue
        mid = (float(low) + float(high)) / 2
        bucket = round(mid / bin_size) * bin_size
        hist[bucket] += float(vol)

    if not hist:
        return {"available": False, "note": "无法计算成交量分布"}

    sorted_bins = sorted(hist.items(), key=lambda x: x[1], reverse=True)
    top_peaks = [{"price": round(p, 2), "volume": v} for p, v in sorted_bins[:5]]
    above = [p for p, v in sorted_bins if p > current_price]
    below = [p for p, v in sorted_bins if p < current_price]

    resistance = sorted(above, key=lambda p: hist[p], reverse=True)[:3] if above else []
    support = sorted(below, key=lambda p: hist[p], reverse=True)[:3] if below else []
    resist_prices = [round(p, 2) for p in resistance]
    support_prices = [round(p, 2) for p in support]

    return {
        "available": True,
        "method": f"近{len(rows)}日量价分布估算（非官方筹码分布）",
        "current_price": current_price,
        "top_volume_peaks": top_peaks,
        "pressure_above": [{"price": round(p, 2), "volume": hist[p]} for p in resistance],
        "support_below": [{"price": round(p, 2), "volume": hist[p]} for p in support],
        "resistance_prices": resist_prices,
        "support_prices": support_prices,
    }
