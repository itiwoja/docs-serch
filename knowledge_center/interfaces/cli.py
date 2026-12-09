"""コマンドライン：ingest / search / eval / config。

  python -m knowledge_center [--config kc.toml] [--set キー=値 ...] <コマンド>
  python -m knowledge_center ingest [corpus_dir]
  python -m knowledge_center search "キーワード1 キーワード2" [--q "言い換え"] [--mode hybrid] [-k 5] [--json]
  python -m knowledge_center eval [--file eval/queries.jsonl] [--modes hybrid,grep] [--styles question,llm] [--misses] [--ingest]
  python -m knowledge_center config      # 最終的な設定（ファイル + --set）を JSON で出す
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..application.evaluation import EvalCase
from ..bootstrap import build_app
from ..config import ROOT, ConfigError, load_config
from ..domain.model import SearchQuery
from ..infrastructure.filesystem_corpus import FileSystemCorpus


def warn_if_stale(app):
    msg = app.index_warning()
    if msg:
        print(f"警告: {msg}（db: {app.config.db}）", file=sys.stderr)


def cmd_ingest(app, args):
    corpus = args.corpus or app.config.corpus
    n = app.ingest_corpus(FileSystemCorpus(Path(corpus), ROOT))
    print(f"ingested {n} chunks -> {app.config.db}")


def cmd_search(app, args):
    warn_if_stale(app)
    keywords = ([args.query] if args.query else []) + args.q
    max_chars = app.config.search.max_chars
    try:
        hits = app.search.execute(SearchQuery(tuple(keywords), args.mode, args.k or app.config.search.limit))
    except ValueError as e:
        sys.exit(str(e))
    if args.json:
        print(json.dumps([{"id": h.chunk.id, "type": str(h.chunk.type), "path": h.chunk.path,
                           "title": h.chunk.title, "heading": h.chunk.heading,
                           "body": h.excerpt(max_chars)} for h in hits], ensure_ascii=False, indent=1))
        return
    for h in hits:
        print(f"=== [{h.rank}] {h.chunk.path} :: {h.chunk.heading}\n{h.excerpt(max_chars)}\n")


def cmd_eval(app, args):
    if args.ingest:
        n = app.ingest_corpus(FileSystemCorpus(Path(app.config.corpus), ROOT))
        print(f"ingested {n} chunks -> {app.config.db}", file=sys.stderr)
    warn_if_stale(app)
    cases = [EvalCase.from_dict(json.loads(l)) for l in open(args.file, encoding="utf-8") if l.strip()]
    modes = args.modes.split(",") if args.modes else app.search.modes
    unknown = [m for m in modes if m not in app.search.modes]
    if unknown:
        sys.exit(f"検索方式が無い: {', '.join(unknown)}（あるもの: {', '.join(app.search.modes)}）")
    table = app.evaluate.execute(cases, modes, args.styles.split(","))
    w = max(12, *(len(m) for m in modes))
    print(f"{len(cases)} questions  (config: {app.config.source})\n")
    print(f"{'style':9} {'mode':{w}} {'R@1':>6} {'R@5':>6} {'R@10':>6} {'MRR':>6}")
    for (style, mode), s in table.items():
        print(f"{style:9} {mode:{w}} {s.r1:6.3f} {s.r5:6.3f} {s.r10:6.3f} {s.mrr:6.3f}")
    cats = sorted({c for s in table.values() for c in s.by_category})
    print("\nR@5 by category")
    print(f"{'style':9} {'mode':{w}} " + " ".join(f"{c[:12]:>12}" for c in cats))
    for (style, mode), s in table.items():
        v = s.by_category
        print(f"{style:9} {mode:{w}} " + " ".join(
            f"{(sum(v[c]) / len(v[c]) if v[c] else float('nan')):12.2f}" for c in cats))
    if args.misses:
        print()
        for (style, mode), s in table.items():
            print((style, mode), " ".join(s.misses))


def cmd_config(app, args):
    print(app.config.to_json())


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="knowledge_center")
    ap.add_argument("--config", help="設定ファイル（既定: 環境変数 KC_CONFIG か kc.toml）")
    ap.add_argument("--set", action="append", default=[], metavar="KEY=VALUE",
                    help="設定を 1 か所上書きする（例: --set search.rrf_k=30）。何度でも")
    ap.add_argument("--db", help="DB のパス（--set db=... と同じ）")
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ingest")
    a.add_argument("corpus", nargs="?")
    s = sub.add_parser("search")
    s.add_argument("query", nargs="?")
    s.add_argument("--q", action="append", default=[], help="追加のクエリ（RRF で合算）")
    s.add_argument("--mode", help="検索方式（既定: search.default_mode）")
    s.add_argument("-k", type=int)
    s.add_argument("--json", action="store_true")
    e = sub.add_parser("eval")
    e.add_argument("--file", default=str(ROOT / "eval" / "queries.jsonl"))
    e.add_argument("--modes", help="カンマ区切り（既定: 設定の modes 全部）")
    e.add_argument("--styles", default="question,llm")
    e.add_argument("--misses", action="store_true")
    e.add_argument("--ingest", action="store_true", help="評価の前に取り込み直す（--set db=:memory: と組み合わせると DB を汚さない）")
    sub.add_parser("config")
    return ap


def main(argv: list[str] | None = None):
    args = parser().parse_args(argv)
    overrides = list(args.set) + ([f"db={json.dumps(args.db)}"] if args.db else [])
    try:
        app = build_app(config=load_config(args.config, overrides))
    except (ConfigError, ValueError) as e:
        sys.exit(str(e))
    {"ingest": cmd_ingest, "search": cmd_search, "eval": cmd_eval, "config": cmd_config}[args.cmd](app, args)


if __name__ == "__main__":
    main()
