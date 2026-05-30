import sqlite3
import os

class DocumentStore:
    def __init__(self, db_path="./memory_doc.db"):
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self._init_table()

    def _init_table(self):
        self.conn.execute("""
        CREATE TABLE IF NOT EXISTS docs (
            id TEXT PRIMARY KEY,
            content TEXT,
            meta TEXT
        )
        """)