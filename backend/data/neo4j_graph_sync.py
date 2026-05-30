"""将东方财富数据写入 Neo4j 金融知识图谱。"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timezone
from typing import Any

from neo4j import GraphDatabase

from backend.config import SYNC_TTL_SECONDS
from backend.data.eastmoney_fetcher import fetch_stock_snapshot, normalize_stock_code

logger = logging.getLogger(__name__)

SCHEMA_QUERIES = [
    "CREATE CONSTRAINT company_code IF NOT EXISTS FOR (c:Company) REQUIRE c.code IS UNIQUE",
    "CREATE CONSTRAINT industry_name IF NOT EXISTS FOR (i:Industry) REQUIRE i.name IS UNIQUE",
    "CREATE CONSTRAINT concept_code IF NOT EXISTS FOR (c:Concept) REQUIRE c.code IS UNIQUE",
    "CREATE CONSTRAINT datasource_name IF NOT EXISTS FOR (d:DataSource) REQUIRE d.name IS UNIQUE",
]

_driver_instance = None


def get_driver():
    """复用 Neo4j 连接，避免每次请求新建 driver。"""
    global _driver_instance
    if _driver_instance is not None:
        return _driver_instance

    uri = os.getenv("NEO4J_URI")
    user = os.getenv("NEO4J_USER")
    password = os.getenv("NEO4J_PASSWORD")
    if not uri or not user or not password:
        raise RuntimeError(
            "Neo4j 环境变量未配置，请检查 .env 中的 NEO4J_URI / NEO4J_USER / NEO4J_PASSWORD"
        )
    _driver_instance = GraphDatabase.driver(uri, auth=(user, password))
    return _driver_instance


def close_driver() -> None:
    global _driver_instance
    if _driver_instance is not None:
        _driver_instance.close()
        _driver_instance = None


def ensure_schema(session) -> None:
    for query in SCHEMA_QUERIES:
        session.run(query)


def _parse_updated_at(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def get_company_summary(stock_code: str) -> dict[str, Any]:
    code = normalize_stock_code(stock_code)
    rows = run_cypher(
        """
        MATCH (c:Company {code: $code})
        OPTIONAL MATCH (c)-[:IN_INDUSTRY]->(i:Industry)
        RETURN c.name AS name, c.updated_at AS updated_at, i.name AS industry
        LIMIT 1
        """,
        {"code": code},
    )
    if not rows:
        return {}
    row = rows[0]
    return {
        "name": row.get("name"),
        "updated_at": row.get("updated_at"),
        "industry": row.get("industry"),
    }


def is_graph_fresh(stock_code: str, ttl_seconds: int | None = None) -> bool:
    """判断 Neo4j 中该公司数据是否在有效期内。"""
    ttl = ttl_seconds if ttl_seconds is not None else SYNC_TTL_SECONDS
    summary = get_company_summary(stock_code)
    updated_at = _parse_updated_at(summary.get("updated_at"))
    if updated_at is None:
        return False
    now = datetime.now(timezone.utc)
    if updated_at.tzinfo is None:
        updated_at = updated_at.replace(tzinfo=timezone.utc)
    age = (now - updated_at).total_seconds()
    return age <= ttl


def _upsert_company_graph(session, snapshot: dict[str, Any]) -> dict[str, int]:
    basic = snapshot.get("basic") or {}
    code = normalize_stock_code(snapshot.get("stock_code") or basic.get("code", ""))
    now = datetime.now(timezone.utc).isoformat()
    stats = {"companies": 0, "industries": 0, "concepts": 0, "relations": 0}

    session.run(
        """
        MERGE (src:DataSource {name: $source})
        ON CREATE SET src.created_at = $now
        SET src.updated_at = $now
        """,
        source=snapshot.get("source", "东方财富"),
        now=now,
    )

    session.run(
        """
        MERGE (c:Company {code: $code})
        SET c.name = $name,
            c.price = $price,
            c.market_cap = $market_cap,
            c.float_market_cap = $float_market_cap,
            c.total_shares = $total_shares,
            c.float_shares = $float_shares,
            c.list_date = $list_date,
            c.source = $source,
            c.updated_at = $now
        WITH c
        MATCH (src:DataSource {name: $source})
        MERGE (c)-[:SOURCED_FROM]->(src)
        """,
        code=code,
        name=basic.get("name") or code,
        price=basic.get("price"),
        market_cap=basic.get("market_cap"),
        float_market_cap=basic.get("float_market_cap"),
        total_shares=basic.get("total_shares"),
        float_shares=basic.get("float_shares"),
        list_date=basic.get("list_date") or "",
        source=snapshot.get("source", "东方财富"),
        now=now,
    )
    stats["companies"] += 1

    industry = (basic.get("industry") or "").strip()
    if industry:
        session.run(
            """
            MATCH (c:Company {code: $code})
            MERGE (i:Industry {name: $industry})
            ON CREATE SET i.created_at = $now
            SET i.updated_at = $now
            MERGE (c)-[:IN_INDUSTRY]->(i)
            """,
            code=code,
            industry=industry,
            now=now,
        )
        stats["industries"] += 1
        stats["relations"] += 1

    for concept in snapshot.get("concepts") or []:
        concept_name = (concept.get("name") or "").strip()
        concept_code = (concept.get("code") or concept_name).strip()
        if not concept_name:
            continue
        session.run(
            """
            MATCH (c:Company {code: $code})
            MERGE (k:Concept {code: $concept_code})
            ON CREATE SET k.created_at = $now, k.name = $concept_name
            SET k.name = $concept_name, k.updated_at = $now
            MERGE (c)-[r:HAS_CONCEPT]->(k)
            SET r.heat = $heat, r.updated_at = $now
            """,
            code=code,
            concept_code=concept_code,
            concept_name=concept_name,
            heat=concept.get("heat"),
            now=now,
        )
        stats["concepts"] += 1
        stats["relations"] += 1

    for related in snapshot.get("related_stocks") or []:
        related_code = normalize_stock_code(related.get("code") or "")
        if not related_code or related_code == code:
            continue
        session.run(
            """
            MATCH (c:Company {code: $code})
            MERGE (r:Company {code: $related_code})
            ON CREATE SET r.name = $related_code, r.created_at = $now
            SET r.updated_at = $now
            MERGE (c)-[rel:RELATED_TO]->(r)
            SET rel.change_pct = $change_pct, rel.source = $source, rel.updated_at = $now
            """,
            code=code,
            related_code=related_code,
            change_pct=related.get("change_pct"),
            source=snapshot.get("source", "东方财富"),
            now=now,
        )
        stats["relations"] += 1

    return stats


def sync_stock_to_neo4j(stock_code: str, *, force: bool = False) -> dict[str, Any]:
    """抓取东方财富数据并写入 Neo4j，返回同步结果摘要。"""
    code = normalize_stock_code(stock_code)

    if not force and is_graph_fresh(code):
        summary = get_company_summary(code)
        logger.info("跳过同步 %s：图谱数据仍在有效期内", code)
        message = (
            f"图谱数据仍有效（{SYNC_TTL_SECONDS // 3600} 小时内无需重复同步）"
            if SYNC_TTL_SECONDS >= 3600
            else f"图谱数据仍有效（{max(SYNC_TTL_SECONDS // 60, 1)} 分钟内无需重复同步）"
        )
        return {
            "stock_code": code,
            "company_name": summary.get("name"),
            "industry": summary.get("industry"),
            "concept_count": 0,
            "related_count": 0,
            "stats": {},
            "errors": [],
            "status": "skipped",
            "message": message,
        }

    snapshot = fetch_stock_snapshot(code)
    driver = get_driver()
    driver.verify_connectivity()
    with driver.session() as session:
        ensure_schema(session)
        stats = _upsert_company_graph(session, snapshot)

    return {
        "stock_code": code,
        "company_name": (snapshot.get("basic") or {}).get("name"),
        "industry": (snapshot.get("basic") or {}).get("industry"),
        "concept_count": len(snapshot.get("concepts") or []),
        "related_count": len(snapshot.get("related_stocks") or []),
        "stats": stats,
        "errors": snapshot.get("errors") or [],
        "status": "ok" if (snapshot.get("basic") or {}).get("name") else "partial",
    }


def run_cypher(cypher: str, params: dict | None = None) -> list[dict[str, Any]]:
    driver = get_driver()
    with driver.session() as session:
        result = session.run(cypher, params or {})
        return [record.data() for record in result]


def company_exists(stock_code: str) -> bool:
    code = normalize_stock_code(stock_code)
    rows = run_cypher(
        "MATCH (c:Company {code: $code}) RETURN c.code AS code LIMIT 1",
        {"code": code},
    )
    return bool(rows)
