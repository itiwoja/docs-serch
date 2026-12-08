# ナレッジセンター（docs-serch）

社内資料（仕様書・エラーログ・障害対応のナレッジ）を SQLite FTS5 + MeCab で全文検索する。CLI と MCP サーバー（`kc_search`）から使う。

## 使い方

```sh
.venv/bin/python -m knowledge_center ingest                     # corpus/ → kc.db
.venv/bin/python -m knowledge_center search "HB-1024 409 再送" --q "冪等 二重送信" -k 5
.venv/bin/python -m knowledge_center eval --modes hybrid,grep --misses
.venv/bin/python -m knowledge_center.interfaces.mcp_server      # MCP（stdio）
.venv/bin/python -m unittest discover -s tests
```

前と同じ入口（`kc.py`・`eval.py`・`mcp_server.py`）も残してあり、中でこのパッケージを呼ぶ。

## 構成（DDD のレイヤー）

依存の向きは interfaces → application → domain ← infrastructure の一方向。domain は SQLite・MeCab・MCP を知らない（`tests` の LayerTest で確かめる）。

| 層 | 場所 | 持つもの |
|---|---|---|
| domain | `knowledge_center/domain/` | `model.py`：Chunk・SourceDocument・SearchQuery・SearchHit・SearchMode<br>`analysis.py`：分かち書き・識別子の保護・クエリ語の取り出し<br>`chunking.py`：資料をチャンクに切る規則<br>`retrieval.py`：Retriever（全文・語の種類数での並べ直し・部分一致）と RRF<br>`ports.py`：ChunkRepository・FullTextIndex・Corpus・KnowledgeStore |
| application | `knowledge_center/application/` | ユースケース：IngestCorpus・SearchKnowledge・EvaluateSearch |
| infrastructure | `knowledge_center/infrastructure/` | SQLite FTS5（`sqlite_store.py`）、fugashi（`fugashi_analyzer.py`）、フォルダの読み込み（`filesystem_corpus.py`） |
| interfaces | `knowledge_center/interfaces/` | CLI（`cli.py`）、MCP サーバー（`mcp_server.py`・`query_guide.md`） |
| 組み立て | `knowledge_center/bootstrap.py` | 検索方式ごとの Retriever の組（hybrid = mecab_guard + trigram など）とポートの実装を差し込む |

## 用語

- **資料**：コーパスの 1 ファイル。直下のフォルダ名が種類（knowledge / specs / logs）
- **チャンク**：検索の単位。ナレッジは 1 件まるごと、仕様書は `## ` の見出しごと、ログは空行で区切ったブロックごと
- **索引**：unicode61・trigram・mecab・mecab_guard の 4 つ。同じチャンクを形を変えて入れる
- **検索方式**：どの索引をどう組み合わせるか。複数のクエリ・複数の索引の結果は RRF で合算する

検索方式を足すときは、`domain/retrieval.py` に Retriever を書き、`bootstrap.py` の `strategies` に登録して、`SearchMode` に値を足す。
