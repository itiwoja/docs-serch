"""facts の下書き（eval/facts_draft/*.jsonl）を検査して eval/queries.jsonl に取り込み、確認用のシートを書く。

  .venv/bin/python eval/merge_facts.py            # 検査だけ（取り込まない）
  .venv/bin/python eval/merge_facts.py --apply    # queries.jsonl に facts を書き込む

検査：各 fact（別案のどれか）が正解チャンクのどれかに、空白・全角半角・大小を無視してそのまま出るか。
正解チャンクに無くてもコーパスのどこかにあれば注意（答えが複数の資料に分かれている問い）、どこにも無ければ問題。
他に「6 チャンク以上に出る」事実を注意として出す（関係ない資料でもそろったと判定されやすい）。
シート：eval/facts_review.md（問い・事実・理由・正解チャンクの該当行）。人はこれを読んで直す。
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from knowledge_center.application.evaluation import EvalCase, Fact, squash  # noqa: E402
from knowledge_center.bootstrap import build_app  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    args = ap.parse_args()

    qpath = ROOT / "eval/queries.jsonl"
    rows = [json.loads(line) for line in qpath.read_text(encoding="utf-8").splitlines() if line.strip()]
    drafts = {}
    for p in sorted((ROOT / "eval/facts_draft").glob("*.jsonl")):
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                d = json.loads(line)
                drafts[d["id"]] = d

    app = build_app()
    chunks = list(app.store.all())
    all_texts = [(c, squash(c.heading + "\n" + c.body)) for c in chunks]
    problems, notes_all = [], []
    sheet = ["# facts の確認シート\n",
                           "各問いの事実が「答えて実装するのに欠かせないもの」か、足りない・余計なものがないかを見る。"
                           "直すときは eval/facts_draft/*.jsonl を直して `merge_facts.py --apply` をやり直す。\n"]
    for row in rows:
        d = drafts.get(row["id"])
        if not d:
            problems.append(f"{row['id']}: 下書きが無い")
            continue
        case = EvalCase.from_dict(row)
        gold_chunks = [c for c in chunks if any(g.matches(c) for g in case.gold)]
        texts = [(c, squash(c.heading + "\n" + c.body)) for c in gold_chunks]
        facts = [Fact.from_json(f) for f in d["facts"]]
        if not 1 <= len(facts) <= 5:
            problems.append(f"{row['id']}: fact の数が {len(facts)}")
        why = d.get("why") or []
        sheet.append(f"## {row['id']} [{row.get('category', '-')}]\n質問: {row['question']}\n")
        for i, f in enumerate(facts):
            where = [c for c, t in texts if f.found_in(t)]
            anywhere = [c for c, t in all_texts if f.found_in(t)]
            mark = ""
            if not where and anywhere:
                mark = "  **← 正解チャンクの外**"
                notes_all.append(f"{row['id']}: 正解チャンクの外にある fact: {f}")
            elif not where:
                mark = "  **← コーパスに無い**"
                problems.append(f"{row['id']}: コーパスに無い fact: {f}")
            if len(anywhere) >= 6:
                mark += f"  （{len(anywhere)} チャンクに出る）"
                notes_all.append(f"{row['id']}: {len(anywhere)} チャンクに出る fact: {f}")
            src = (where or anywhere)[0].path.split("/")[-1] if (where or anywhere) else "-"
            reason = why[i] if i < len(why) else ""
            sheet.append(f"- `{f}` （{src}）{mark}\n  - {reason}")
        notes = [w for w in why if "要確認" in w]
        if notes:
            sheet.append(f"\n> 要確認: {' / '.join(notes)}")
        sheet.append("")
        row["facts"] = d["facts"]

    (ROOT / "eval/facts_review.md").write_text("\n".join(sheet), encoding="utf-8")
    print(f"{len(rows)} 問、下書き {len(drafts)} 件、問題 {len(problems)} 件、注意 {len(notes_all)} 件 → eval/facts_review.md")
    for p in notes_all:
        print("  注意", p)
    for p in problems:
        print(" ", p)
    if args.apply:
        if problems:
            print("問題があるので取り込まない")
            return 1
        qpath.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print("queries.jsonl に facts を書き込んだ")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
