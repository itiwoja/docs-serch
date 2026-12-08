"""ユースケース：コーパスを取り込んで索引を作り直す。"""
from __future__ import annotations

from collections.abc import Sequence

from ..domain.analysis import DocumentAnalyzer
from ..domain.chunking import chunk_document
from ..domain.ports import ChunkRepository, Corpus, FullTextIndex, KnowledgeStore


class IngestCorpus:
    def __init__(self, store: KnowledgeStore, chunks: ChunkRepository, index: FullTextIndex,
                 analyzers: Sequence[DocumentAnalyzer]):
        self._store, self._chunks, self._index, self._analyzers = store, chunks, index, analyzers

    def execute(self, corpus: Corpus) -> int:
        self._store.reset()
        n = 0
        for doc in corpus.documents():
            for chunk in chunk_document(doc):
                saved = self._chunks.add(chunk)
                for a in self._analyzers:
                    self._index.add(a.index, saved.id, a.analyze(saved.headline), a.analyze(saved.body))
                n += 1
        self._store.commit()
        return n
