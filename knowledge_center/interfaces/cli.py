"""コマンドライン：ingest / search / eval。

  python -m knowledge_center ingest [corpus_dir]
  python -m knowledge_center search "キーワード1 キーワード2" [--q "言い換え"] [--mode hybrid] [-k 5] [--json]
  python -m knowledge_center eval [--file eval/queries.jsonl] [--modes hybrid,grep] [--styles question,llm] [--misses]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from ..application.evaluation import EvalCase
from ..bootstrap import DEFAULT_CORPUS, DEFAULT_DB, ROOT, build_app
from ..domain.model import SearchMode, SearchQuery
from ..infrastructure.filesystem_corpus import FileSystemCorpus

MODES = [m.value for m in SearchMode]


def cmd_ingest(app, args):
    n = app.ingest.execute(FileSystemCorpus(Path(args.corpus), ROOT))
    print(f"ingested {n} chunks -> {args.db}")


def cmd_search(app, args, max_chars: int = 1500):
    keywords = ([args.query] if args.query else []) + args.q
    try:
        query = SearchQuery(tuple(keywords), SearchMode(args.mode), args.k)
    except ValueError as e:
        sys.exit(str(e))
    hits = app.search.execute(query)
    if args.json:
        print(json.dumps([{"id": h.chunk.id, "type": str(h.chunk.type), "path": h.chunk.path,
                           "title": h.chunk.title, "heading": h.chunk.heading,
                           "body": h.excerpt(max_chars)} for h in hits], ensure_ascii=False, indent=1))
        return
    for h in hits:
        print(f"=== [{h.rank}] {h.chunk.path} :: {h.chunk.heading}\n{h.excerpt(max_chars)}\n")


def cmd_eval(app, args):
    cases = [EvalCase.from_dict(json.loads(l)) for l in open(args.file, encoding="utf-8") if l.strip()]
    modes = [SearchMode(m) for m in args.modes.split(",")]
    table = app.evaluate.execute(cases, modes, args.styles.split(","))
    print(f"{len(cases)} questions\n")
    print(f"{'style':9} {'mode':12} {'R@1':>6} {'R@5':>6} {'R@10':>6} {'MRR':>6}")
    for (style, mode), s in table.items():
        print(f"{style:9} {mode:12} {s.r1:6.3f} {s.r5:6.3f} {s.r10:6.3f} {s.mrr:6.3f}")
    cats = sorted({c for s in table.values() for c in s.by_category})
    print("\nR@5 by category")
    print(f"{'style':9} {'mode':12} " + " ".join(f"{c[:12]:>12}" for c in cats))
    for (style, mode), s in table.items():
        v = s.by_category
        print(f"{style:9} {mode:12} " + " ".join(
            f"{(sum(v[c]) / len(v[c]) if v[c] else float('nan')):12.2f}" for c in cats))
    if args.misses:
        print()
        for (style, mode), s in table.items():
            print((style, mode.value), " ".join(s.misses))


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="knowledge_center")
    ap.add_argument("--db", default=str(DEFAULT_DB))
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ingest")
    a.add_argument("corpus", nargs="?", default=str(DEFAULT_CORPUS))
    s = sub.add_parser("search")
    s.add_argument("query", nargs="?")
    s.add_argument("--q", action="append", default=[], help="追加のクエリ（RRF で合算）")
    s.add_argument("--mode", default=SearchMode.HYBRID.value, choices=MODES)
    s.add_argument("-k", type=int, default=5)
    s.add_argument("--json", action="store_true")
    e = sub.add_parser("eval")
    e.add_argument("--file", default=str(ROOT / "eval" / "queries.jsonl"))
    e.add_argument("--modes", default=",".join(MODES))
    e.add_argument("--styles", default="question,llm")
    e.add_argument("--misses", action="store_true")
    return ap


def main(argv: list[str] | None = None):
    args = parser().parse_args(argv)
    app = build_app(args.db)
    {"ingest": cmd_ingest, "search": cmd_search, "eval": cmd_eval}[args.cmd](app, args)


if __name__ == "__main__":
    main()
