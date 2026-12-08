"""MorphologicalAnalyzer の実装：fugashi（MeCab + unidic-lite）。"""
from __future__ import annotations

from ..domain.analysis import Morpheme


class FugashiAnalyzer:
    def __init__(self):
        self._tagger = None

    def parse(self, text: str) -> list[Morpheme]:
        if self._tagger is None:  # 起動を軽くするため最初に使う時に読み込む
            import fugashi

            self._tagger = fugashi.Tagger()
        return [Morpheme(w.surface, w.feature.pos1) for w in self._tagger(text)]
