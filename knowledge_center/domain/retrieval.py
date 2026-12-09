"""1 本のクエリから候補を並べる方法（Retriever）と、順位の合算（RRF）。"""
from __future__ import annotations

from typing import Protocol

from .analysis import IndexName, QueryTermExtractor
from .model import ChunkId
from .ports import ChunkRepository, FullTextIndex
from .text import normalize, split_keywords


class Retriever(Protocol):
    def retrieve(self, query: str, limit: int) -> list[ChunkId]: ...


class FullTextRetriever:
    def __init__(self, index: FullTextIndex, name: IndexName, extractor: QueryTermExtractor):
        self._index, self._name, self._extractor = index, name, extractor

    def matches(self, query: str, limit: int):
        terms = self._extractor.terms(query)
        return (terms, self._index.match_any(self._name, terms, limit)) if terms else (terms, [])

    def retrieve(self, query: str, limit: int) -> list[ChunkId]:
        return [m.chunk_id for m in self.matches(query, limit)[1]]


class CoordinationRetriever:
    """全文検索の上位を「当たったクエリ語の種類数」で並べ直す（同数なら元の順）。"""

    def __init__(self, inner: FullTextRetriever):
        self._inner = inner

    def retrieve(self, query: str, limit: int) -> list[ChunkId]:
        terms, matches = self._inner.matches(query, limit)
        scored = []
        for rank, m in enumerate(matches):
            tokens = set(m.indexed_text.split())
            scored.append((-sum(1 for t in terms if t in tokens), rank, m.chunk_id))
        scored.sort()
        return [cid for *_, cid in scored]


class KeywordScanRetriever:
    """索引を使わず全チャンクを部分一致で数える（rg 相当の基準線）。"""

    def __init__(self, chunks: ChunkRepository):
        self._chunks = chunks

    def retrieve(self, query: str, limit: int) -> list[ChunkId]:
        terms = split_keywords(query)
        scored = []
        for c in self._chunks.all():
            text = normalize(f"{c.title} {c.heading} {c.body}")
            hit = sum(1 for t in terms if t in text)
            if hit:
                scored.append((hit, sum(text.count(t) for t in terms), c.id))
        scored.sort(reverse=True)
        return [cid for *_, cid in scored[:limit]]


def reciprocal_rank_fusion(lists: list[list[ChunkId]], k: int = 60,
                           weights: list[float] | None = None) -> list[ChunkId]:
    score: dict[ChunkId, float] = {}
    for i, lst in enumerate(lists):
        w = weights[i] if weights else 1.0
        for rank, cid in enumerate(lst):
            score[cid] = score.get(cid, 0) + w / (k + rank + 1)
    return sorted(score, key=lambda c: -score[c])
