"""项目配置：统一加载 .env 与常用环境变量。"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
load_dotenv(ROOT_DIR / ".env")


def env_int(key: str, default: int) -> int:
    raw = os.getenv(key)
    if raw is None or not raw.strip():
        return default
    return int(raw)


PORT = env_int("PORT", 8000)
SYNC_TTL_SECONDS = env_int("SYNC_TTL_SECONDS", 3600)
