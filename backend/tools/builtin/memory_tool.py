from backend.memory.manager import memory_manager

def memory_recall_tool(query: str) -> str:
    res = memory_manager.recall_all(query)
    return "\n".join([str(item.content) for item in res])