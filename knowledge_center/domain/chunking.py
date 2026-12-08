"""資料をチャンクに切る規則。

- ナレッジ : 1 件まるごと 1 チャンク（症状と解決が分かれると使えない）
- 仕様書   : `## ` の見出しごと
- ログ     : 空行で区切ったブロックごと
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import PurePath

from .model import Chunk, DocumentFormat, SourceDocument

FRONT_MATTER = re.compile(r"^---\n(.*?)\n---\n", re.S)
MIN_PREAMBLE = 80  # 見出しの無い先頭がこれより短ければ（# タイトルだけ）捨てる


def chunk_document(doc: SourceDocument) -> Iterator[Chunk]:
    if doc.format is DocumentFormat.LOG:
        yield from _chunk_log(doc)
    else:
        yield from _chunk_markdown(doc)


def _chunk_markdown(doc: SourceDocument) -> Iterator[Chunk]:
    text, title, meta = doc.text, "", ""
    fm = FRONT_MATTER.match(text)
    if fm:
        meta = fm.group(1)
        t = re.search(r"^title:\s*(.+)$", meta, re.M)
        title = t.group(1).strip() if t else ""
        text = text[fm.end():]
    h1 = re.search(r"^# (.+)$", text, re.M)
    if h1 and not title:
        title = h1.group(1).strip()

    def make(heading: str, body: str) -> Chunk:
        return Chunk(doc.path, doc.type, title, heading, body)

    if doc.type.is_knowledge:
        yield make(title, (meta + "\n" + text).strip())
        return
    for part in re.split(r"^(?=## )", text, flags=re.M):
        part = part.strip()
        if not part:
            continue
        m = re.match(r"## (.+)", part)
        if not m and len(part) < MIN_PREAMBLE:
            continue
        yield make(m.group(1).strip() if m else title, part)


def _chunk_log(doc: SourceDocument) -> Iterator[Chunk]:
    name = PurePath(doc.path).name
    for i, block in enumerate(re.split(r"\n\s*\n", doc.text)):
        block = block.strip()
        if block:
            yield Chunk(doc.path, doc.type, name, f"block{i}", block)
