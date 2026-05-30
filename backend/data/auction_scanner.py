"""集合竞价后扫描：高开 4～10 点股票，按所属行业板块涨跌幅排序；量柱相似匹配。"""

from __future__ import annotations

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, time as dt_time
from pathlib import Path
from typing import Any

from curl_cffi import requests as cffi_requests

from backend.data.eastmoney_fetcher import EM_HEADERS, _to_float, em_http_get, normalize_stock_code
from backend.data.market_context import fetch_daily_klines

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent.parent
VOLUME_TEMPLATES_PATH = ROOT / "config" / "volume_templates.json"

# 沪深 A 股（不含北交所）
FS_A_SHARE = "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23"
# 东方财富-行业板块
FS_INDUSTRY_BOARD = "m:90+t:2"
STOCK_FIELDS = "f12,f14,f2,f3,f4,f5,f6,f17,f18,f100,f102,f103"
PAGE_SIZE = 100
LIST_URL = "https://82.push2.eastmoney.com/api/qt/clist/get"
UT = "bd1d9ddb04089700cf9c27f6f7426281"


def _get_json(url: str, params: dict) -> dict:
    last_error: Exception | None = None
    for client in (
        lambda: cffi_requests.get(url, params=params, headers=EM_HEADERS, timeout=30, impersonate="chrome"),
        lambda: __import__("requests").get(url, params=params, headers=EM_HEADERS, timeout=30),
    ):
        try:
            resp = client()
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # noqa: BLE001
            last_error = exc
    raise last_error  # type: ignore[misc]


def is_trading_day_scan_window(now: datetime | None = None) -> dict[str, Any]:
    """是否处于可扫描时段（交易日 9:25 后，含盘中）。"""
    now = now or datetime.now()
    t = now.time()
    # 周末不可扫（节假日无法联网判断，仅提示）
    weekday = now.weekday()
    is_weekend = weekday >= 5
    after_auction = t >= dt_time(9, 25)
    before_close = t <= dt_time(15, 0)
    in_window = (not is_weekend) and after_auction and (t <= dt_time(11, 30) or t >= dt_time(13, 0)) and before_close
    # 午休 11:30-13:00 仍可用开盘数据扫描
    lunch_ok = dt_time(11, 30) < t < dt_time(13, 0)
    can_scan = (not is_weekend) and after_auction and (in_window or lunch_ok or t > dt_time(15, 0))
    return {
        "can_scan": can_scan or (not is_weekend and after_auction),
        "is_weekend": is_weekend,
        "after_925": after_auction,
        "now": now.isoformat(timespec="seconds"),
        "hint": (
            "请在交易日 9:25 集合竞价结束后点击扫描"
            if not after_auction and not is_weekend
            else ("周末无集合竞价数据" if is_weekend else "可以扫描")
        ),
    }


def fetch_industry_change_map() -> dict[str, float]:
    """行业名称 -> 当日涨跌幅(%)。"""
    mapping: dict[str, float] = {}
    page = 1
    while True:
        params = {
            "pn": str(page),
            "pz": str(PAGE_SIZE),
            "po": "1",
            "np": "1",
            "ut": UT,
            "fltt": "2",
            "invt": "2",
            "fid": "f3",
            "fs": FS_INDUSTRY_BOARD,
            "fields": "f14,f3",
        }
        payload = _get_json(LIST_URL, params)
        data = payload.get("data") or {}
        rows = data.get("diff") or []
        if not rows:
            break
        for row in rows:
            name = str(row.get("f14") or "").strip()
            pct = _to_float(row.get("f3"))
            if name and pct is not None:
                mapping[name] = pct
        total = int(data.get("total") or 0)
        if page * PAGE_SIZE >= total:
            break
        page += 1
    return mapping


def _fetch_stock_page(page: int) -> list[dict[str, Any]]:
    params = {
        "pn": str(page),
        "pz": str(PAGE_SIZE),
        "po": "1",
        "np": "1",
        "ut": UT,
        "fltt": "2",
        "invt": "2",
        "fid": "f3",
        "fs": FS_A_SHARE,
        "fields": STOCK_FIELDS,
    }
    payload = _get_json(LIST_URL, params)
    return (payload.get("data") or {}).get("diff") or []


