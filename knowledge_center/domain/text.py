"""文字列の正規化と、識別子・キーワードの切り方（ドメインの規則）。"""
from __future__ import annotations

import re
import unicodedata

# 識別子：英数字に - _ . : / を含むまとまり（HB-1042, X-Hb-Idempotency-Key, ord_01H.., kura.tx, ukifune:retry）
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-.:/]*[A-Za-z0-9_]|[A-Za-z0-9]")
IDENTIFIER_SEPARATOR = re.compile(r"[\-_.:/]")
KEYWORD_SEPARATOR = re.compile(r"[\s　、。,]+")


def normalize(s: str) -> str:
    """全角・半角と大文字・小文字の揺れを消す。"""
    return unicodedata.normalize("NFKC", s).lower()


def split_keywords(query: str) -> list[str]:
    """空白・句読点で区切ったキーワード（正規化済み）。"""
    return [t for t in KEYWORD_SEPARATOR.split(normalize(query)) if t]


def identifier_parts(ident: str) -> list[str]:
    """x-hb-idempotency-key → [x, hb, idempotency, key]"""
    return [p for p in IDENTIFIER_SEPARATOR.split(ident) if p]


def unique(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))


def estimate_tokens(s: str) -> int:
    """LLM が読むトークン数の目安。ASCII は 4 文字で 1、それ以外（かな・漢字・記号）は 1 文字で 1 と数える。

    実際のトークナイザーとはずれるが、検索方式どうしの比較（相対値）には足りる。
    """
    n_ascii = sum(1 for ch in s if ch < "\x80")
    return -(-n_ascii // 4) + (len(s) - n_ascii)
