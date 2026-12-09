"""ドメインとユースケースの単体テスト（MeCab・ファイルを使わず、偽の解析器と SQLite のメモリ DB で回す）。

  .venv/bin/python -m unittest discover -s tests
"""
from __future__ import annotations

import ast
import tempfile
import unittest
from pathlib import Path

from knowledge_center.bootstrap import build_app
from knowledge_center.config import ConfigError, load_config
from knowledge_center.domain.analysis import JapaneseTokenizer, Morpheme, TrigramTerms
from knowledge_center.domain.chunking import chunk_document
from knowledge_center.domain.model import DocumentFormat, DocumentType, SearchQuery, SourceDocument
from knowledge_center.domain.retrieval import reciprocal_rank_fusion

PKG = Path(__file__).resolve().parent.parent / "knowledge_center"


class FakeMorph:
    """空白で区切り、「が」「を」「は」だけを助詞にする。"""

    def parse(self, text):
        return [Morpheme(w, "助詞" if w in {"が", "を", "は"} else "名詞") for w in text.split()]


def doc(path, typ, text, fmt=DocumentFormat.MARKDOWN):
    return SourceDocument(path, DocumentType(typ), fmt, text)


class FakeCorpus:
    def __init__(self, docs):
        self._docs = docs

    def documents(self):
        return self._docs


class TokenizerTest(unittest.TestCase):
    def test_guard_keeps_identifier_and_parts(self):
        t = JapaneseTokenizer(FakeMorph(), guard_identifiers=True)
        self.assertEqual(t.tokenize("X-Hb-Key が 不一致"), ["x-hb-key", "x", "hb", "key", "不一致"])

    def test_guard_without_parts(self):
        t = JapaneseTokenizer(FakeMorph(), guard_identifiers=True, identifier_parts=False)
        self.assertEqual(t.tokenize("HB-1024 を 再送"), ["hb-1024", "再送"])

    def test_trigram_terms_drop_short(self):
        terms = TrigramTerms(JapaneseTokenizer(FakeMorph(), guard_identifiers=True)).terms("HB-1 冪等 キー")
        self.assertEqual(terms, ["hb-1"])


class ChunkingTest(unittest.TestCase):
    def test_knowledge_is_one_chunk(self):
        cs = list(chunk_document(doc("k.md", "knowledge", "---\ntitle: T\n---\n## 症状\na\n## 解決\nb")))
        self.assertEqual(len(cs), 1)
        self.assertEqual(cs[0].title, "T")

    def test_spec_split_by_heading_and_drop_short_preamble(self):
        cs = list(chunk_document(doc("s.md", "specs", "# 仕様\n## A\nx\n## B\ny")))
        self.assertEqual([c.heading for c in cs], ["A", "B"])

    def test_log_split_by_blank_line(self):
        cs = list(chunk_document(doc("l/a.log", "logs", "e1\n\ne2\n", DocumentFormat.LOG)))
        self.assertEqual([(c.title, c.heading) for c in cs], [("a.log", "block0"), ("a.log", "block1")])


class ModelTest(unittest.TestCase):
    def test_empty_query_rejected(self):
        with self.assertRaises(ValueError):
            SearchQuery(("", "  "))

    def test_rrf_prefers_items_in_both_lists(self):
        self.assertEqual(reciprocal_rank_fusion([[1, 2], [3, 2]])[0], 2)


CORPUS = [
    doc("k/a.md", "knowledge", "# 冪等キー\nHB-1024 は 本文 が 違う 再送"),
    doc("k/b.md", "knowledge", "# 接続\nECONNRESET は keepalive を 見直す"),
]


def memory_app(*overrides):
    app = build_app(morph=FakeMorph(), config=load_config(None, ["db=':memory:'", *overrides]))
    app.ingest_corpus(FakeCorpus(CORPUS))
    return app


