"""ナレッジセンターのドメインモデル（エンティティと値オブジェクト）。

ユビキタス言語
  資料（SourceDocument） : コーパスの 1 ファイル。種類は knowledge / specs / logs など
  チャンク（Chunk）      : 検索の単位。資料を見出しや空行で切った断片。ナレッジは 1 件まるごと
  検索方式（SearchMode） : どの索引と順位付けで引くか
  検索ヒット（SearchHit）: 検索結果の 1 件（順位とチャンク）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import NewType

ChunkId = NewType("ChunkId", int)


@dataclass(frozen=True)
class DocumentType:
    """資料の種類。コーパス直下のフォルダ名（knowledge / specs / logs）。"""

    value: str

    KNOWLEDGE = "knowledge"

    def __post_init__(self):
        if not self.value:
            raise ValueError("DocumentType は空にできない")

    @property
    def is_knowledge(self) -> bool:
        return self.value == self.KNOWLEDGE

    def __str__(self) -> str:
        return self.value


class DocumentFormat(StrEnum):
    MARKDOWN = "markdown"
    LOG = "log"


@dataclass(frozen=True)
class SourceDocument:
    path: str  # プロジェクトのルートからの相対パス（評価の正解はこの形で書く）
    type: DocumentType
    format: DocumentFormat
    text: str


@dataclass(frozen=True)
class Chunk:
    """検索の単位。id は保存した時に決まる。"""

    path: str
    type: DocumentType
    title: str
    heading: str
    body: str
    id: ChunkId | None = None

    @property
    def headline(self) -> str:
        """索引の title 列に入れる文字列（資料の題と見出し）。"""
        return f"{self.title} {self.heading}"

    def with_id(self, cid: ChunkId) -> "Chunk":
        return Chunk(self.path, self.type, self.title, self.heading, self.body, cid)


SearchMode = str  # 検索方式の名前（設定の modes のキー。例：hybrid・grep・mecab_guard）


@dataclass(frozen=True)
class SearchQuery:
    """1 回の検索の依頼。キーワード列を 1 本以上。複数あれば RRF で合算する。mode が None なら既定の検索方式。"""

    keywords: tuple[str, ...]
    mode: SearchMode | None = None
    limit: int = 5

    def __post_init__(self):
        kws = tuple(k for k in self.keywords if k and k.strip())
        if not kws:
            raise ValueError("クエリが空")
        if self.limit < 1:
            raise ValueError("limit は 1 以上")
        object.__setattr__(self, "keywords", kws)


@dataclass(frozen=True)
class SearchHit:
    rank: int
    chunk: Chunk = field(repr=False)

    def excerpt(self, max_chars: int) -> str:
        body = self.chunk.body
        return body if len(body) <= max_chars else body[:max_chars] + "…"
