"""ユースケース：キーワード列からチャンクを探す。"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from ..domain.model import ChunkId, SearchHit, SearchMode, SearchQuery
from ..domain.ports import ChunkRepository
from ..domain.retrieval import Retriever, reciprocal_rank_fusion


@dataclass(frozen=True)
class WeightedRetriever:
    retriever: Retriever
    weight: float = 1.0


class SearchKnowledge:
    """検索方式ごとに Retriever の組を持ち、クエリ × Retriever の結果を RRF で合算する。

    candidates : 1 本のクエリ・1 つの Retriever から取る候補の数
    rrf_k      : RRF の k
    """

    def __init__(self, chunks: ChunkRepository,
                 strategies: Mapping[SearchMode, Sequence[Retriever | WeightedRetriever]],
                 default_mode: SearchMode | None = None, candidates: int = 50, rrf_k: int = 60):
        self._chunks = chunks
        self._strategies = {m: [r if isinstance(r, WeightedRetriever) else WeightedRetriever(r) for r in rs]
                            for m, rs in strategies.items()}
        self.default_mode = default_mode or next(iter(self._strategies))
        self._candidates, self._rrf_k = candidates, rrf_k

    @property
    def modes(self) -> list[SearchMode]:
        return list(self._strategies)

    def ranked_ids(self, query: SearchQuery) -> list[ChunkId]:
        mode = query.mode or self.default_mode
        if mode not in self._strategies:
            raise ValueError(f"検索方式 {mode!r} は無い（あるもの: {', '.join(self._strategies)}）")
        lists, weights = [], []
        for kw in query.keywords:
            for wr in self._strategies[mode]:
                lists.append(wr.retriever.retrieve(kw, self._candidates))
                weights.append(wr.weight)
        ranked = reciprocal_rank_fusion(lists, self._rrf_k, weights) if len(lists) > 1 else lists[0]
        return ranked[:query.limit]

    def execute(self, query: SearchQuery) -> list[SearchHit]:
        hits = []
        for cid in self.ranked_ids(query):
            chunk = self._chunks.get(cid)
            if chunk is not None:
                hits.append(SearchHit(len(hits) + 1, chunk))
        return hits
