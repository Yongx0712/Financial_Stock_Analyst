"""实时行情与短线技术面上下文（东方财富接口，供分析 Agent  grounding）。"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from backend.data.eastmoney_fetcher import (
    _call_with_retry,
    _market_code,
    em_http_get,
    fetch_stock_basic_info,
    fetch_stock_concepts,
    normalize_stock_code,
)
from backend.data.market_extended import (
    compute_intraday_vwap,
    compute_opening_15m,
    compute_volume_pressure,
    fetch_fund_flow_daily,
    fetch_fund_flow_intraday,
    fetch_lhb_records,
    fetch_minute_klines,
    _sum_main_net_last_n,
)

KLINE_FIELDS = (
    "date",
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


def _parse_kline_rows(raw_lines: list[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for line in raw_lines:
        parts = line.split(",")
        if len(parts) < 11:
            continue
        row = {
            KLINE_FIELDS[i]: parts[i] for i in range(len(KLINE_FIELDS))
        }
        for key in (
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
        ):
            try:
                row[key] = float(row[key])
            except (TypeError, ValueError):
                row[key] = None
        rows.append(row)
    return rows


def fetch_daily_klines(stock_code: str, limit: int = 60) -> list[dict[str, Any]]:
    code = normalize_stock_code(stock_code)
    url = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
    params = {
        "secid": f"{_market_code(code)}.{code}",
        "fields1": "f1,f2,f3,f4,f5,f6",
        "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        "klt": "101",
        "fqt": "1",
        "end": "20500101",
        "lmt": str(limit),
    }
    payload = _call_with_retry(em_http_get, url, params)
    data = payload.get("data") or {}
    return _parse_kline_rows(data.get("klines") or [])


def fetch_realtime_quote(stock_code: str) -> dict[str, Any]:
    code = normalize_stock_code(stock_code)
    url = "https://push2.eastmoney.com/api/qt/stock/get"
    params = {
        "fltt": "2",
        "invt": "2",
        "fields": "f57,f58,f43,f44,f45,f46,f47,f48,f60,f169,f170,f171",
        "secid": f"{_market_code(code)}.{code}",
    }
    payload = _call_with_retry(em_http_get, url, params)
    data = payload.get("data") or {}
    return {
        "code": str(data.get("f57") or code),
        "name": str(data.get("f58") or ""),
        "price": _to_float(data.get("f43")),
        "high": _to_float(data.get("f44")),
        "low": _to_float(data.get("f45")),
        "open": _to_float(data.get("f46")),
        "volume": _to_float(data.get("f47")),
        "amount": _to_float(data.get("f48")),
        "prev_close": _to_float(data.get("f60")),
        "change_amt": _to_float(data.get("f169")),
        "change_pct": _to_float(data.get("f170")),
        "amplitude_pct": _to_float(data.get("f171")),
    }


def infer_st_status(name: str) -> dict[str, Any]:
    """根据证券简称判断当前是否戴帽（不以概念板块「ST股」为准）。"""
    n = (name or "").strip().upper()
    is_st = n.startswith("*ST") or n.startswith("ST")
    label = "是（*ST/ST 简称）" if is_st else "否（简称无 ST 前缀）"
    return {
        "is_st": is_st,
        "label": label,
        "rule": "仅以证券简称是否含 ST/*ST 前缀为准；概念里的「ST股」仅为历史题材标签。",
    }


def _moving_average(closes: list[float], window: int) -> float | None:
    if len(closes) < window:
        return None
    return round(sum(closes[-window:]) / window, 3)


def _limit_up_streak(klines: list[dict[str, Any]]) -> int:
    streak = 0
    for row in reversed(klines):
        pct = row.get("change_pct")
        if pct is None:
            break
        if pct >= 9.5:
            streak += 1
        else:
            break
    return streak


def _compute_technicals(klines: list[dict[str, Any]]) -> dict[str, Any]:
    if not klines:
        return {}
    closes = [float(r["close"]) for r in klines if r.get("close") is not None]
    highs = [float(r["high"]) for r in klines if r.get("high") is not None]
    lows = [float(r["low"]) for r in klines if r.get("low") is not None]
    last = klines[-1]
    recent_20 = klines[-20:] if len(klines) >= 20 else klines
    return {
        "last_trade_date": last.get("date"),
        "last_close": last.get("close"),
        "last_open": last.get("open"),
        "last_high": last.get("high"),
        "last_low": last.get("low"),
        "last_change_pct": last.get("change_pct"),
        "last_turnover_pct": last.get("turnover_pct"),
        "limit_up_streak": _limit_up_streak(klines),
        "ma5": _moving_average(closes, 5),
        "ma10": _moving_average(closes, 10),
        "ma20": _moving_average(closes, 20),
        "high_20d": max((float(r["high"]) for r in recent_20 if r.get("high")), default=None),
        "low_20d": min((float(r["low"]) for r in recent_20 if r.get("low")), default=None),
        "recent_5d_low": min(lows[-5:]) if len(lows) >= 5 else (min(lows) if lows else None),
        "recent_5d_high": max(highs[-5:]) if len(highs) >= 5 else (max(highs) if highs else None),
    }


def _annotate_concepts(concepts: list[dict[str, Any]], is_st: bool) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for c in concepts:
        item = dict(c)
        name = str(item.get("name") or "")
        if "ST" in name.upper() and not is_st:
            item["note"] = "历史/题材概念标签，不代表当前为 ST 股票"
        out.append(item)
    return out


def build_market_context(stock_code: str) -> dict[str, Any]:
    """汇总单股实时行情 + 技术面，写入分析上下文。"""
    code = normalize_stock_code(stock_code)
    errors: list[str] = []
    now = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")

    basic: dict[str, Any] = {}
    concepts: list[dict[str, Any]] = []
    quote: dict[str, Any] = {}
    klines: list[dict[str, Any]] = []

    for label, fn in (
        ("basic", lambda: fetch_stock_basic_info(code)),
        ("concepts", lambda: fetch_stock_concepts(code)),
        ("quote", lambda: fetch_realtime_quote(code)),
        ("klines", lambda: fetch_daily_klines(code, 60)),
    ):
        try:
            result = fn()
            if label == "basic":
                basic = result
            elif label == "concepts":
                concepts = result
            elif label == "quote":
                quote = result
            else:
                klines = result
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{label}: {exc}")

    name = quote.get("name") or basic.get("name") or code
    st = infer_st_status(str(name))
    concepts = _annotate_concepts(concepts, st["is_st"])
    technicals = _compute_technicals(klines)
    last_date = (technicals.get("last_trade_date") or "").replace("-", "")
    current_price = quote.get("price") or basic.get("price") or technicals.get("last_close")

    fund_flow_daily: list[dict[str, Any]] = []
    fund_flow_intraday: dict[str, Any] | None = None
    lhb_records: list[dict[str, Any]] = []
    minute_5m: list[dict[str, Any]] = []
    opening_15m: dict[str, Any] = {"available": False}
    intraday_vwap: float | None = None
    volume_pressure: dict[str, Any] = {"available": False}

    if last_date:
        for label, fn in (
            ("fund_flow_daily", lambda: fetch_fund_flow_daily(code, 10)),
            ("fund_flow_intraday", lambda: fetch_fund_flow_intraday(code)),
            ("lhb", lambda: fetch_lhb_records(code, 5)),
            ("minute_5m", lambda: fetch_minute_klines(code, period="5", limit=48, end_date=last_date)),
        ):
            try:
                result = fn()
                if label == "fund_flow_daily":
                    fund_flow_daily = result
                elif label == "fund_flow_intraday":
                    fund_flow_intraday = result
                elif label == "lhb":
                    lhb_records = result
                else:
                    minute_5m = result
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{label}: {exc}")

    if minute_5m:
        opening_15m = compute_opening_15m(minute_5m)
        intraday_vwap = compute_intraday_vwap(minute_5m)

    if klines and current_price:
        try:
            volume_pressure = compute_volume_pressure(klines, float(current_price))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"volume_pressure: {exc}")

    fund_summary = {
        "main_net_sum_3d": _sum_main_net_last_n(fund_flow_daily, 3),
        "main_net_sum_5d": _sum_main_net_last_n(fund_flow_daily, 5),
        "recent_days": fund_flow_daily[-5:] if fund_flow_daily else [],
    }

    return {
        "stock_code": code,
        "fetched_at": now,
        "source": "东方财富（分析时实时拉取）",
        "basic": basic,
        "quote": quote,
        "st_status": st,
        "concepts": concepts,
        "technicals": technicals,
        "klines_recent": klines[-10:] if klines else [],
        "fund_flow": fund_summary,
        "fund_flow_intraday": fund_flow_intraday,
        "lhb": lhb_records,
        "intraday": {
            "vwap": intraday_vwap,
            "opening_15m": opening_15m,
            "last_trade_date": last_date,
        },
        "volume_pressure": volume_pressure,
        "errors": errors,
    }


def format_market_context_for_llm(ctx: dict[str, Any]) -> str:
    """将结构化行情转为 LLM 可读文本，强调可引用事实。"""
    lines = [
        f"【数据抓取时间】{ctx.get('fetched_at')}",
        f"【数据来源】{ctx.get('source')}",
    ]
    if ctx.get("errors"):
        lines.append(f"【抓取异常】{'; '.join(ctx['errors'])}")

    quote = ctx.get("quote") or {}
    basic = ctx.get("basic") or {}
    tech = ctx.get("technicals") or {}
    st = ctx.get("st_status") or {}

    name = quote.get("name") or basic.get("name") or ctx.get("stock_code")
    lines.extend(
        [
            f"【证券】{name}（{ctx.get('stock_code')}）",
            f"【当前是否 ST】{st.get('label')} — {st.get('rule')}",
            f"【最新价】{quote.get('price') or basic.get('price')} 元",
            f"【昨收】{quote.get('prev_close')} 元",
            f"【今日开盘/最高/最低】{quote.get('open')} / {quote.get('high')} / {quote.get('low')}",
            f"【涨跌幅】{quote.get('change_pct')}%",
            f"【成交额】{quote.get('amount')}",
        ]
    )

    if tech:
        lines.append(
            "【技术面（由日 K 计算，勿自行改写数字）】"
            f"最近交易日={tech.get('last_trade_date')}，"
            f"收盘={tech.get('last_close')}，"
            f"连板数={tech.get('limit_up_streak')}，"
            f"MA5={tech.get('ma5')}，MA10={tech.get('ma10')}，MA20={tech.get('ma20')}，"
            f"近5日低={tech.get('recent_5d_low')}，近5日高={tech.get('recent_5d_high')}，"
            f"20日高={tech.get('high_20d')}，20日低={tech.get('low_20d')}"
        )

    concepts = ctx.get("concepts") or []
    if concepts:
        concept_bits = []
        for c in concepts[:8]:
            bit = c.get("name")
            if c.get("note"):
                bit += f"（{c['note']}）"
            concept_bits.append(str(bit))
        lines.append(f"【概念板块】{', '.join(concept_bits)}")

    klines = ctx.get("klines_recent") or []
    if klines:
        lines.append("【近10日 K 线（date,开,收,高,低,涨跌幅%,换手%）】")
        for row in klines:
            lines.append(
                f"  {row.get('date')} O{row.get('open')} C{row.get('close')} "
                f"H{row.get('high')} L{row.get('low')} "
                f"Δ{row.get('change_pct')}% 换手{row.get('turnover_pct')}%"
            )

    fund = ctx.get("fund_flow") or {}
    if fund.get("recent_days"):
        lines.append(
            f"【主力资金（日频，单位：元）】近3日主力净流入合计={fund.get('main_net_sum_3d')}，"
            f"近5日合计={fund.get('main_net_sum_5d')}"
        )
        for d in fund["recent_days"]:
            lines.append(
                f"  {d.get('date')} 主力净额={d.get('main_net')} "
                f"占比={d.get('main_net_pct')}% 收盘={d.get('close')} 涨跌={d.get('change_pct')}%"
            )

    ff_intra = ctx.get("fund_flow_intraday")
    if ff_intra:
        lines.append(
            f"【最近交易日主力流向汇总】{ff_intra.get('date')} "
            f"主力净额={ff_intra.get('main_net')} 超大单={ff_intra.get('super_large_net')}"
        )

    lhb = ctx.get("lhb") or []
    if lhb:
        lines.append("【龙虎榜（近期上榜记录）】")
        for item in lhb[:3]:
            lines.append(
                f"  {item.get('date')} 净买额={item.get('net_amt')} "
                f"买={item.get('buy_amt')} 卖={item.get('sell_amt')} "
                f"原因={item.get('reason')}"
            )

    intra = ctx.get("intraday") or {}
    o15 = intra.get("opening_15m") or {}
    if o15.get("available"):
        lines.append(
            f"【开盘约15分钟（5分钟K前3根）】{o15.get('time_range')} "
            f"VWAP={o15.get('vwap')} 涨跌={o15.get('change_pct_from_open')}% "
            f"成交额={o15.get('amount')}"
        )
    if intra.get("vwap"):
        lines.append(f"【最近交易日分时均价(VWAP)】{intra.get('vwap')} 元")

    vp = ctx.get("volume_pressure") or {}
    if vp.get("available"):
        peaks = ", ".join(f"{p['price']}元" for p in vp.get("top_volume_peaks", [])[:3])
        resist = ", ".join(f"{p['price']}元" for p in vp.get("pressure_above", [])[:3])
        support = ", ".join(f"{p['price']}元" for p in vp.get("support_below", [])[:3])
        lines.append(
            f"【筹码/套牢压力估算】{vp.get('method')}；"
            f"成交密集峰={peaks}；上方压力={resist or '无'}；下方支撑={support or '无'}"
        )

    return "\n".join(lines)


def market_context_json(ctx: dict[str, Any]) -> str:
    return json.dumps(ctx, ensure_ascii=False, indent=2, default=str)


def _to_float(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
