import logging
from pathlib import Path
from typing import Any, TypedDict

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from langgraph.graph import END, StateGraph
from pydantic import BaseModel, Field, field_validator

from backend.config import PORT
from backend.data.auction_scanner import (
    is_trading_day_scan_window,
    load_volume_templates,
    scan_high_open_auction,
    scan_with_volume_match,
)
from backend.data.neo4j_graph_sync import sync_stock_to_neo4j
from backend.logging_config import setup_logging
from backend.multi_agent import (
    analyzer_agent,
    plan_agent,
    reflection_agent,
    retriever_agent,
)

setup_logging()
logger = logging.getLogger(__name__)

app = FastAPI(title="金融股票多智能体GraphRAG记忆系统")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:4173",
        "http://127.0.0.1:4173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class AnalyzeBody(BaseModel):
    stock_code: str = Field(..., min_length=4, max_length=6, description="股票代码")
    query: str = Field(
        default="分析股票投资价值与风险",
        description="分析需求描述",
    )

    @field_validator("stock_code")
    @classmethod
    def validate_stock_code(cls, value: str) -> str:
        code = value.strip()
        if not code.isdigit():
            raise ValueError("股票代码应为 4～6 位数字")
        return code


class AgentState(TypedDict, total=False):
    stock_code: str
    query: str
    plan: str
    short_term_mode: bool
    graph_data: dict
    analysis: str
    reflection: str
    final_report: str


workflow = StateGraph(AgentState)
workflow.add_node("plan", plan_agent)
workflow.add_node("retrieve", retriever_agent)
workflow.add_node("analyze", analyzer_agent)
workflow.add_node("reflection", reflection_agent)

workflow.set_entry_point("plan")
workflow.add_edge("plan", "retrieve")
workflow.add_edge("retrieve", "analyze")
workflow.add_edge("analyze", "reflection")
workflow.add_edge("reflection", END)

agent = workflow.compile()


def _initial_state(stock_code: str, query: str) -> AgentState:
    return {
        "stock_code": stock_code.strip(),
        "query": query.strip() or "分析股票投资价值与风险",
        "plan": "",
        "short_term_mode": False,
        "graph_data": {},
        "analysis": "",
        "reflection": "",
        "final_report": "",
    }


def _run_agent(stock_code: str, query: str) -> dict[str, Any]:
    try:
        return agent.invoke(_initial_state(stock_code, query))
    except RuntimeError as exc:
        logger.exception("分析任务配置或运行时错误")
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("分析任务失败")
        raise HTTPException(
            status_code=500,
            detail="分析任务失败，请查看后端终端日志或稍后重试。",
        ) from exc


def _run_sync(stock_code: str, *, force: bool = True) -> dict[str, Any]:
    try:
        return sync_stock_to_neo4j(stock_code.strip(), force=force)
    except RuntimeError as exc:
        logger.exception("同步任务配置或运行时错误")
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("同步任务失败")
        raise HTTPException(
            status_code=500,
            detail="同步失败，请确认 Neo4j 已启动且 .env 配置正确。",
        ) from exc


@app.get("/api/health")
def api_health():
    return {"status": "ok", "service": "financial-stock-analyst"}


@app.post("/api/sync/{stock_code}")
def api_sync_stock(stock_code: str, force: bool = True):
    """从东方财富抓取数据并写入 Neo4j 知识图谱。"""
    code = stock_code.strip()
    if not code.isdigit():
        raise HTTPException(status_code=400, detail="股票代码应为数字")
    return _run_sync(code, force=force)


@app.post("/api/analyze")
def api_analyze(body: AnalyzeBody):
    """网页前端使用的 JSON 接口。"""
    return _run_agent(body.stock_code, body.query)


class AuctionScanBody(BaseModel):
    min_gap: float = Field(default=4.0, ge=0, le=20, description="竞价高开下限(%)")
    max_gap: float = Field(default=10.0, ge=0, le=30, description="竞价高开上限(%)")
    match_volume: bool = Field(default=True, description="是否匹配相似量柱")
    template_ids: list[str] = Field(default_factory=list, description="量柱模板 id 列表")
    custom_patterns: list[dict[str, Any]] = Field(
        default_factory=list,
        description='自定义量柱，如 [{"name":"我的模板","volumes":[1,2,3]}]',
    )
    top_n: int = Field(default=30, ge=1, le=100)
    min_similarity: float = Field(default=0.72, ge=0, le=1)


@app.get("/api/auction/window")
def api_auction_window():
    """当前是否适合执行 9:25 后竞价扫描。"""
    return is_trading_day_scan_window()


@app.get("/api/auction/templates")
def api_auction_templates():
    return {"templates": load_volume_templates()}


@app.post("/api/auction/scan")
def api_auction_scan(body: AuctionScanBody):
    """扫描竞价高开股票，按行业板块涨跌幅排序；可选量柱相似推荐。"""
    if body.min_gap > body.max_gap:
        raise HTTPException(status_code=400, detail="高开下限不能大于上限")
    try:
        if body.match_volume and (body.template_ids or body.custom_patterns or True):
            return scan_with_volume_match(
                min_gap=body.min_gap,
                max_gap=body.max_gap,
                template_ids=body.template_ids or None,
                custom_patterns=body.custom_patterns or None,
                top_n=body.top_n,
                min_similarity=body.min_similarity,
            )
        return scan_high_open_auction(min_gap=body.min_gap, max_gap=body.max_gap)
    except Exception as exc:
        logger.exception("竞价扫描失败")
        raise HTTPException(status_code=500, detail=f"竞价扫描失败：{exc}") from exc


@app.post("/analyze/{stock_code}")
def analyze_stock(stock_code: str, query: str = "分析股票投资价值与风险"):
    code = stock_code.strip()
    if not code.isdigit():
        raise HTTPException(status_code=400, detail="股票代码应为数字")
    return _run_agent(code, query)


WEB_ROOT = Path(__file__).resolve().parent.parent / "web"
_WEB_ASSETS = WEB_ROOT / "assets"


@app.get("/")
def web_index():
    """托管静态网页（前端），与 /api/* 后端接口分离。"""
    index = WEB_ROOT / "index.html"
    if not index.is_file():
        return {"detail": "Web UI 未找到，请确认 web/index.html 存在。"}
    return FileResponse(index)


@app.get("/favicon.ico", include_in_schema=False)
def favicon_ico():
    """避免浏览器请求站点图标时出现 404。"""
    svg = _WEB_ASSETS / "favicon.svg"
    if svg.is_file():
        return FileResponse(svg, media_type="image/svg+xml")
    return Response(status_code=204)


if _WEB_ASSETS.is_dir():
    app.mount("/assets", StaticFiles(directory=_WEB_ASSETS), name="web_assets")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="0.0.0.0", port=PORT)
