"""多智能体共用的 LLM 工厂。"""

from __future__ import annotations

import os

from langchain_openai import ChatOpenAI

from backend.config import ROOT_DIR  # noqa: F401 — 确保 .env 已加载


def get_llm() -> ChatOpenAI:
    api_key = os.getenv("LLM_API_KEY")
    model = os.getenv("LLM_MODEL_NAME")
    base_url = os.getenv("LLM_BASE_URL")
    if not api_key or not model or not base_url:
        raise RuntimeError(
            "大模型环境变量未配置，请检查 .env 中的 LLM_API_KEY / LLM_MODEL_NAME / LLM_BASE_URL"
        )
    return ChatOpenAI(
        api_key=api_key,
        model=model,
        base_url=base_url,
        temperature=0,
        timeout=120,
        max_retries=2,
    )
