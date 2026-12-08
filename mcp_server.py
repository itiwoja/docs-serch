#!/usr/bin/env python3
"""ナレッジセンターの MCP サーバー（stdio）。ツール kc_search を出す。

  .venv/bin/python mcp_server.py
"""
from pathlib import Path

from mcp.server.mcpserver import MCPServer

import kc

GUIDE = (Path(__file__).resolve().parent / "query_guide.md").read_text(encoding="utf-8")
server = MCPServer("knowledge-center")


@server.tool(name="kc_search", description=GUIDE)
def kc_search(queries: list[str], k: int = 5) -> str:
    """queries: 空白区切りのキーワード列を 2〜4 本。k: 返す件数。"""
    res = kc.search(queries, mode="hybrid", k=k)
    if not res:
        return "該当なし。キーワードを変えて（言い換え・英語・コードだけ）もう一度検索する。"
    return "\n\n".join(
        f"[{i}] {r['path']} :: {r['heading']}\n{r['body']}" for i, r in enumerate(res, 1)
    )


if __name__ == "__main__":
    server.run()
