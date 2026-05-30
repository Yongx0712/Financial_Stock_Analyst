##空规范骨架，你可自行扩展
from ..base import BaseMemory, MemoryConfig, MemoryItem

class PerceptualMemory(BaseMemory):
    def __init__(self, config: MemoryConfig):
        super().__init__(config)

    def add(self, item: MemoryItem):
        pass

    def retrieve(self, query: str) -> list[MemoryItem]:
        return []

    def clear(self):
        pass