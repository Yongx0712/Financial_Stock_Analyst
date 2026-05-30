from pydantic import BaseModel
from typing import Optional, Dict, Any

class MemoryConfig(BaseModel):
    """记忆全局配置"""
    ttl: int = 3600
    top_k: int = 5
    chunk_size: int = 512

class MemoryItem(BaseModel):
    """单条记忆基础结构"""
    id: Optional[str] = None
    content: str
    metadata: Dict[str, Any] = {}
    timestamp: float = 0.0

class BaseMemory:
    """记忆基类，所有记忆继承"""
    def __init__(self, config: MemoryConfig = None):
        self.config = config or MemoryConfig()

    def add(self, item: MemoryItem):
        raise NotImplementedError

    def retrieve(self, query: str) -> list[MemoryItem]:
        raise NotImplementedError

    def clear(self):
        raise NotImplementedError