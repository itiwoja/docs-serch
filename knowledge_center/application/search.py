"""ユースケース：キーワード列からチャンクを探す。"""
from __future__ import annotations

from collections.abc import Mapping, Sequence

from ..domain.model import ChunkId, SearchHit, SearchMode, SearchQuery
from ..domain.ports import ChunkRepository
from ..domain.retrieval import Retriever, reciprocal_rank_fusion

CANDIDATES = 50  # 1 本のクエリ・1 つの Retriever から取る候補の数


class SearchKnowledge:
    """検索方式ごとに Retriever の組を持ち、クエリ × Retriever の結果を RRF で合算する。"""

    def __init__(self, chunks: ChunkRepository, strategies: Mapping[SearchMode, Sequence[Retriever]]):
        self._chunks, self._strategies = chunks, strategies

    @property
    def modes(self) -> list[SearchMode]:
        return list(self._strategies)

    def ranked_ids(self, query: SearchQuery) -> list[ChunkId]:
        retrievers = self._strategies[query.mode]
        lists = [r.retrieve(kw, CANDIDATES) for kw in query.keywords for r in retrievers]
        ranked = reciprocal_rank_fusion(lists) if len(lists) > 1 else lists[0]
        return ranked[:query.limit]

    def execute(self, query: SearchQuery) -> list[SearchHit]:
        hits = []
        for cid in self.ranked_ids(query):
            chunk = self._chunks.get(cid)
            if chunk is not None:
                hits.append(SearchHit(len(hits) + 1, chunk))
        return hits
