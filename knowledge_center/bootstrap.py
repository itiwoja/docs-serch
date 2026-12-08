"""コンポジションルート：ポートに実装を差し込み、ユースケースを組み立てる。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .application.evaluation import EvaluateSearch
from .application.ingest import IngestCorpus
from .application.search import SearchKnowledge
from .domain.analysis import (IndexName, JapaneseTokenizer, KeywordTerms, MorphologicalAnalyzer,
                              NormalizingAnalyzer, TokenizingAnalyzer, TokenTerms, TrigramTerms)
from .domain.model import SearchMode
from .domain.retrieval import CoordinationRetriever, FullTextRetriever, KeywordScanRetriever
from .infrastructure.fugashi_analyzer import FugashiAnalyzer
from .infrastructure.sqlite_store import SqliteFullTextIndex, SqliteKnowledgeStore

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB = ROOT / "kc.db"
DEFAULT_CORPUS = ROOT / "corpus"


@dataclass
class App:
    ingest: IngestCorpus
    search: SearchKnowledge
    evaluate: EvaluateSearch
    store: SqliteKnowledgeStore


def build_app(db: Path | str = DEFAULT_DB, morph: MorphologicalAnalyzer | None = None) -> App:
    morph = morph or FugashiAnalyzer()
    store = SqliteKnowledgeStore(db)
    index = SqliteFullTextIndex(store)

    plain = JapaneseTokenizer(morph, guard_identifiers=False)
    guard = JapaneseTokenizer(morph, guard_identifiers=True)
    guard_whole = JapaneseTokenizer(morph, guard_identifiers=True, identifier_parts=False)

    analyzers = [
        NormalizingAnalyzer(IndexName.UNICODE61),
        NormalizingAnalyzer(IndexName.TRIGRAM),
        TokenizingAnalyzer(IndexName.MECAB, plain),
        TokenizingAnalyzer(IndexName.MECAB_GUARD, guard),
    ]

    unicode61 = FullTextRetriever(index, IndexName.UNICODE61, KeywordTerms())
    trigram = FullTextRetriever(index, IndexName.TRIGRAM, TrigramTerms(guard))
    mecab = FullTextRetriever(index, IndexName.MECAB, TokenTerms(plain))
    mecab_guard = FullTextRetriever(index, IndexName.MECAB_GUARD, TokenTerms(guard))
    mg_coord = CoordinationRetriever(FullTextRetriever(index, IndexName.MECAB_GUARD, TokenTerms(guard_whole)))

    strategies = {
        SearchMode.UNICODE61: [unicode61],
        SearchMode.TRIGRAM: [trigram],
        SearchMode.MECAB: [mecab],
        SearchMode.MECAB_GUARD: [mecab_guard],
        SearchMode.HYBRID: [mecab_guard, trigram],
        SearchMode.GREP: [KeywordScanRetriever(store)],
        SearchMode.MG_COORD: [mg_coord],
        SearchMode.HYBRID_COORD: [mg_coord, trigram],
    }
    search = SearchKnowledge(store, strategies)
    return App(IngestCorpus(store, store, index, analyzers), search, EvaluateSearch(search, store), store)
