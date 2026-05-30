import os
from dotenv import load_dotenv
from langchain_openai import OpenAIEmbeddings

load_dotenv()

class EmbeddingService:
    def __init__(self):
        self.embedding = OpenAIEmbeddings(
            api_key=os.getenv("LLM_API_KEY"),
            base_url=os.getenv("LLM_BASE_URL"),
            model="text-embedding-v3"
        )

    def embed_text(self, text: str) -> list[float]:
        return self.embedding.embed_query(text)

    def embed_batch(self, texts: list[str]) -> list[list[float]]:
        return self.embedding.embed_documents(texts)

# 全局单例
embedding_service = EmbeddingService()