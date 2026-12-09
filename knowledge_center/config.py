"""設定ファイル（TOML）の読み込みと検証。中身の説明は kc.toml にある。

読む順（後ろが勝つ）
  1. --config のファイル（無ければ環境変数 KC_CONFIG、それも無ければ ROOT/kc.toml）
     extends = "元.toml" があれば、元のファイルを先に読んでその上に重ねる（表は再帰的に重ね、配列は丸ごと置き換え）
  2. --set キー=値（ドット区切りのキー。値は TOML の値として読み、読めなければ文字列）
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG = ROOT / "kc.toml"
NAME = re.compile(r"^[a-z0-9_]+$")  # 索引の名前は SQLite のテーブル名になる


class ConfigError(ValueError):
    pass


@dataclass(frozen=True)
class SearchSettings:
    default_mode: str = "hybrid"
    limit: int = 5
    candidates: int = 50
    rrf_k: int = 60
    max_chars: int = 1500
    layout: str = "raw"       # 返す文章の形（domain/presentation.py の LAYOUTS）
    symptom_chars: int = 120  # layout=symptom_brief で症状を縮める長さ

    def presenter(self):
        from .domain.presentation import Presenter
        return Presenter(self.max_chars, self.layout, self.symptom_chars)


@dataclass(frozen=True)
class MecabSettings:
    tagger: str = "unidic"
    args: str = ""


@dataclass(frozen=True)
class TokenizerSettings:
    guard_identifiers: bool = True
    identifier_parts: bool = True
    drop_function_words: bool = True
    drop_pos: tuple[str, ...] = ("助詞", "助動詞", "補助記号", "記号", "空白")


@dataclass(frozen=True)
class IndexSettings:
    tokenize: str
    analyzer: str = "normalize"
    title_weight: float = 3.0


@dataclass(frozen=True)
class RetrieverSettings:
    kind: str = "fts"
    index: str = ""
    query: str = "keywords"
    tokenizer: str = ""
    min_len: int = 3
    rerank: str = ""
    weight: float = 1.0


@dataclass(frozen=True)
class Config:
    db: str
    corpus: str
    search: SearchSettings
    mecab: MecabSettings
    tokenizers: dict[str, TokenizerSettings]
    indexes: dict[str, IndexSettings]
    modes: dict[str, tuple[RetrieverSettings, ...]]
    source: str = ""  # 読んだファイル（表示用）
    raw: dict = field(default_factory=dict, repr=False, compare=False)

    def index_fingerprint(self) -> str:
        """索引の中身を決める設定のハッシュ。変われば ingest し直す必要がある。"""
        used = {a for i in self.indexes.values() for a in [i.analyzer] if a != "normalize"}
        key = {"indexes": {n: asdict(i) for n, i in sorted(self.indexes.items())},
               "tokenizers": {n: asdict(t) for n, t in sorted(self.tokenizers.items()) if n in used},
               "mecab": asdict(self.mecab) if used else None}
        return hashlib.sha256(json.dumps(key, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:16]

    def to_json(self) -> str:
        d = {"source": self.source, "db": self.db, "corpus": self.corpus, "search": asdict(self.search),
             "mecab": asdict(self.mecab), "tokenizers": {n: asdict(t) for n, t in self.tokenizers.items()},
             "indexes": {n: asdict(i) for n, i in self.indexes.items()},
             "modes": {n: [asdict(r) for r in rs] for n, rs in self.modes.items()},
             "index_fingerprint": self.index_fingerprint()}
        return json.dumps(d, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- 読み込み

def _merge(base: dict, over: dict) -> dict:
    out = dict(base)
    for k, v in over.items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def _read(path: Path, seen: tuple[Path, ...] = ()) -> dict:
    path = path.resolve()
    if path in seen:
        raise ConfigError(f"extends が循環している: {path}")
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"設定ファイルが無い: {path}") from None
    except tomllib.TOMLDecodeError as e:
        raise ConfigError(f"{path}: {e}") from None
    # 相対パスは、それを書いたファイルの場所から解く
    for k in ("db", "corpus"):
        if isinstance(data.get(k), str) and data[k] != ":memory:":
            data[k] = str((path.parent / data[k]).resolve())
    parent = data.pop("extends", None)
    if parent:
        data = _merge(_read(path.parent / parent, seen + (path,)), data)
    return data


def _parse_value(text: str):
    try:
        return tomllib.loads(f"v = {text}")["v"]
    except tomllib.TOMLDecodeError:
        return text


def apply_overrides(data: dict, overrides: list[str]) -> dict:
    for item in overrides:
        key, sep, value = item.partition("=")
        if not sep or not key.strip():
            raise ConfigError(f"--set は キー=値 の形で書く: {item}")
        parts = key.strip().split(".")
        node = data = _merge(data, {})
        for p in parts[:-1]:
            nxt = node.get(p)
            nxt = dict(nxt) if isinstance(nxt, dict) else {}
            node[p] = nxt
            node = nxt
        v = _parse_value(value.strip())
        if parts[-1] in ("db", "corpus") and len(parts) == 1 and v != ":memory:":
            v = str(Path(v).resolve())
        node[parts[-1]] = v
    return data


def load_config(path: Path | str | None = None, overrides: list[str] | None = None) -> Config:
    path = Path(path or os.environ.get("KC_CONFIG") or DEFAULT_CONFIG)
    data = apply_overrides(_read(path), overrides or [])
    return parse_config(data, source=str(path))


# ---------------------------------------------------------------- 検証

def _build(cls, data, where: str, **extra):
    if not isinstance(data, dict):
        raise ConfigError(f"{where} は表で書く")
    known = set(cls.__dataclass_fields__)
    unknown = set(data) - known
    if unknown:
        raise ConfigError(f"{where} に知らないキー: {', '.join(sorted(unknown))}（使えるもの: {', '.join(sorted(known))}）")
    kw = {**extra, **data}
    for k, f in cls.__dataclass_fields__.items():
        if k in kw and isinstance(kw[k], list):
            kw[k] = tuple(kw[k])
    try:
        return cls(**kw)
    except TypeError as e:
        raise ConfigError(f"{where}: {e}") from None


def parse_config(data: dict, source: str = "") -> Config:
    top = {"db", "corpus", "search", "mecab", "tokenizer_defaults", "tokenizers", "indexes", "modes"}
    unknown = set(data) - top
    if unknown:
        raise ConfigError(f"知らないキー: {', '.join(sorted(unknown))}")
    defaults = data.get("tokenizer_defaults", {})
    _build(TokenizerSettings, defaults, "tokenizer_defaults")
    tokenizers = {n: _build(TokenizerSettings, _merge(defaults, t), f"tokenizers.{n}")
                  for n, t in data.get("tokenizers", {}).items()}
    indexes = {n: _build(IndexSettings, i, f"indexes.{n}") for n, i in data.get("indexes", {}).items()}
    modes = {}
    for n, m in data.get("modes", {}).items():
        if not isinstance(m, dict) or set(m) != {"retrievers"} or not isinstance(m["retrievers"], list):
            raise ConfigError(f"modes.{n} は retrievers = [...] だけを書く")
        modes[n] = tuple(_build(RetrieverSettings, r, f"modes.{n}.retrievers[{i}]")
                         for i, r in enumerate(m["retrievers"]))
    cfg = Config(db=str(data.get("db", ROOT / "kc.db")), corpus=str(data.get("corpus", ROOT / "corpus")),
                 search=_build(SearchSettings, data.get("search", {}), "search"),
                 mecab=_build(MecabSettings, data.get("mecab", {}), "mecab"),
                 tokenizers=tokenizers, indexes=indexes, modes=modes, source=source, raw=data)
    _check(cfg)
    return cfg


def _check(cfg: Config) -> None:
    errors = []
    if cfg.mecab.tagger not in ("unidic", "generic"):
        errors.append(f"mecab.tagger は unidic か generic: {cfg.mecab.tagger}")
    for n, i in cfg.indexes.items():
        if not NAME.match(n):
            errors.append(f"索引の名前は英小文字・数字・_ だけ: {n}")
        if i.analyzer != "normalize" and i.analyzer not in cfg.tokenizers:
            errors.append(f"indexes.{n}.analyzer が normalize でも tokenizers の名前でもない: {i.analyzer}")
    if not cfg.modes:
        errors.append("modes が 1 つも無い")
    for n, rs in cfg.modes.items():
        if not rs:
            errors.append(f"modes.{n}.retrievers が空")
        for k, r in enumerate(rs):
            where = f"modes.{n}.retrievers[{k}]"
            if r.kind == "grep":
                continue
            if r.kind != "fts":
                errors.append(f"{where}.kind は fts か grep: {r.kind}")
                continue
            if r.index not in cfg.indexes:
                errors.append(f"{where}.index が indexes に無い: {r.index!r}")
            if r.query not in ("keywords", "tokens", "trigram"):
                errors.append(f"{where}.query は keywords / tokens / trigram: {r.query}")
            elif r.query != "keywords" and r.tokenizer not in cfg.tokenizers:
                errors.append(f"{where}.tokenizer が tokenizers に無い: {r.tokenizer!r}")
            if r.rerank not in ("", "coord"):
                errors.append(f"{where}.rerank は coord か空: {r.rerank}")
    s = cfg.search
    if s.default_mode not in cfg.modes:
        errors.append(f"search.default_mode が modes に無い: {s.default_mode}")
    if min(s.limit, s.candidates, s.rrf_k, s.max_chars, s.symptom_chars) < 1:
        errors.append("search の数値は 1 以上")
    from .domain.presentation import LAYOUTS
    if s.layout not in LAYOUTS:
        errors.append(f"search.layout は {' / '.join(LAYOUTS)}: {s.layout}")
    if errors:
        raise ConfigError("設定の誤り:\n  " + "\n  ".join(errors))
