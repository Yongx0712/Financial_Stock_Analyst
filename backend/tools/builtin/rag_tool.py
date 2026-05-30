from backend.memory.rag.rag_pipeline import RAGPipeline

_rag_pipe = RAGPipeline()

def rag_search_tool(stock_code: str, query: str):
    return _rag_pipe.retrieve(query)