"""项目入口：在项目根目录运行 `python main.py`。"""

from backend.config import PORT
from backend.main import app

__all__ = ["app"]

if __name__ == "__main__":
    import uvicorn

    uvicorn.run("backend.main:app", host="0.0.0.0", port=PORT)
