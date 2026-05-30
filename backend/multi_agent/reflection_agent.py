from backend.multi_agent.llm import get_llm

from backend.multi_agent.prompts import GROUNDING_RULES

from backend.multi_agent.planner_agent import _is_short_term_query



llm = get_llm()





def reflection_agent(state):

    analysis = state["analysis"]

    query = state.get("query") or ""

    graph_data = state.get("graph_data") or {}

    market_text = graph_data.get("market_context_text") or ""



    short_term = state.get("short_term_mode")

    if short_term is None:

        short_term = _is_short_term_query(query)



    focus = (

        "用户要的是短线明日买卖点：检查是否给出买点、卖点、价位、依据；删废话；"

        "若原文把非 ST 股票写成 ST，必须改正。"

        if short_term

        else "检查是否直接回答了用户问题；删废话与重复。"

    )



    prompt = f"""

你是风控与研报编辑。对下列初稿做校验并重写为「终稿」。



【用户问题】{query}



【实时行情（事实校验依据）】

{market_text}



【初稿】

{analysis}



【编辑要求】

1. {focus}

2. 不得新增上下文中不存在的数字或事实。

3. 终稿比初稿更短、更聚焦，去掉套话和推销式结尾。

4. 若初稿已正确且简洁，可微调措辞，勿无谓扩写。



{GROUNDING_RULES}



只输出终稿正文，不要写「反思过程」「编辑说明」。

"""

    final_report = llm.invoke(prompt).content

    return {

        "reflection": "已按用户问题与实时数据校验并精简终稿",

        "final_report": final_report,

    }