def fetch_all_a_spot() -> list[dict[str, Any]]:
    """拉取沪深 A 股全市场快照（分页并行）。"""
    params = {
        "pn": "1",
        "pz": "1",
        "po": "1",
        "np": "1",
        "ut": UT,
        "fltt": "2",
        "invt": "2",
        "fid": "f3",
        "fs": FS_A_SHARE,
        "fields": STOCK_FIELDS,
    }
    first = _get_json(LIST_URL, params)
    total = int((first.get("data") or {}).get("total") or 0)
    pages = max(1, (total + PAGE_SIZE - 1) // PAGE_SIZE)
    all_rows: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=8) as pool:
        futures = {pool.submit(_fetch_stock_page, p): p for p in range(1, pages + 1)}
        for fut in as_completed(futures):
            try:
                all_rows.extend(fut.result())
            except Exception as exc:  # noqa: BLE001
                logger.warning("股票列表第 %s 页失败: %s", futures[fut], exc)
    return all_rows


def _is_st_name(name: str) -> bool:
    n = (name or "").strip().upper()
    return n.startswith("ST") or n.startswith("*ST")


def _open_gap_pct(open_price: float | None, prev_close: float | None) -> float | None:
    if open_price is None or prev_close is None or prev_close <= 0:
        return None
    return round((open_price - prev_close) / prev_close * 100, 2)


def _parse_stock_row(row: dict[str, Any], industry_map: dict[str, float]) -> dict[str, Any] | None:
    code = str(row.get("f12") or "").strip()
    name = str(row.get("f14") or "").strip()
    if not code or not name or _is_st_name(name):
        return None
    if code.startswith(("4", "8")):
        return None

    prev_close = _to_float(row.get("f18"))
    open_price = _to_float(row.get("f17"))
    gap = _open_gap_pct(open_price, prev_close)
    if gap is None:
        return None

    industry = str(row.get("f100") or "").strip() or "未知行业"
    region = str(row.get("f102") or "").strip()
    concepts = str(row.get("f103") or "").strip()
    sector_change = industry_map.get(industry)
    if sector_change is None:
        for key, val in industry_map.items():
            if key in industry or industry in key:
                sector_change = val
                break
    sector_change = sector_change if sector_change is not None else 0.0

    return {
        "code": normalize_stock_code(code),
        "name": name,
        "price": _to_float(row.get("f2")),
        "change_pct": _to_float(row.get("f3")),
        "open": open_price,
        "prev_close": prev_close,
        "open_gap_pct": gap,
        "volume": _to_float(row.get("f5")),
        "amount": _to_float(row.get("f6")),
        "industry": industry,
        "region": region,
        "concepts": concepts,
        "sector_change_pct": sector_change,
    }


def scan_high_open_auction(
    *,
    min_gap: float = 4.0,
    max_gap: float = 10.0,
) -> dict[str, Any]:
    """
    扫描竞价高开 min_gap～max_gap（百分点）的股票，按所属行业板块涨跌幅降序。
    """
    window = is_trading_day_scan_window()
    fetched_at = datetime.now().astimezone().isoformat(timespec="seconds")

    industry_map = fetch_industry_change_map()
    raw_rows = fetch_all_a_spot()

    candidates: list[dict[str, Any]] = []
    for row in raw_rows:
        parsed = _parse_stock_row(row, industry_map)
        if not parsed:
            continue
        gap = parsed["open_gap_pct"]
        if min_gap <= gap <= max_gap:
            candidates.append(parsed)

    candidates.sort(
        key=lambda x: (x.get("sector_change_pct") or 0, x.get("open_gap_pct") or 0),
        reverse=True,
    )

    return {
        "fetched_at": fetched_at,
        "window": window,
        "filters": {"min_open_gap_pct": min_gap, "max_open_gap_pct": max_gap},
        "total_scanned": len(raw_rows),
        "match_count": len(candidates),
        "stocks": candidates,
    }


def load_volume_templates() -> list[dict[str, Any]]:
    if not VOLUME_TEMPLATES_PATH.is_file():
        return []
    with VOLUME_TEMPLATES_PATH.open(encoding="utf-8") as f:
        data = json.load(f)
    return data.get("templates") or []


