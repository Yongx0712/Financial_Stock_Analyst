import os
from typing import Any

_neo4j_ok: bool | None = None
_neo4j_last_error: str | None = None


def _check_neo4j() -> bool:
    global _neo4j_ok, _neo4j_last_error
    if _neo4j_ok is True:
        return True

    uri = os.getenv("NEO4J_URI")
    username = os.getenv("NEO4J_USER")
    password = os.getenv("NEO4J_PASSWORD")
    if not uri or not username or not password:
        _neo4j_last_error = "环境变量不完整"
        _neo4j_ok = False
        return False

    try:
        from backend.data.neo4j_graph_sync import run_cypher

        run_cypher("RETURN 1 AS ok")
        _neo4j_last_error = None
        _neo4j_ok = True
        return True
    except Exception as e:
        _neo4j_last_error = str(e)
        _neo4j_ok = False
        return False


def _rows_to_text(title: str, rows: list) -> str:
    if not rows:
        return f"{title}：无数据。"
    lines = [f"=== {title} ==="]
    for i, row in enumerate(rows, 1):
        lines.append(f"{i}. {row}")
    return "\n".join(lines)


def stock_graph_retrieve(stock_code: str, query: str):
    """GraphRAG 思路：Neo4j 局部子图 + 一跳关联作为全局上下文（不依赖 graphrag index 产物）。"""
    if not _check_neo4j():
        hint = (
            "Neo4j 未配置或无法连接。请检查：1）.env 中 NEO4J_URI、NEO4J_USER、NEO4J_PASSWORD；"
            "2）本机 Neo4j 是否已启动。"
        )
        if _neo4j_last_error:
            hint += f" 详情：{_neo4j_last_error}"
        return {
            "local_subgraph": [],
            "local_analysis": hint,
            "global_analysis": f"用户问题：{query}。无法检索图谱（数据库未连接）。",
        }

    from backend.data.neo4j_graph_sync import run_cypher

    cypher_local = """
    MATCH (c:Company {code:$stock_code})-[r*1..2]-(entity)
    RETURN c.name AS company, [rel IN r | type(rel)] AS relations,
           entity.name AS entity, labels(entity)[0] AS entity_type
    LIMIT 50
    """
    cypher_global = """
    MATCH (c:Company {code:$stock_code})-[r]-(entity)
    RETURN c.name AS company, type(r) AS relation,
           entity.name AS entity, labels(entity)[0] AS entity_type
    LIMIT 40
    """

    try:
        sub_graph = run_cypher(cypher_local, {"stock_code": stock_code})
    except Exception as e:
        return {
            "local_subgraph": [],
            "local_analysis": f"Neo4j 局部查询失败：{e}",
            "global_analysis": f"用户问题：{query}。全局关联查询未执行。",
        }

    try:
        global_rows = run_cypher(cypher_global, {"stock_code": stock_code})
    except Exception as e:
        global_rows = [{"error": str(e)}]

    local_text = _rows_to_text("局部（1～2 跳）子图", sub_graph)
    global_head = (
        f"用户问题：{query}。\n"
        "说明：若需使用官方 Microsoft GraphRAG 的 GlobalSearch/LocalSearch，"
        "需先对语料执行 graphrag index 并加载索引产物；当前用 Neo4j 一跳关联作为全局上下文补充。\n"
    )
    global_text = global_head + _rows_to_text("全局（一跳）关联", global_rows)

    return {
        "local_subgraph": sub_graph,
        "local_analysis": local_text,
        "global_analysis": global_text,
    }


def build_financial_graph(text: str, stock_code: str):
    """从东方财富抓取数据并写入 Neo4j 知识图谱。"""
    from backend.data.neo4j_graph_sync import sync_stock_to_neo4j

    result = sync_stock_to_neo4j(stock_code)
    name = result.get("company_name") or stock_code
    return f"已从东方财富同步 {name}({stock_code}) 到 Neo4j 知识图谱"
