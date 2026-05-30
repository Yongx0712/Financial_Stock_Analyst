from typing import Optional

from .base import BaseMemory, MemoryConfig
from .types.working import WorkingMemory
from .types.episodic import EpisodicMemory
from .types.semantic import SemanticMemory
from .types.perceptual import PerceptualMemory

class MemoryManager:
    def __init__(self, config: Optional[MemoryConfig] = None):
        cfg = config or MemoryConfig()
        self.working = WorkingMemory(cfg)
        self.episodic = EpisodicMemory(cfg)
        self.semantic = SemanticMemory(cfg)
        self.perceptual = PerceptualMemory(cfg)

    def recall_all(self, query: str) -> list:
        """聚合四类记忆召回结果"""
        res = []
        res.extend(self.working.retrieve(query))
        res.extend(self.episodic.retrieve(query))
        res.extend(self.semantic.retrieve(query))
        res.extend(self.perceptual.retrieve(query))
        return res

# 全局记忆管理器单例
memory_manager = MemoryManager()