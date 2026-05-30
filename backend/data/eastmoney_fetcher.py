"""通过 akshare 从东方财富抓取 A 股数据（含网络重试与请求头兜底）。"""

from __future__ import annotations

import time
from typing import Any

import akshare as ak
import pandas as pd
import requests
from curl_cffi import requests as cffi_requests

EM_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": "https://quote.eastmoney.com/",
}

INFO_FIELD_MAP = {
    "f57": "股票代码",
    "f58": "股票简称",
    "f84": "总股本",
    "f85": "流通股",
    "f127": "行业",
    "f116": "总市值",
    "f117": "流通市值",
    "f189": "上市时间",
    "f43": "最新价",
}


def normalize_stock_code(stock_code: str) -> str:
    code = stock_code.strip().upper()
    for prefix in ("SH", "SZ", "BJ"):
        if code.startswith(prefix):
            code = code[2:]
    return code.zfill(6) if code.isdigit() else code


def to_em_symbol(stock_code: str) -> str:
    code = normalize_stock_code(stock_code)
    if code.startswith(("6", "9")):
        return f"SH{code}"
    if code.startswith(("4", "8")):
        return f"BJ{code}"
    return f"SZ{code}"


def _market_code(stock_code: str) -> int:
    code = normalize_stock_code(stock_code)
    if code.startswith(("6", "9")):
        return 1
    if code.startswith(("4", "8")):
        return 2
    return 0


def _fetch_individual_info_direct(stock_code: str) -> pd.DataFrame:
    """东方财富 push2 接口（带浏览器请求头，避免被断开连接）。"""
    code = normalize_stock_code(stock_code)
    url = "https://push2.eastmoney.com/api/qt/stock/get"
    params = {
        "fltt": "2",
        "invt": "2",
        "fields": ",".join(INFO_FIELD_MAP.keys()),
        "secid": f"{_market_code(code)}.{code}",
    }
    last_error: Exception | None = None
    for _client_name, client in (
        ("curl_cffi", lambda: cffi_requests.get(
            url, params=params, headers=EM_HEADERS, timeout=20, impersonate="chrome"
        )),
        ("requests", lambda: requests.get(url, params=params, headers=EM_HEADERS, timeout=20)),
    ):
        try:
            resp = client()
            resp.raise_for_status()
            payload = resp.json()
            data = payload.get("data") or {}
            rows = [{"item": label, "value": data.get(key)} for key, label in INFO_FIELD_MAP.items()]
            return pd.DataFrame(rows)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
    raise last_error  # type: ignore[misc]


def em_http_get(url: str, params: dict) -> dict:
    """东方财富 JSON 接口 GET（curl_cffi 优先）。"""
    last_error: Exception | None = None
    for client in (
        lambda: cffi_requests.get(
            url, params=params, headers=EM_HEADERS, timeout=20, impersonate="chrome"
        ),
        lambda: requests.get(url, params=params, headers=EM_HEADERS, timeout=20),
    ):
        try:
            resp = client()
            resp.raise_for_status()
            return resp.json()
        except Exception as exc:  # noqa: BLE001
            last_error = exc
    raise last_error  # type: ignore[misc]


def _call_with_retry(fn, *args, retries: int = 3, **kwargs):
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            return fn(*args, **kwargs)
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            if attempt < retries - 1:
                time.sleep(1.5 * (attempt + 1))
    raise last_error  # type: ignore[misc]


def fetch_stock_basic_info(stock_code: str) -> dict[str, Any]:
    code = normalize_stock_code(stock_code)
    df: pd.DataFrame | None = None
    errors: list[str] = []

    for label, fn in (
        ("direct", lambda: _fetch_individual_info_direct(code)),
        ("akshare", lambda: ak.stock_individual_info_em(symbol=code)),
    ):
        try:
            df = _call_with_retry(fn)
            break
        except Exception as exc:  # noqa: BLE001
            errors.append(f"{label}: {exc}")

    if df is None:
        raise RuntimeError("；".join(errors) or "无法获取股票基础信息")

    info = {str(row["item"]): row["value"] for _, row in df.iterrows()}
    return {
        "code": str(info.get("股票代码") or code),
        "name": str(info.get("股票简称") or ""),
        "industry": str(info.get("行业") or ""),
        "price": _to_float(info.get("最新价")),
        "total_shares": _to_float(info.get("总股本")),
        "float_shares": _to_float(info.get("流通股")),
        "market_cap": _to_float(info.get("总市值")),
        "float_market_cap": _to_float(info.get("流通市值")),
        "list_date": str(info.get("上市时间") or ""),
    }


def fetch_stock_concepts(stock_code: str) -> list[dict[str, Any]]:
    em_symbol = to_em_symbol(stock_code)
    df = _call_with_retry(ak.stock_hot_keyword_em, symbol=em_symbol)
    concepts: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        concepts.append(
            {
                "name": str(row.get("概念名称") or ""),
                "code": str(row.get("概念代码") or ""),
                "heat": _to_float(row.get("热度")),
            }
        )
    return [c for c in concepts if c["name"]]


def fetch_related_stocks(stock_code: str) -> list[dict[str, Any]]:
    em_symbol = to_em_symbol(stock_code)
    df = _call_with_retry(ak.stock_hot_rank_relate_em, symbol=em_symbol)
    related: list[dict[str, Any]] = []
    for _, row in df.iterrows():
        raw_code = str(row.get("相关股票代码") or "")
        related.append(
            {
                "code": normalize_stock_code(raw_code),
                "em_symbol": raw_code,
                "change_pct": _to_float(row.get("涨跌幅")),
            }
        )
    return [r for r in related if r["code"]]


def fetch_stock_snapshot(stock_code: str) -> dict[str, Any]:
    """汇总单只股票在东方财富侧可用的结构化数据。"""
    code = normalize_stock_code(stock_code)
    snapshot: dict[str, Any] = {
        "stock_code": code,
        "source": "东方财富",
        "basic": {},
        "concepts": [],
        "related_stocks": [],
        "errors": [],
    }

    for label, fn in (
        ("basic", lambda: fetch_stock_basic_info(code)),
        ("concepts", lambda: fetch_stock_concepts(code)),
        ("related_stocks", lambda: fetch_related_stocks(code)),
    ):
        try:
            snapshot[label] = fn()
        except Exception as exc:  # noqa: BLE001
            snapshot["errors"].append(f"{label}: {exc}")

    if snapshot["basic"] and not snapshot["basic"].get("name"):
        snapshot["errors"].append("basic: 未获取到公司名称")
    return snapshot


def _to_float(value: Any) -> float | None:
    if value is None or value == "" or (isinstance(value, float) and pd.isna(value)):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None
