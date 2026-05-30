import os
from dotenv import load_dotenv
from qdrant_client import QdrantClient

load_dotenv()

class QdrantStore:
    def __init__(self):
        self.client = QdrantClient(
            host=os.getenv("QDRANT_HOST"),
            port=int(os.getenv("QDRANT_PORT"))
        )

    def create_collection(self, name: str, vec_size: int = 1536):
        try:
            self.client.create_collection(
                collection_name=name,
                vectors_config={"size":vec_size,"distance":"Cosine"}
            )
        except Exception:
            pass