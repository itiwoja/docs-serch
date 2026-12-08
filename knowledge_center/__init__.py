"""ナレッジセンター：社内資料の全文検索（SQLite FTS5 + MeCab）。

レイヤー（依存は外 → 内の一方向）
  interfaces     CLI・MCP サーバー
  application    ユースケース（取り込み・検索・評価）
  domain         モデル・分かち書きとチャンク分けの規則・検索の順位付け・ポート
  infrastructure SQLite・fugashi・ファイルシステムでポートを実装
  bootstrap.py   組み立て（コンポジションルート）
"""
