#!/usr/bin/env python3
"""ナレッジセンター：SQLite FTS5 で社内資料を検索する検証用の実装。

方式（--mode）
  unicode61   : 素の文章を unicode61 で索引（日本語は区切れない基準線）
  trigram     : 素の文章を trigram で索引（部分一致）
  mecab       : MeCab で分かち書きしてから unicode61 で索引
  mecab_guard : 識別子・エラーコード（HB-1042, X-Hb-Idempotency-Key, ord_ など）を
                MeCab に通さず 1 語のまま守ってから分かち書き
  hybrid      : mecab_guard と trigram の結果を RRF で合算
  grep        : 索引なし。キーワードの部分一致の数で並べる（rg 相当の基準線）

使い方
  kc.py ingest [corpus_dir]
  kc.py search "キーワード1 キーワード2 ..." [--mode hybrid] [-k 5] [--json]
  複数のクエリは --q を重ねる（RRF で合算）
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import sys
import unicodedata
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB = ROOT / "kc.db"
MODES = ["unicode61", "trigram", "mecab", "mecab_guard", "hybrid", "grep",
         "mg_coord", "hybrid_coord"]
# mg_coord     : mecab_guard。クエリの識別子は部品に分けず、上位 50 件を「当たったクエリ語の種類数」で並べ直す
# hybrid_coord : mg_coord と trigram を RRF

# 識別子：英数字に - _ . : / を含むまとまり（HB-1042, X-Hb-Idempotency-Key, ord_01H.., kura.tx, ukifune:retry）
IDENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9_\-.:/]*[A-Za-z0-9_]|[A-Za-z0-9]")
DROP_POS = {"助詞", "助動詞", "補助記号", "記号", "空白"}


def norm(s: str) -> str:
    return unicodedata.normalize("NFKC", s).lower()


@lru_cache(maxsize=1)
def tagger():
    import fugashi

    return fugashi.Tagger()


def mecab_tokens(text: str, guard: bool, drop: bool = True, parts: bool = True) -> list[str]:
    text = norm(text)
    out: list[str] = []
    pos = 0
    pieces = []
    if guard:
        for m in IDENT.finditer(text):
            pieces.append((text[pos:m.start()], False))
            pieces.append((m.group(0), True))
            pos = m.end()
    pieces.append((text[pos:], False))
    for chunk, is_ident in pieces:
        if not chunk.strip():
            continue
        if is_ident:
            out.append(chunk)
            # 区切りでも引けるように部品も入れる（x-hb-idempotency-key → idempotency）
            sub = [p for p in re.split(r"[\-_.:/]", chunk) if p]
            if len(sub) > 1 and parts:
                out.extend(sub)
            continue
        for w in tagger()(chunk):
            if drop and w.feature.pos1 in DROP_POS:
                continue
            s = w.surface.strip()
            if drop and len(s) == 1 and re.match(r"[ぁ-ん]", s):
                continue
            if s:
                out.append(s)
    return out


# ---------------------------------------------------------------- 取り込み

def chunk_markdown(path: Path, text: str):
    title = ""
    fm = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    meta = ""
    if fm:
        meta = fm.group(1)
        t = re.search(r"^title:\s*(.+)$", meta, re.M)
        title = t.group(1).strip() if t else ""
        text = text[fm.end():]
    h1 = re.search(r"^# (.+)$", text, re.M)
    if h1 and not title:
        title = h1.group(1).strip()
    if "knowledge" in path.parts:
        # ナレッジは 1 件まるごと 1 チャンク（症状と解決が分かれると使えない）
        yield title, title, (meta + "\n" + text).strip()
        return
    parts = re.split(r"^(?=## )", text, flags=re.M)
    for p in parts:
        p = p.strip()
        if not p:
            continue
        m = re.match(r"## (.+)", p)
        heading = m.group(1).strip() if m else title
        if not m and len(p) < 80:
            continue  # # タイトルだけの先頭
        yield title, heading, p


def chunk_log(path: Path, text: str):
    for i, block in enumerate(re.split(r"\n\s*\n", text)):
        block = block.strip()
        if block:
            yield path.name, f"block{i}", block


def ingest(corpus: Path):
    if DB.exists():
        DB.unlink()
    con = sqlite3.connect(DB)
    con.executescript(
        """
        CREATE TABLE chunks(id INTEGER PRIMARY KEY, type TEXT, path TEXT, title TEXT, heading TEXT, body TEXT);
        CREATE VIRTUAL TABLE f_unicode61 USING fts5(title, body, tokenize='unicode61');
        CREATE VIRTUAL TABLE f_trigram   USING fts5(title, body, tokenize='trigram');
        CREATE VIRTUAL TABLE f_mecab       USING fts5(title, body, tokenize="unicode61 tokenchars '-_.:/'");
        CREATE VIRTUAL TABLE f_mecab_guard USING fts5(title, body, tokenize="unicode61 tokenchars '-_.:/'");
        """
    )
    n = 0
    for f in sorted(corpus.rglob("*")):
        if f.suffix not in (".md", ".log"):
            continue
        text = f.read_text(encoding="utf-8")
        typ = f.relative_to(corpus).parts[0]
        gen = chunk_log(f, text) if f.suffix == ".log" else chunk_markdown(f, text)
        for title, heading, body in gen:
            rel = str(f.relative_to(ROOT))
            cur = con.execute(
                "INSERT INTO chunks(type,path,title,heading,body) VALUES(?,?,?,?,?)",
                (typ, rel, title, heading, body),
            )
            cid = cur.lastrowid
            head = f"{title} {heading}"
            con.execute("INSERT INTO f_unicode61(rowid,title,body) VALUES(?,?,?)", (cid, norm(head), norm(body)))
            con.execute("INSERT INTO f_trigram(rowid,title,body) VALUES(?,?,?)", (cid, norm(head), norm(body)))
            for tbl, guard in (("f_mecab", False), ("f_mecab_guard", True)):
                con.execute(
                    f"INSERT INTO {tbl}(rowid,title,body) VALUES(?,?,?)",
                    (cid, " ".join(mecab_tokens(head, guard)), " ".join(mecab_tokens(body, guard))),
                )
            n += 1
    con.commit()
    print(f"ingested {n} chunks -> {DB}")


# ---------------------------------------------------------------- 検索

def q(term: str) -> str:
    return '"' + term.replace('"', '""') + '"'


def query_terms(query: str, mode: str) -> list[str]:
    if mode == "unicode61":
        terms = [t for t in re.split(r"[\s　、。,]+", norm(query)) if t]
    elif mode == "trigram":
        # trigram は 3 文字未満の語では引けない。短い語は捨てる
        ws = [t for t in re.split(r"[\s　、。,]+", norm(query)) if t]
        terms = [t for t in ws + mecab_tokens(query, guard=True) if len(t) >= 3]
    elif mode == "mg_coord":
        terms = mecab_tokens(query, guard=True, parts=False)
    else:
        terms = mecab_tokens(query, guard=(mode == "mecab_guard"))
    return list(dict.fromkeys(terms))


def build_match(query: str, mode: str) -> str | None:
    terms = query_terms(query, mode)
    return " OR ".join(q(t) for t in terms) if terms else None


def fts_search(con, query: str, mode: str, limit: int) -> list[int]:
    match = build_match(query, mode)
    if not match:
        return []
    table = "mecab_guard" if mode == "mg_coord" else mode
    # title を本文の 3 倍重く
    sql = f"SELECT rowid, title || ' ' || body FROM f_{table} WHERE f_{table} MATCH ? ORDER BY bm25(f_{table}, 3.0, 1.0) LIMIT ?"
    try:
        rows = list(con.execute(sql, (match, limit)))
    except sqlite3.OperationalError:
        return []
    if mode != "mg_coord":
        return [r[0] for r in rows]
    terms = query_terms(query, mode)
    scored = []
    for rank, (cid, text) in enumerate(rows):
        toks = set(text.split())
        coord = sum(1 for t in terms if t in toks)
        scored.append((-coord, rank, cid))
    scored.sort()
    return [c for *_, c in scored]


def grep_search(con, query: str, limit: int) -> list[int]:
    terms = [t for t in re.split(r"[\s　、。,]+", norm(query)) if t]
    scored = []
    for cid, title, heading, body in con.execute("SELECT id,title,heading,body FROM chunks"):
        text = norm(f"{title} {heading} {body}")
        hit = sum(1 for t in terms if t in text)
        if hit:
            scored.append((hit, sum(text.count(t) for t in terms), cid))
    scored.sort(reverse=True)
    return [c for *_, c in scored[:limit]]


def rrf(lists: list[list[int]], k: int = 60) -> list[int]:
    score: dict[int, float] = {}
    for lst in lists:
        for rank, cid in enumerate(lst):
            score[cid] = score.get(cid, 0) + 1 / (k + rank + 1)
    return sorted(score, key=lambda c: -score[c])


def search_ids(con, queries: list[str], mode: str, limit: int = 10) -> list[int]:
    lists = []
    for query in queries:
        if mode == "grep":
            lists.append(grep_search(con, query, 50))
        elif mode in ("hybrid", "hybrid_coord"):
            lists.append(fts_search(con, query, "mecab_guard" if mode == "hybrid" else "mg_coord", 50))
            lists.append(fts_search(con, query, "trigram", 50))
        else:
            lists.append(fts_search(con, query, mode, 50))
    return rrf(lists)[:limit] if len(lists) > 1 else lists[0][:limit]


def search(queries: list[str], mode: str = "hybrid", k: int = 5, max_chars: int = 1500):
    con = sqlite3.connect(DB)
    ids = search_ids(con, queries, mode, k)
    out = []
    for cid in ids:
        typ, path, title, heading, body = con.execute(
            "SELECT type,path,title,heading,body FROM chunks WHERE id=?", (cid,)
        ).fetchone()
        out.append({"id": cid, "type": typ, "path": path, "title": title, "heading": heading,
                    "body": body if len(body) <= max_chars else body[:max_chars] + "…"})
    return out


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("ingest")
    a.add_argument("corpus", nargs="?", default=str(ROOT / "corpus"))
    s = sub.add_parser("search")
    s.add_argument("query", nargs="?")
    s.add_argument("--q", action="append", default=[], help="追加のクエリ（RRF で合算）")
    s.add_argument("--mode", default="hybrid", choices=MODES)
    s.add_argument("-k", type=int, default=5)
    s.add_argument("--json", action="store_true")
    args = ap.parse_args()
    if args.cmd == "ingest":
        ingest(Path(args.corpus))
        return
    queries = ([args.query] if args.query else []) + args.q
    if not queries:
        sys.exit("query required")
    res = search(queries, args.mode, args.k)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    else:
        for i, r in enumerate(res, 1):
            print(f"=== [{i}] {r['path']} :: {r['heading']}\n{r['body']}\n")


if __name__ == "__main__":
    main()
