"""検索ヒットを LLM に返す文章にする規則（索引や順位には関わらない、見せ方だけ）。

レイアウト（search.layout）
  raw           : チャンクの本文をそのまま
  lean          : ナレッジの front matter から title・date・author を落とす（題は見出しに出る。日付と書き手は実装に要らない）
  solution_first: lean ＋ ナレッジの節を「解決 → 原因 → その他 → 症状」に並べ替える（切られるなら症状から）
  symptom_brief : solution_first ＋ 症状の節を symptom_chars 文字に縮める
  no_symptom    : lean ＋ 症状の節を落とす
仕様書とログはどのレイアウトでも本文をそのまま使う。最後に max_chars で切る。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from .model import Chunk, SearchHit

LAYOUTS = ("raw", "lean", "solution_first", "symptom_brief", "no_symptom")
DROP_META = ("title", "date", "author")
SECTION = re.compile(r"^(?=##\s)", re.M)
FIRST = ("解決",)
SECOND = ("原因",)
SYMPTOM = ("症状",)


def _split(body: str) -> tuple[str, list[tuple[str, str]]]:
    """ナレッジの本文を、先頭（front matter など）と (見出し, 節の全文) の列に分ける。"""
    parts = SECTION.split(body)
    head, sections = parts[0], []
    for p in parts[1:]:
        name = p.split("\n", 1)[0].lstrip("#").strip()
        sections.append((name, p.rstrip() + "\n"))
    return head, sections


def _lean_head(head: str) -> str:
    keep = [ln for ln in head.splitlines()
            if not any(re.match(rf"{k}\s*:", ln) for k in DROP_META)]
    return "\n".join(keep).strip()


def _is(name: str, words: tuple[str, ...]) -> bool:
    return name.startswith(words)


def shape(chunk: Chunk, layout: str = "raw", symptom_chars: int = 120) -> str:
    if layout == "raw" or not chunk.type.is_knowledge:
        return chunk.body
    head, sections = _split(chunk.body)
    head = _lean_head(head)
    if layout in ("solution_first", "symptom_brief"):
        order = lambda s: 0 if _is(s[0], FIRST) else 1 if _is(s[0], SECOND) else 3 if _is(s[0], SYMPTOM) else 2
        sections = sorted(sections, key=order)  # 安定ソートなので同じ組の中は元の順
    if layout == "symptom_brief":
        sections = [(n, _brief(t, symptom_chars) if _is(n, SYMPTOM) else t) for n, t in sections]
    if layout == "no_symptom":
        sections = [(n, t) for n, t in sections if not _is(n, SYMPTOM)]
    return "\n".join(x for x in [head, *(t.strip() for _, t in sections)] if x)


def _brief(section: str, n: int) -> str:
    title, _, rest = section.partition("\n")
    rest = rest.strip()
    return f"{title}\n{rest if len(rest) <= n else rest[:n] + '…'}"


@dataclass(frozen=True)
class Presenter:
    """検索ヒットを LLM に返す文章にする。MCP の kc_search と評価のトークン数はこれで揃える。"""

    max_chars: int = 1500
    layout: str = "raw"
    symptom_chars: int = 120

    def __post_init__(self):
        if self.layout not in LAYOUTS:
            raise ValueError(f"layout は {' / '.join(LAYOUTS)}: {self.layout}")

    def body(self, hit: SearchHit) -> str:
        text = shape(hit.chunk, self.layout, self.symptom_chars)
        return text if len(text) <= self.max_chars else text[:self.max_chars] + "…"

    def render(self, hit: SearchHit) -> str:
        return f"[{hit.rank}] {hit.chunk.path} :: {hit.chunk.heading}\n{self.body(hit)}"
