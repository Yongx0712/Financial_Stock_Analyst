from backend.multi_agent.llm import get_llm



llm = get_llm()



_SHORT_TERM_KEYWORDS = (

    "短线", "明日", "明天", "买点", "卖点", "止盈", "止损", "盘中", "涨停", "连板", "打板", "低吸",

)





def _is_short_term_query(query: str) -> bool:

    q = query or ""

    return any(k in q for k in _SHORT_TERM_KEYWORDS)





def plan_agent(state):

    stock_code = state["stock_code"]

    query = state.get("query") or ""

    short_term = _is_short_term_query(query)



    if short_term:

        prompt = f"""

你是 A 股短线交易规划师。用户问题：{query}

股票代码：{stock_code}



请针对用户问题制定分析步骤（4～6 条编号清单），聚焦：

1. 核对实时行情（价格、连板、是否 ST）

2. 近几日 K 线与关键均线/支撑阻力

3. 结合用户问题给出明日/短线买点、卖点及依据

4. 列出数据缺口与风险



不要写基本面长篇、产业链、股东高管（除非用户问到）。

只输出步骤清单，不要多余文字。

"""

    else:

        prompt = f"""

你是金融投研规划师。用户问题：{query}

股票代码：{stock_code}



请围绕用户问题制定 GraphRAG 分析步骤（4～6 条编号清单），可含：

公司基本面与行业、图谱关联风险、与用户问题直接相关的结论。

不要偏离用户问题。只输出步骤清单，不要多余文字。

"""

    plan = llm.invoke(prompt).content

    return {"plan": plan, "short_term_mode": short_term}