class SearchUseCaseTest(unittest.TestCase):
    def setUp(self):
        self.app = memory_app()

    def test_every_mode_finds_identifier(self):
        self.assertIn("hybrid", self.app.search.modes)
        for mode in self.app.search.modes:
            with self.subTest(mode=mode):
                hits = self.app.search.execute(SearchQuery(("HB-1024 再送",), mode, 1))
                self.assertEqual(hits[0].chunk.path, "k/a.md")

    def test_multiple_queries_are_fused(self):
        hits = self.app.search.execute(SearchQuery(("ECONNRESET", "keepalive"), "hybrid", 5))
        self.assertEqual(hits[0].chunk.path, "k/b.md")

    def test_default_mode_and_unknown_mode(self):
        self.assertEqual(self.app.search.default_mode, "hybrid")
        self.assertEqual(self.app.search.execute(SearchQuery(("keepalive",)))[0].chunk.path, "k/b.md")
        with self.assertRaises(ValueError):
            self.app.search.execute(SearchQuery(("keepalive",), "nope"))

    def test_index_is_fresh_after_ingest(self):
        self.assertIsNone(self.app.index_warning())


class ConfigTest(unittest.TestCase):
    def test_set_overrides_value(self):
        cfg = load_config(None, ["search.rrf_k=30", "indexes.trigram.tokenize=trigram case_sensitive 1"])
        self.assertEqual(cfg.search.rrf_k, 30)
        self.assertEqual(cfg.indexes["trigram"].tokenize, "trigram case_sensitive 1")

    def test_new_mode_and_index_from_set(self):
        app = memory_app("indexes.porter={tokenize='porter unicode61', analyzer='normalize'}",
                         "modes.porter_tri={retrievers=[{index='porter'},{index='trigram',query='trigram',tokenizer='guard',weight=0.5}]}")
        hits = app.search.execute(SearchQuery(("keepalive",), "porter_tri", 1))
        self.assertEqual(hits[0].chunk.path, "k/b.md")

    def test_unknown_key_is_rejected(self):
        with self.assertRaises(ConfigError):
            load_config(None, ["search.rrfk=30"])
        with self.assertRaises(ConfigError):
            load_config(None, ["modes.x={retrievers=[{index='missing'}]}"])

    def test_extends_merges(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "exp.toml"
            root = Path(__file__).resolve().parent.parent / "kc.toml"
            p.write_text(f'extends = "{root}"\n[search]\ndefault_mode = "trigram"\n', encoding="utf-8")
            cfg = load_config(p)
        self.assertEqual(cfg.search.default_mode, "trigram")
        self.assertIn("hybrid", cfg.modes)
        self.assertEqual(cfg.search.candidates, 50)

    def test_index_settings_change_is_detected(self):
        with tempfile.TemporaryDirectory() as d:
            db = str(Path(d) / "t.db")
            app = build_app(morph=FakeMorph(), config=load_config(None, [f"db='{db}'"]))
            app.ingest_corpus(FakeCorpus(CORPUS))
            app.store.close()
            same = build_app(morph=FakeMorph(), config=load_config(None, [f"db='{db}'", "search.rrf_k=10"]))
            self.assertIsNone(same.index_warning())
            same.store.close()
            changed = build_app(morph=FakeMorph(), config=load_config(
                None, [f"db='{db}'", "tokenizers.guard.identifier_parts=false"]))
            self.assertIsNotNone(changed.index_warning())
            changed.store.close()


class LayerTest(unittest.TestCase):
    """domain は他の層と外部ライブラリを import しない。application は infrastructure を import しない。"""

    def imports(self, layer):
        for f in (PKG / layer).rglob("*.py"):
            for node in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
                if isinstance(node, ast.ImportFrom):
                    yield f.name, ("." * node.level) + (node.module or "")
                elif isinstance(node, ast.Import):
                    yield from ((f.name, a.name) for a in node.names)

    def test_domain_is_pure(self):
        allowed = {"__future__", "re", "unicodedata", "dataclasses", "enum", "typing", "collections.abc", "pathlib"}
        for name, mod in self.imports("domain"):
            ok = mod in allowed or (mod.startswith(".") and not mod.startswith(".."))
            self.assertTrue(ok, f"{name}: {mod}")

    def test_application_does_not_depend_on_infrastructure(self):
        for name, mod in self.imports("application"):
            self.assertNotIn("infrastructure", mod, name)
            self.assertNotIn("interfaces", mod, name)


if __name__ == "__main__":
    unittest.main()
