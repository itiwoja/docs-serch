"""ユースケース：検索の評価。順位の精度（Recall@k と MRR）と、LLM が読む量（トークン）の 2 つを測る。

評価セット（jsonl）の 1 行：
 {"id": "q01", "category": "error_code", "question": "開発 LLM が迷ったときの文",
  "llm_queries": ["キーワード 列", ...],
  "gold": [{"path": "corpus/knowledge/x.md", "anchor": "正解チャンクにだけ出る文字列 or null"}]}

トークンの指標（結果を上から順に読むと仮定し、Presenter.render の形で数える）
  tok@k   : 既定の件数（search.limit）を返したときに読む量の平均
  →gold   : 最初の正解を読み終えるまでの量の平均。depth 件以内に無ければ depth 件分を全部読んだ量で数える
  R@予算  : 上から予算の量まで読んだとき、最初の正解を読み終えている問いの割合
ここでの「正解」は、返す形（並べ替え・切り詰めの後）でも anchor が見えているもの（切れて見えなければ読んでも役に立たない）。
正解が複数ある問いも、どれか 1 つを読めば足りるとみなす。

事実の指標（行に "facts" がある問いだけ。答えて実装するのに欠かせない文字列の一覧）
  "facts": ["HB_API_IDEMPOTENCY_TTL_SEC", ["24 時間", "86400"]]   配列は「どれか 1 つでよい」別案
  判定は NFKC・小文字・空白を除いた文字列の包含。返した文章（render の形）を上から読んだ範囲で数える。
  F@k     : 既定の件数で事実が全部そろう問いの割合
  cov@k   : 既定の件数でそろう事実の割合（問いごとに平均）
  →facts  : 全部そろうまでに読む量の平均。depth 件でそろわなければ depth 件分
  F@予算  : 予算の量まで読んで全部そろう問いの割合
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field

from collections.abc import Callable

from ..domain.model import HIT_SEPARATOR, Chunk, SearchMode, SearchQuery
from ..domain.presentation import Presenter
from ..domain.text import estimate_tokens, normalize
from .search import SearchKnowledge


@dataclass(frozen=True)
class GoldAnswer:
    path: str
    anchor: str | None = None

    def matches(self, chunk: Chunk) -> bool:
        if chunk.path != self.path:
            return False
        return not self.anchor or normalize(self.anchor) in normalize(chunk.heading + "\n" + chunk.body)

    def visible_in(self, chunk: Chunk, rendered: str) -> bool:
        """LLM に返した形（切ったり並べ替えたりしたもの）でも、正解と分かるか。"""
        if chunk.path != self.path:
            return False
        return not self.anchor or normalize(self.anchor) in normalize(rendered)


def squash(s: str) -> str:
    """事実の判定用：正規化して空白を除く。"""
    return re.sub(r"\s+", "", normalize(s))


@dataclass(frozen=True)
class Fact:
    """答えに欠かせない事実 1 つ。alternatives のどれかが返した文章にあればそろったとみなす。"""

    alternatives: tuple[str, ...]

    @classmethod
    def from_json(cls, v) -> "Fact":
        alts = (v,) if isinstance(v, str) else tuple(v)
        if not alts or not all(isinstance(a, str) and a.strip() for a in alts):
            raise ValueError(f"fact が空か文字列でない: {v!r}")
        return cls(alts)

    def found_in(self, squashed_text: str) -> bool:
        return any(squash(a) in squashed_text for a in self.alternatives)

    def __str__(self) -> str:
        return " | ".join(self.alternatives)


@dataclass(frozen=True)
class EvalCase:
    id: str
    question: str
    gold: tuple[GoldAnswer, ...]
    llm_queries: tuple[str, ...] = ()
    category: str = "-"
    facts: tuple[Fact, ...] = ()

    @classmethod
    def from_dict(cls, d: dict) -> "EvalCase":
        return cls(d["id"], d["question"],
                   tuple(GoldAnswer(g["path"], g.get("anchor")) for g in d["gold"]),
                   tuple(d.get("llm_queries") or ()), d.get("category", "-"),
                   tuple(Fact.from_json(f) for f in d.get("facts") or ()))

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
    tok_k: float = 0.0       # 既定の件数を返したときに読む量（平均）
    tok_gold: float = 0.0    # 最初の正解を読み終えるまでの量（平均。届かなければ depth 件分）
    by_budget: dict[int, float] = field(default_factory=dict)  # 予算 → 最初の正解まで読めた割合
    fact_cases: int = 0      # facts のある問いの数（以下の事実の指標はこの問いだけで平均）
    f_k: float = 0.0         # 既定の件数で事実が全部そろう割合
    cov_k: float = 0.0       # 既定の件数でそろう事実の割合
    tok_facts: float = 0.0   # 全部そろうまでの量（そろわなければ depth 件分）
    facts_by_budget: dict[int, float] = field(default_factory=dict)
    fact_misses: list[str] = field(default_factory=list)  # 既定の件数でそろわなかった問い
    by_category: dict[str, list[float]] = field(default_factory=lambda: defaultdict(list))
    misses: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class CaseResult:
    """1 つの問いの結果。"""

    gold_ranks: dict[int, int]   # 正解の番号 → 最初に出た順位
    hit_tokens: tuple[int, ...]  # 各順位の 1 件を読む量（区切りも含む）
    first_visible: int | None    # anchor が見える最初の正解の順位
    facts_seen: tuple[int, ...] = ()  # 各事実が初めて出た順位（0 は depth 件で出なかった）

    def tokens_to_gold(self) -> int:
        n = self.first_visible or len(self.hit_tokens)
        return sum(self.hit_tokens[:n])

    @property
    def facts_complete(self) -> int | None:
        """事実が全部そろう順位（そろわなければ None）。"""
        if not self.facts_seen or 0 in self.facts_seen:
            return None
        return max(self.facts_seen)

    def facts_within(self, k: int) -> float:
        return sum(1 for r in self.facts_seen if 0 < r <= k) / len(self.facts_seen)

    def tokens_to_facts(self) -> int:
        n = self.facts_complete or len(self.hit_tokens)
        return sum(self.hit_tokens[:n])


class EvaluateSearch:
    def __init__(self, search: SearchKnowledge, depth: int = 10, limit: int = 5,
                 presenter: Presenter = Presenter(),
                 budgets: tuple[int, ...] = (500, 1000, 2000),
                 count_tokens: Callable[[str], int] = estimate_tokens):
        self._search, self._depth, self._limit, self.presenter = search, depth, limit, presenter
        self.budgets, self._count = budgets, count_tokens

    def run_case(self, case: EvalCase, style: str, mode: SearchMode) -> CaseResult:
        hits = self._search.execute(SearchQuery(case.queries(style), mode, self._depth))
        ranks: dict[int, int] = {}
        first_visible = None
        tokens = []
        seen = [0] * len(case.facts)
        for h in hits:
            text = self.presenter.render(h)
            tokens.append(self._count(text + HIT_SEPARATOR))
            flat = squash(text)
            for fi, f in enumerate(case.facts):
                if not seen[fi] and f.found_in(flat):
                    seen[fi] = h.rank
            for gi, g in enumerate(case.gold):
                if g.matches(h.chunk):
                    ranks.setdefault(gi, h.rank)
                    if first_visible is None and g.visible_in(h.chunk, text):
                        first_visible = h.rank
                    break
        return CaseResult(ranks, tuple(tokens), first_visible, tuple(seen))

    def execute(self, cases: list[EvalCase], modes: list[SearchMode],
                styles: list[str]) -> dict[tuple[str, SearchMode], Score]:
        table = {}
        for style in styles:
            for mode in modes:
                s = Score()
                within = {b: 0 for b in self.budgets}
                f_within = {b: 0 for b in self.budgets}
                for case in cases:
                    res = self.run_case(case, style, mode)
                    found, g = res.gold_ranks, len(case.gold)
                    hit = lambda k: sum(1 for r in found.values() if r <= k) / g
                    s.r1 += hit(1); s.r5 += hit(5); s.r10 += hit(10)
                    s.mrr += 1 / min(found.values()) if found else 0
                    s.by_category[case.category].append(hit(5))
                    if hit(5) < 1:
                        s.misses.append(case.id)
                    s.tok_k += sum(res.hit_tokens[:self._limit])
                    s.tok_gold += res.tokens_to_gold()
                    for b in self.budgets:
                        within[b] += res.first_visible is not None and res.tokens_to_gold() <= b
                    if case.facts:
                        s.fact_cases += 1
                        cov = res.facts_within(self._limit)
                        s.cov_k += cov
                        s.f_k += cov == 1
                        if cov < 1:
                            s.fact_misses.append(case.id)
                        s.tok_facts += res.tokens_to_facts()
                        for b in self.budgets:
                            f_within[b] += res.facts_complete is not None and res.tokens_to_facts() <= b
                if s.fact_cases:
                    m = s.fact_cases
                    s.f_k, s.cov_k, s.tok_facts = s.f_k / m, s.cov_k / m, s.tok_facts / m
                    s.facts_by_budget = {b: f_within[b] / m for b in self.budgets}
                n = len(cases)
                s.r1, s.r5, s.r10, s.mrr = s.r1 / n, s.r5 / n, s.r10 / n, s.mrr / n
                s.tok_k, s.tok_gold = s.tok_k / n, s.tok_gold / n
                s.by_budget = {b: within[b] / n for b in self.budgets}
                table[(style, mode)] = s
        return table
