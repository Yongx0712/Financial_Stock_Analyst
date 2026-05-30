from backend.multi_agent.llm import get_llm

from backend.multi_agent.prompts import (

    GENERAL_OUTPUT_FORMAT,

    GROUNDING_RULES,

    SHORT_TERM_OUTPUT_FORMAT,

)

from backend.multi_agent.planner_agent import _is_short_term_query



llm = get_llm()





def analyzer_agent(state):

    plan = state["plan"]

    query = state.get("query") or ""

    graph_data = state["graph_data"]

    market_text = graph_data.get("market_context_text") or "（实时行情未获取）"

    graph_local = graph_data.get("local_analysis") or ""

    graph_global = graph_data.get("global_analysis") or ""



    short_term = state.get("short_term_mode")

    if short_term is None:

        short_term = _is_short_term_query(query)

    output_fmt = SHORT_TERM_OUTPUT_FORMAT if short_term else GENERAL_OUTPUT_FORMAT



    prompt = f"""

你是 A 股投研分析师。请严格基于下方数据回答，禁止捏造。



【用户分析需求 — 必须逐条回答】

{query}



【分析步骤】

{plan}



【实时行情上下文 — 数字以此为准】

{market_text}



【图谱局部检索】

{graph_local}



【图谱全局关联】

{graph_global}



{GROUNDING_RULES}



{output_fmt}

"""

    analysis = llm.invoke(prompt).content

    return {"analysis": analysis}

