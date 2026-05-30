from backend.core.graphrag_core import stock_graph_retrieve

from backend.data.market_context import build_market_context, format_market_context_for_llm

from backend.data.neo4j_graph_sync import sync_stock_to_neo4j





def retriever_agent(state):

    stock_code = state["stock_code"]

    query = state["query"]

    # 图谱可按 TTL 跳过；实时行情每次分析都重新拉取

    sync_result = sync_stock_to_neo4j(stock_code, force=False)

    graph_data = stock_graph_retrieve(stock_code, query)

    market_ctx = build_market_context(stock_code)

    graph_data["sync_result"] = sync_result

    graph_data["market_context"] = market_ctx

    graph_data["market_context_text"] = format_market_context_for_llm(market_ctx)

    return {"graph_data": graph_data}

