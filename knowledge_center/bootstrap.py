"""コンポジションルート：設定（kc.toml）に従ってポートに実装を差し込み、ユースケースを組み立てる。

索引・分かち書き・検索方式の組は、ここではなく設定ファイルに書く（説明は kc.toml）。
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .application.evaluation import EvaluateSearch
from .application.ingest import IngestCorpus
from .application.search import SearchKnowledge, WeightedRetriever
from .config import ROOT, Config, RetrieverSettings, load_config
from .domain.analysis import (JapaneseTokenizer, KeywordTerms, MorphologicalAnalyzer, NormalizingAnalyzer,
                              TokenizingAnalyzer, TokenTerms, TrigramTerms)
from .domain.retrieval import CoordinationRetriever, FullTextRetriever, KeywordScanRetriever
from .infrastructure.fugashi_analyzer import FugashiAnalyzer
from .infrastructure.sqlite_store import Fts5Table, SqliteFullTextIndex, SqliteKnowledgeStore

DEFAULT_DB = ROOT / "kc.db"
DEFAULT_CORPUS = ROOT / "corpus"
FINGERPRINT = "index_fingerprint"


@dataclass
class App:
    config: Config
    ingest: IngestCorpus
    search: SearchKnowledge
    evaluate: EvaluateSearch
    store: SqliteKnowledgeStore

    def ingest_corpus(self, corpus) -> int:
        n = self.ingest.execute(corpus)
        self.store.set_meta(FINGERPRINT, self.config.index_fingerprint())
        self.store.commit()
        return n

    def index_warning(self) -> str | None:
        """DB の索引が今の設定で作ったものでなければ、その旨を返す。"""
        if self.store.count() == 0:
            return "DB が空。先に ingest する。"
        if self.store.get_meta(FINGERPRINT) != self.config.index_fingerprint():
            return "索引の設定（indexes・tokenizers・mecab）が DB を作った時と違う。ingest し直す。"
        return None


def build_app(db: Path | str | None = None, morph: MorphologicalAnalyzer | None = None,
              config: Config | None = None) -> App:
    cfg = config or load_config()
    morph = morph or FugashiAnalyzer(cfg.mecab.tagger, cfg.mecab.args)
    store = SqliteKnowledgeStore(db or cfg.db, {n: Fts5Table(i.tokenize, i.title_weight)
                                                for n, i in cfg.indexes.items()})
    index = SqliteFullTextIndex(store)

    tokenizers = {n: JapaneseTokenizer(morph, guard_identifiers=t.guard_identifiers,
                                       identifier_parts=t.identifier_parts,
                                       drop_function_words=t.drop_function_words, drop_pos=t.drop_pos)
                  for n, t in cfg.tokenizers.items()}

    analyzers = [NormalizingAnalyzer(n) if i.analyzer == "normalize" else TokenizingAnalyzer(n, tokenizers[i.analyzer])
                 for n, i in cfg.indexes.items()]

    def retriever(r: RetrieverSettings):
        if r.kind == "grep":
            return KeywordScanRetriever(store)
        if r.query == "keywords":
            terms = KeywordTerms()
        elif r.query == "trigram":
            terms = TrigramTerms(tokenizers[r.tokenizer], r.min_len)
        else:
            terms = TokenTerms(tokenizers[r.tokenizer])
        ft = FullTextRetriever(index, r.index, terms)
        return CoordinationRetriever(ft) if r.rerank == "coord" else ft

    strategies = {m: [WeightedRetriever(retriever(r), r.weight) for r in rs] for m, rs in cfg.modes.items()}
    s = cfg.search
    search = SearchKnowledge(store, strategies, s.default_mode, s.candidates, s.rrf_k)
    evaluate = EvaluateSearch(search, limit=s.limit, presenter=s.presenter())
    return App(cfg, IngestCorpus(store, store, index, analyzers), search, evaluate, store)
