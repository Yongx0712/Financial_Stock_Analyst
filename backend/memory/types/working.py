from ..base import BaseMemory, MemoryConfig, MemoryItem
import time

class WorkingMemory(BaseMemory):
    def __init__(self, config: MemoryConfig):
        super().__init__(config)
        self.mem: list[MemoryItem] = []

    def add(self, item: MemoryItem):
        item.timestamp = time.time()
        self.mem.append(item)
        self._clean_ttl()

    def retrieve(self, query: str) -> list[MemoryItem]:
        return self.mem[-self.config.top_k:]

    def clear(self):
        self.mem.clear()

    def _clean_ttl(self):
        now = time.time()
        self.mem = [x for x in self.mem if now - x.timestamp < self.config.ttl]