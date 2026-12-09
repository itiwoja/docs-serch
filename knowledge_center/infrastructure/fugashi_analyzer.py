"""MorphologicalAnalyzer の実装：fugashi（MeCab）。

tagger = "unidic"  : fugashi.Tagger（unidic / unidic-lite。品詞は pos1）
tagger = "generic" : fugashi.GenericTagger（ipadic など。品詞は素性の 1 番目）
args               : Tagger に渡す引数（辞書の切り替えは "-d /path/to/dic"）
"""
from __future__ import annotations

from ..domain.analysis import Morpheme


class FugashiAnalyzer:
    def __init__(self, tagger: str = "unidic", args: str = ""):
        self._kind, self._args = tagger, args
        self._tagger = None

    def parse(self, text: str) -> list[Morpheme]:
        if self._tagger is None:  # 起動を軽くするため最初に使う時に読み込む
            import fugashi

            cls = fugashi.Tagger if self._kind == "unidic" else fugashi.GenericTagger
            self._tagger = cls(self._args)
        if self._kind == "unidic":
            return [Morpheme(w.surface, w.feature.pos1) for w in self._tagger(text)]
        return [Morpheme(w.surface, w.feature[0] if w.feature else "") for w in self._tagger(text)]
