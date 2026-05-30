from .document_parser import RAGDocumentParser
from ..embedding import embedding_service
from ..storage.qdrant_store import QdrantStore
from ..storage.neo4j_store import Neo4jStore

class RAGPipeline:
    def __init__(self):
        self.parser = RAGDocumentParser()
        self.embed = embedding_service
        self.qdrant = QdrantStore()
        self.neo4j = Neo4jStore()

    def retrieve(self, query: str):
        vec = self.embed.embed_text(query)
        # 后续可扩展向量+图谱融合检索
        return []