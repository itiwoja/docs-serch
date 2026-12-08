"""ドメインが外に求めるもの（リポジトリ・索引・コーパス）。実装は infrastructure に置く。"""
from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Protocol

from .analysis import IndexName
from .model import Chunk, ChunkId, SourceDocument


class Corpus(Protocol):
    def documents(self) -> Iterable[SourceDocument]: ...


class ChunkRepository(Protocol):
    def add(self, chunk: Chunk) -> Chunk: ...
    def get(self, cid: ChunkId) -> Chunk | None: ...
    def all(self) -> Iterable[Chunk]: ...


@dataclass(frozen=True)
class IndexMatch:
    chunk_id: ChunkId
    indexed_text: str  # 索引に入っている形（title と body をつないだもの）


class FullTextIndex(Protocol):
    def add(self, index: IndexName, cid: ChunkId, title: str, body: str) -> None: ...

    def match_any(self, index: IndexName, terms: list[str], limit: int) -> list[IndexMatch]:
        """terms のどれかを含むチャンクを関連度の高い順に返す。"""
        ...


class KnowledgeStore(Protocol):
    """取り込みのトランザクション境界。"""

    def reset(self) -> None: ...
    def commit(self) -> None: ...
