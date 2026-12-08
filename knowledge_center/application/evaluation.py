"""ユースケース：検索精度の評価（Recall@k と MRR）。

評価セット（jsonl）の 1 行：
 {"id": "q01", "category": "error_code", "question": "開発 LLM が迷ったときの文",
  "llm_queries": ["キーワード 列", ...],
  "gold": [{"path": "corpus/knowledge/x.md", "anchor": "正解チャンクにだけ出る文字列 or null"}]}
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field

from ..domain.model import Chunk, SearchMode, SearchQuery
from ..domain.ports import ChunkRepository
from ..domain.text import normalize
from .search import SearchKnowledge


@dataclass(frozen=True)
class GoldAnswer:
    path: str
    anchor: str | None = None

    def matches(self, chunk: Chunk) -> bool:
        if chunk.path != self.path:
            return False
        return not self.anchor or normalize(self.anchor) in normalize(chunk.heading + "\n" + chunk.body)


@dataclass(frozen=True)
class EvalCase:
    id: str
    question: str
    gold: tuple[GoldAnswer, ...]
    llm_queries: tuple[str, ...] = ()
    category: str = "-"

    @classmethod
    def from_dict(cls, d: dict) -> "EvalCase":
        return cls(d["id"], d["question"],
                   tuple(GoldAnswer(g["path"], g.get("anchor")) for g in d["gold"]),
                   tuple(d.get("llm_queries") or ()), d.get("category", "-"))

    def queries(self, style: str) -> tuple[str, ...]:
        if style == "question":
            return (self.question,)
        return self.llm_queries or (self.question,)


@dataclass
class Score:
    r1: float = 0.0
    r5: float = 0.0
    r10: float = 0.0
    mrr: float = 0.0
    by_category: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    misses: list[str] = field(default_factory=list)


class EvaluateSearch:
    def __init__(self, search: SearchKnowledge, chunks: ChunkRepository, depth: int = 10):
        self._search, self._chunks, self._depth = search, chunks, depth

    def _first_ranks(self, case: EvalCase, ids) -> dict[int, int]:
        found: dict[int, int] = {}
        for rank, cid in enumerate(ids, 1):
            chunk = self._chunks.get(cid)
            for gi, g in enumerate(case.gold):
                if g.matches(chunk):
                    found.setdefault(gi, rank)
                    break
        return found

    def execute(self, cases: list[EvalCase], modes: list[SearchMode],
                styles: list[str]) -> dict[tuple[str, SearchMode], Score]:
        table = {}
        for style in styles:
            for mode in modes:
                s = Score()
                for case in cases:
                    ids = self._search.ranked_ids(SearchQuery(case.queries(style), mode, self._depth))
                    found = self._first_ranks(case, ids)
                    g = len(case.gold)
                    hit = lambda k: sum(1 for r in found.values() if r <= k) / g
                    s.r1 += hit(1); s.r5 += hit(5); s.r10 += hit(10)
                    s.mrr += 1 / min(found.values()) if found else 0
                    s.by_category[case.category].append(hit(5))
                    if hit(5) < 1:
                        s.misses.append(case.id)
                n = len(cases)
                s.r1, s.r5, s.r10, s.mrr = s.r1 / n, s.r5 / n, s.r10 / n, s.mrr / n
                table[(style, mode)] = s
        return table