def normalize_volume_pattern(volumes: list[float]) -> list[float]:
    if not volumes:
        return []
    arr = [max(float(v), 0.0) for v in volumes]
    peak = max(arr) if arr else 1.0
    if peak <= 0:
        return arr
    return [round(v / peak, 4) for v in arr]


def parse_volume_pattern_text(text: str) -> list[float]:
    """解析用户输入：逗号/空格/中文逗号分隔的数字。"""
    parts = re.split(r"[,，\s]+", text.strip())
    out: list[float] = []
    for p in parts:
        if not p:
            continue
        try:
            out.append(float(p))
        except ValueError:
            continue
    return out


def _pattern_similarity(a: list[float], b: list[float]) -> float:
    """对齐长度后计算形状相似度（0～1）。"""
    if not a or not b:
        return 0.0
    n = min(len(a), len(b))
    if n < 3:
        return 0.0
    a = normalize_volume_pattern(a[-n:])
    b = normalize_volume_pattern(b[-n:])
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na <= 0 or nb <= 0:
        return 0.0
    return round(dot / (na * nb), 4)


def stock_volume_series(stock_code: str, days: int = 10) -> list[float]:
    klines = fetch_daily_klines(stock_code, limit=days)
    return [float(k["volume"]) for k in klines if k.get("volume") is not None]


def _score_one_stock(
    code: str,
    reference_patterns: list[dict[str, Any]],
    min_similarity: float,
) -> dict[str, Any] | None:
    try:
        series = stock_volume_series(code, days=10)
    except Exception as exc:  # noqa: BLE001
        logger.debug("量柱获取失败 %s: %s", code, exc)
        return None
    if len(series) < 5:
        return None
    best_name = ""
    best_score = 0.0
    for ref in reference_patterns:
        vols = ref.get("volumes") or []
        score = _pattern_similarity(series, vols)
        if score > best_score:
            best_score = score
            best_name = str(ref.get("name") or ref.get("id") or "自定义")
    if best_score < min_similarity:
        return None
    return {
        "code": normalize_stock_code(code),
        "similarity": best_score,
        "matched_template": best_name,
        "volume_bars": series[-6:],
    }


def match_volume_patterns(
    stock_codes: list[str],
    reference_patterns: list[dict[str, Any]],
    *,
    top_n: int = 30,
    min_similarity: float = 0.75,
    max_codes: int = 80,
) -> list[dict[str, Any]]:
    """
    reference_patterns: [{"name": "模板名", "volumes": [1,2,...]}, ...]
    """
    codes = stock_codes[:max_codes]
    results: list[dict[str, Any]] = []
    with ThreadPoolExecutor(max_workers=6) as pool:
        futures = [
            pool.submit(_score_one_stock, code, reference_patterns, min_similarity)
            for code in codes
        ]
        for fut in as_completed(futures):
            item = fut.result()
            if item:
                results.append(item)
    results.sort(key=lambda x: x["similarity"], reverse=True)
    return results[:top_n]


def scan_with_volume_match(
    *,
    min_gap: float = 4.0,
    max_gap: float = 10.0,
    template_ids: list[str] | None = None,
    custom_patterns: list[dict[str, Any]] | None = None,
    top_n: int = 30,
    min_similarity: float = 0.75,
) -> dict[str, Any]:
    scan = scan_high_open_auction(min_gap=min_gap, max_gap=max_gap)
    templates = load_volume_templates()
    refs: list[dict[str, Any]] = []

    if template_ids:
        id_set = set(template_ids)
        refs.extend(t for t in templates if t.get("id") in id_set)

    if custom_patterns:
        refs.extend(custom_patterns)

    if not refs:
        refs = templates

    codes = [s["code"] for s in scan.get("stocks") or []]
    matches = match_volume_patterns(codes, refs, top_n=top_n, min_similarity=min_similarity)

    code_to_stock = {s["code"]: s for s in scan.get("stocks") or []}
    enriched = []
    for m in matches:
        base = code_to_stock.get(m["code"], {})
        enriched.append({**base, **m})

    enriched.sort(
        key=lambda x: (x.get("sector_change_pct") or 0, x.get("similarity") or 0),
        reverse=True,
    )

    return {
        **scan,
        "volume_templates_used": [r.get("name") or r.get("id") for r in refs],
        "volume_matches": enriched,
        "volume_match_count": len(enriched),
    }
