"""Corpus の実装：フォルダの下の .md と .log を読む。直下のフォルダ名が資料の種類。"""
from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

from ..domain.model import DocumentFormat, DocumentType, SourceDocument

FORMATS = {".md": DocumentFormat.MARKDOWN, ".log": DocumentFormat.LOG}


class FileSystemCorpus:
    def __init__(self, directory: Path, root: Path):
        """directory: コーパスのフォルダ。root: 資料のパスをこのフォルダからの相対で記録する。"""
        self._dir, self._root = directory.resolve(), root.resolve()

    def documents(self) -> Iterator[SourceDocument]:
        for f in sorted(self._dir.rglob("*")):
            fmt = FORMATS.get(f.suffix)
            if fmt is None or not f.is_file():
                continue
            rel = f.relative_to(self._dir)
            if len(rel.parts) < 2:
                continue  # 種類のフォルダに入っていない資料は扱わない
            path = str(f.relative_to(self._root)) if f.is_relative_to(self._root) else str(f)
            yield SourceDocument(path, DocumentType(rel.parts[0]), fmt, f.read_text(encoding="utf-8"))
