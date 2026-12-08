#!/usr/bin/env python3
"""検索精度の評価。eval/queries.jsonl の各問について、方式ごとに Recall@k と MRR を出す。

queries.jsonl の 1 行：
 {"id": "q01", "category": "error_code", "question": "開発 LLM が迷ったときの文",
  "llm_queries": ["キーワード 列", ...],   # 開発 LLM が作った検索クエリ（無ければ question だけ）
  "gold": [{"path": "corpus/knowledge/x.md", "anchor": "正解チャンクにだけ出る文字列 or null"}]}
"""
from __future__ import annotations

import argparse
import json
import sqlite3
from collections import defaultdict

import kc


def relevant(con, cid: int, gold: list[dict]) -> int | None:
    path, heading, body = con.execute("SELECT path,heading,body FROM chunks WHERE id=?", (cid,)).fetchone()
    text = kc.norm(heading + "\n" + body)
    for i, g in enumerate(gold):
        if g["path"] == path and (not g.get("anchor") or kc.norm(g["anchor"]) in text):
            return i
    return None


def evaluate(items, modes, styles, K=10):
    con = sqlite3.connect(kc.DB)
    table = {}
    per_cat = defaultdict(lambda: defaultdict(list))
    misses = defaultdict(list)
    for style in styles:
        for mode in modes:
            r1 = r5 = r10 = mrr = 0.0
            n = 0
            for it in items:
                queries = [it["question"]] if style == "question" else it.get("llm_queries") or [it["question"]]
                ids = kc.search_ids(con, queries, mode, K)
                found = {}
                for rank, cid in enumerate(ids, 1):
                    gi = relevant(con, cid, it["gold"])
                    if gi is not None and gi not in found:
                        found[gi] = rank
                g = len(it["gold"])
                hit = lambda k: sum(1 for r in found.values() if r <= k) / g
                first = min(found.values()) if found else None
                r1 += hit(1); r5 += hit(5); r10 += hit(10)
                mrr += 1 / first if first else 0
                per_cat[(style, mode)][it.get("category", "-")].append(hit(5))
                if hit(5) < 1:
                    misses[(style, mode)].append(it["id"])
                n += 1
            table[(style, mode)] = (r1 / n, r5 / n, r10 / n, mrr / n)
    return table, per_cat, misses


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", default="eval/queries.jsonl")
    ap.add_argument("--modes", default=",".join(kc.MODES))
    ap.add_argument("--styles", default="question,llm")
    ap.add_argument("--misses", action="store_true")
    args = ap.parse_args()
    items = [json.loads(l) for l in open(args.file, encoding="utf-8") if l.strip()]
    modes = args.modes.split(",")
    styles = args.styles.split(",")
    table, per_cat, misses = evaluate(items, modes, styles)
    print(f"{len(items)} questions\n")
    print(f"{'style':9} {'mode':12} {'R@1':>6} {'R@5':>6} {'R@10':>6} {'MRR':>6}")
    for (style, mode), (a, b, c, d) in table.items():
        print(f"{style:9} {mode:12} {a:6.3f} {b:6.3f} {c:6.3f} {d:6.3f}")
    cats = sorted({c for v in per_cat.values() for c in v})
    print("\nR@5 by category")
    print(f"{'style':9} {'mode':12} " + " ".join(f"{c[:12]:>12}" for c in cats))
    for key, v in per_cat.items():
        print(f"{key[0]:9} {key[1]:12} " + " ".join(
            f"{(sum(v[c]) / len(v[c]) if v[c] else float('nan')):12.2f}" for c in cats))
    if args.misses:
        print()
        for key, ids in misses.items():
            print(key, " ".join(ids))


if __name__ == "__main__":
    main()
