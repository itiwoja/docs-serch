"""SQLite FTS5 によるチャンクの保存と全文索引。"""
from __future__ import annotations

import sqlite3
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path

from ..domain.analysis import IndexName
from ..domain.model import Chunk, ChunkId, DocumentType
from ..domain.ports import IndexMatch


@dataclass(frozen=True)
class Fts5Table:
    tokenize: str            # FTS5 の tokenize= に渡す文字列（例：unicode61、trigram、unicode61 tokenchars '-_.:/'）
    title_weight: float = 3.0  # bm25 で title 列を本文の何倍重くするか


def _table(index: IndexName) -> str:
    return f"f_{index}"


def _quote(term: str) -> str:
    return '"' + term.replace('"', '""') + '"'


class SqliteKnowledgeStore:
    """ChunkRepository・FullTextIndex・KnowledgeStore を 1 つの DB で実装する。"""

    def __init__(self, path: Path | str, tables: Mapping[IndexName, Fts5Table]):
        self._con = sqlite3.connect(path)
        self._tables = dict(tables)
        self._create()

    def _create(self):
        ddl = ["CREATE TABLE IF NOT EXISTS chunks(id INTEGER PRIMARY KEY, type TEXT, path TEXT,"
               " title TEXT, heading TEXT, body TEXT)",
               "CREATE TABLE IF NOT EXISTS kc_meta(key TEXT PRIMARY KEY, value TEXT)"]
        ddl += [f"CREATE VIRTUAL TABLE IF NOT EXISTS {_table(i)} USING fts5(title, body, tokenize={_quote(t.tokenize)})"
                for i, t in self._tables.items()]
        try:
            self._con.executescript(";\n".join(ddl) + ";")
        except sqlite3.OperationalError as e:
            raise ValueError(f"FTS5 の索引を作れない（tokenize の設定を確かめる）: {e}") from None

    # KnowledgeStore
    def reset(self) -> None:
        old = [r[0] for r in self._con.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND sql LIKE 'CREATE VIRTUAL TABLE%' AND name LIKE 'f\\_%' ESCAPE '\\'")]
        self._con.executescript("DROP TABLE IF EXISTS chunks; DROP TABLE IF EXISTS kc_meta;" +
                                "".join(f"DROP TABLE IF EXISTS {_quote(t)};" for t in old))
        self._create()

    def get_meta(self, key: str) -> str | None:
        r = self._con.execute("SELECT value FROM kc_meta WHERE key=?", (key,)).fetchone()
        return r[0] if r else None

    def set_meta(self, key: str, value: str) -> None:
        self._con.execute("INSERT OR REPLACE INTO kc_meta(key, value) VALUES(?, ?)", (key, value))

    def count(self) -> int:
        return self._con.execute("SELECT count(*) FROM chunks").fetchone()[0]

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
               f" ORDER BY bm25({t}, {float(self._tables[index].title_weight)}, 1.0) LIMIT ?")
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
