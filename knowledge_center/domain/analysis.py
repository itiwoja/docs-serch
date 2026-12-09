"""文章を索引語に分ける規則（分かち書き・識別子の保護・クエリ語の取り出し）。

形態素解析そのものは MorphologicalAnalyzer（ポート）に任せ、
「どの品詞を捨てるか」「識別子をどう守るか」はここで決める。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

from .text import IDENTIFIER, identifier_parts, normalize, split_keywords, unique

DROP_POS = frozenset({"助詞", "助動詞", "補助記号", "記号", "空白"})
SINGLE_HIRAGANA = re.compile(r"[ぁ-ん]")


@dataclass(frozen=True)
class Morpheme:
    surface: str
    pos: str  # 品詞の大分類（pos1）


class MorphologicalAnalyzer(Protocol):
    def parse(self, text: str) -> list[Morpheme]: ...


class JapaneseTokenizer:
    """日本語の文章を索引語の列にする。

    guard_identifiers : 識別子（HB-1042 など）を形態素解析に通さず 1 語のまま残す
    identifier_parts  : 守った識別子の部品（x-hb-idempotency-key → idempotency）も足す
    drop_function_words : drop_pos の品詞と、ひらがな 1 文字の語を捨てる
    """

    def __init__(self, morph: MorphologicalAnalyzer, *, guard_identifiers: bool,
                 identifier_parts: bool = True, drop_function_words: bool = True,
                 drop_pos: frozenset[str] | set[str] | tuple[str, ...] = DROP_POS):
        self._morph = morph
        self.guard_identifiers = guard_identifiers
        self.identifier_parts = identifier_parts
        self.drop_function_words = drop_function_words
        self.drop_pos = frozenset(drop_pos)

    def _segments(self, text: str) -> list[tuple[str, bool]]:
        if not self.guard_identifiers:
            return [(text, False)]
        out, pos = [], 0
        for m in IDENTIFIER.finditer(text):
            out.append((text[pos:m.start()], False))
            out.append((m.group(0), True))
            pos = m.end()
        out.append((text[pos:], False))
        return out

    def tokenize(self, text: str) -> list[str]:
        out: list[str] = []
        for chunk, is_ident in self._segments(normalize(text)):
            if not chunk.strip():
                continue
            if is_ident:
                out.append(chunk)
                parts = identifier_parts(chunk)
                if len(parts) > 1 and self.identifier_parts:
                    out.extend(parts)
                continue
            for w in self._morph.parse(chunk):
                if self.drop_function_words and w.pos in self.drop_pos:
                    continue
                s = w.surface.strip()
                if self.drop_function_words and len(s) == 1 and SINGLE_HIRAGANA.match(s):
                    continue
                if s:
                    out.append(s)
        return out


# ---------------------------------------------------------------- 索引側

IndexName = str  # 索引の名前（設定の indexes のキー。例：unicode61・trigram・mecab_guard）


class DocumentAnalyzer(Protocol):
    """チャンクの文章を、ある索引に入れる形に変える。"""

    index: IndexName

    def analyze(self, text: str) -> str: ...


@dataclass(frozen=True)
class NormalizingAnalyzer:
    index: IndexName

    def analyze(self, text: str) -> str:
        return normalize(text)


@dataclass(frozen=True)
class TokenizingAnalyzer:
    index: IndexName
    tokenizer: JapaneseTokenizer

    def analyze(self, text: str) -> str:
        return " ".join(self.tokenizer.tokenize(text))


# ---------------------------------------------------------------- クエリ側

class QueryTermExtractor(Protocol):
    def terms(self, query: str) -> list[str]: ...


class KeywordTerms:
    """空白区切りのキーワードをそのまま使う。"""

    def terms(self, query: str) -> list[str]:
        return unique(split_keywords(query))


class TrigramTerms:
    """trigram は 3 文字未満の語では引けないので、短い語を捨てる。"""

    def __init__(self, tokenizer: JapaneseTokenizer, min_len: int = 3):
        self._tokenizer, self._min_len = tokenizer, min_len

    def terms(self, query: str) -> list[str]:
        ws = split_keywords(query) + self._tokenizer.tokenize(query)
        return unique([t for t in ws if len(t) >= self._min_len])


class TokenTerms:
    def __init__(self, tokenizer: JapaneseTokenizer):
        self._tokenizer = tokenizer

    def terms(self, query: str) -> list[str]:
        return unique(self._tokenizer.tokenize(query))
