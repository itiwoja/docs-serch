"""MCP サーバー（stdio）。ツール kc_search を出す。

  .venv/bin/python -m knowledge_center.interfaces.mcp_server

設定は環境変数 KC_CONFIG のファイル（無ければ kc.toml）。検索方式は search.default_mode。
"""
from __future__ import annotations

from pathlib import Path

from mcp.server.mcpserver import MCPServer

from ..bootstrap import build_app
from ..domain.model import SearchQuery

GUIDE = (Path(__file__).resolve().parent / "query_guide.md").read_text(encoding="utf-8")
NOT_FOUND = "該当なし。キーワードを変えて（言い換え・英語・コードだけ）もう一度検索する。"

server = MCPServer("knowledge-center")
_app = None


def app():
    global _app
    if _app is None:
        _app = build_app()
    return _app


@server.tool(name="kc_search", description=GUIDE)
def kc_search(queries: list[str], k: int = 5) -> str:
    """queries: 空白区切りのキーワード列を 2〜4 本。k: 返す件数。"""
    a = app()
    try:
        hits = a.search.execute(SearchQuery(tuple(queries), None, k))
    except ValueError:
        return NOT_FOUND
    if not hits:
        return NOT_FOUND
    n = a.config.search.max_chars
    return "\n\n".join(f"[{h.rank}] {h.chunk.path} :: {h.chunk.heading}\n{h.excerpt(n)}" for h in hits)


def main():
    server.run()


if __name__ == "__main__":
    main()
