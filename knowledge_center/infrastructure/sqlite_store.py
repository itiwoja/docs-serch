"""SQLite FTS5 によるチャンクの保存と全文索引。"""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator
from pathlib import Path

from ..domain.analysis import IndexName
from ..domain.model import Chunk, ChunkId, DocumentType
from ..domain.ports import IndexMatch

TITLE_WEIGHT = 3.0  # bm25 で title 列を本文の何倍重くするか

TOKENIZERS = {
    IndexName.UNICODE61: "tokenize='unicode61'",
    IndexName.TRIGRAM: "tokenize='trigram'",
    IndexName.MECAB: "tokenize=\"unicode61 tokenchars '-_.:/'\"",  # 分かち書き済みの語を空白で区切る
    IndexName.MECAB_GUARD: "tokenize=\"unicode61 tokenchars '-_.:/'\"",
}


def _table(index: IndexName) -> str:
    return f"f_{index.value}"


def _quote(term: str) -> str:
    return '"' + term.replace('"', '""') + '"'


class SqliteKnowledgeStore:
    """ChunkRepository・FullTextIndex・KnowledgeStore を 1 つの DB で実装する。"""

    def __init__(self, path: Path | str):
        self._con = sqlite3.connect(path)
        self._create()

    def _create(self):
        ddl = ["CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, type TEXT, path TEXT,"
               " title TEXT, heading TEXT, body TEXT)"]
        ddl += [f"CREATE VIRTUAL TABLE IF NOT EXISTS {_table(i)} USING fts5(title, body, {tok})"
                for i, tok in TOKENIZERS.items()]
        self._con.executescript(";\n".join(ddl) + ";")

    # KnowledgeStore
    def reset(self) -> None:
        self._con.executescript("DROP TABLE IF EXISTS chunks;" +
                                "".join(f"DROP TABLE IF EXISTS {_table(i)};" for i in TOKENIZERS))
        self._create()

    def commit(self) -> None:
        self._con.commit()

    def close(self) -> None:
        self._con.close()

    # ChunkRepository
    def add(self, chunk: Chunk) -> Chunk:
        cur = self._con.execute(
            "INSERT INTO chunks(type,path,title,heading,body) VALUES(?,?,?,?,?)",
            (chunk.type.value, chunk.path, chunk.title, chunk.heading, chunk.body))
        return chunk.with_id(ChunkId(cur.lastrowid))

    @staticmethod
    def _row(r) -> Chunk:
        cid, typ, path, title, heading, body = r
        return Chunk(path, DocumentType(typ), title, heading, body, ChunkId(cid))

    def get(self, cid: ChunkId) -> Chunk | None:
        r = self._con.execute("SELECT id,type,path,title,heading,body FROM chunks WHERE id=?", (cid,)).fetchone()
        return self._row(r) if r else None

    def all(self) -> Iterator[Chunk]:
        for r in self._con.execute("SELECT id,type,path,title,heading,body FROM chunks"):
            yield self._row(r)

    # FullTextIndex
    def add_to_index(self, index: IndexName, cid: ChunkId, title: str, body: str) -> None:
        self._con.execute(f"INSERT INTO {_table(index)}(rowid,title,body) VALUES(?,?,?)", (cid, title, body))

    def match_any(self, index: IndexName, terms: list[str], limit: int) -> list[IndexMatch]:
        if not terms:
            return []
        t = _table(index)
        sql = (f"SELECT rowid, title || ' ' || body FROM {t} WHERE {t} MATCH ?"
               f" ORDER BY bm25({t}, {TITLE_WEIGHT}, 1.0) LIMIT ?")
        try:
            rows = self._con.execute(sql, (" OR ".join(_quote(x) for x in terms), limit)).fetchall()
        except sqlite3.OperationalError:
            return []
        return [IndexMatch(ChunkId(cid), text) for cid, text in rows]


class SqliteFullTextIndex:
    """FullTextIndex のポートに合わせた窓口（add の名前が ChunkRepository とぶつかるため分ける）。"""

    def __init__(self, store: SqliteKnowledgeStore):
        self._store = store

    def add(self, index: IndexName, cid: ChunkId, title: str, body: str) -> None:
        self._store.add_to_index(index, cid, title, body)

    def match_any(self, index: IndexName, terms: list[str], limit: int) -> list[IndexMatch]:
        return self._store.match_any(index, terms, limit)
