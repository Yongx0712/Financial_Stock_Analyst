"""一键同步：东方财富 -> Neo4j 知识图谱。"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.data.neo4j_graph_sync import sync_stock_to_neo4j


def main() -> int:
    parser = argparse.ArgumentParser(description="从东方财富同步股票数据到 Neo4j")
    parser.add_argument("stock_code", help="股票代码，例如 600519")
    parser.add_argument(
        "--force",
        action="store_true",
        help="强制重新抓取，忽略缓存有效期",
    )
    args = parser.parse_args()

    result = sync_stock_to_neo4j(args.stock_code, force=True)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    if result.get("errors"):
        return 1
    return 0 if result.get("status") in {"ok", "skipped"} and result.get("company_name") else 1


if __name__ == "__main__":
    sys.exit(main())
