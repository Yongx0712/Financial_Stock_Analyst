import re

class RAGDocumentParser:
    def clean_text(self, text: str) -> str:
        text = re.sub(r"\n+","\n",text)
        text = re.sub(r" +"," ",text)
        return text.strip()

    def split_chunk(self, text: str, size=512) -> list[str]:
        chunks, cur = [], ""
        for line in text.split("\n"):
            if len(cur)+len(line) > size:
                chunks.append(cur.strip())
                cur = ""
            cur += line+"\n"
        if cur:
            chunks.append(cur.strip())
        return chunks