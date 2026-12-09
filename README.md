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

## 設定の切り替え（`kc.toml`）

索引（FTS5 の tokenize・bm25 の title の重み）、分かち書き（識別子の保護・捨てる品詞）、MeCab の辞書、検索方式（どの索引をどう組み合わせるか・RRF の重み）、候補数や RRF の k を `kc.toml` に書く。キーの説明は `kc.toml` のコメントにある。

```sh
KC=".venv/bin/python -m knowledge_center"
$KC config                                                    # 最終的な設定を表示
$KC --set search.rrf_k=30 eval --modes hybrid                 # 1 か所だけ上書き（検索側の値は ingest 不要）
$KC --set db=:memory: --set 'indexes.trigram.tokenize="trigram remove_diacritics 1"' eval --ingest   # 索引を変えて、メモリ上で取り込んで評価
$KC --config configs/experiment.toml eval --ingest --modes hybrid,hybrid_porter,hybrid_w   # 別ファイル（extends で kc.toml を引き継ぐ）
```

- `--set` の値は TOML として読む（読めなければ文字列）。表も書ける：`--set "modes.x={retrievers=[{index='trigram',query='trigram',tokenizer='guard'}]}"`
- 知らないキー・無い索引や分かち書きの名前は、起動時にエラーになる。
- `indexes`・`tokenizers`・`mecab` を変えたら ingest し直す。DB に索引を作った時の設定のハッシュを残してあり、違えば search / eval で警告が出る。普段の `kc.db` を壊したくなければ `db` を別にするか `:memory:` にする。
- MCP サーバーは環境変数 `KC_CONFIG` のファイルを読み、`search.default_mode` で引く。

## 構成（DDD のレイヤー）

依存の向きは interfaces → application → domain ← infrastructure の一方向。domain は SQLite・MeCab・MCP を知らない（`tests` の LayerTest で確かめる）。

| 層 | 場所 | 持つもの |
|---|---|---|
| domain | `knowledge_center/domain/` | `model.py`：Chunk・SourceDocument・SearchQuery・SearchHit・SearchMode<br>`analysis.py`：分かち書き・識別子の保護・クエリ語の取り出し<br>`chunking.py`：資料をチャンクに切る規則<br>`retrieval.py`：Retriever（全文・語の種類数での並べ直し・部分一致）と RRF<br>`ports.py`：ChunkRepository・FullTextIndex・Corpus・KnowledgeStore |
| application | `knowledge_center/application/` | ユースケース：IngestCorpus・SearchKnowledge・EvaluateSearch |
| infrastructure | `knowledge_center/infrastructure/` | SQLite FTS5（`sqlite_store.py`）、fugashi（`fugashi_analyzer.py`）、フォルダの読み込み（`filesystem_corpus.py`） |
| interfaces | `knowledge_center/interfaces/` | CLI（`cli.py`）、MCP サーバー（`mcp_server.py`・`query_guide.md`） |
| 組み立て | `knowledge_center/config.py`・`bootstrap.py` | `kc.toml` を読んで検証し、その通りに索引・分かち書き・検索方式ごとの Retriever の組を作ってポートに差し込む |

## 用語

- **資料**：コーパスの 1 ファイル。直下のフォルダ名が種類（knowledge / specs / logs）
- **チャンク**：検索の単位。ナレッジは 1 件まるごと、仕様書は `## ` の見出しごと、ログは空行で区切ったブロックごと
- **索引**：既定は unicode61・trigram・mecab・mecab_guard の 4 つ（`kc.toml` の `indexes`）。同じチャンクを形を変えて入れる
- **検索方式**：どの索引をどう組み合わせるか。複数のクエリ・複数の索引の結果は RRF で合算する

## 評価の指標

`eval` は順位の精度（R@k・MRR）と、LLM が読む量（推定トークン）を出す。読む量は MCP が返すのと同じ形（`Presenter.render`。`search.layout` で並べ替え、`search.max_chars` で切る）で数える。

- **tok@k**：既定の件数（`search.limit`）を返したときの量
- **→gold**：上から読んで最初の正解を読み終えるまでの量。10 件以内に無ければ 10 件分を全部読んだ量
- **R@予算**（`--budgets 500,1000,2000`）：その量まで読んで正解に届く問いの割合

正解は、切った後の本文に anchor が残っているものだけを数える。ただし anchor は正解のチャンクを見分けるための文字列で、答えそのものではない。max_chars を小さくすると「正解に届いた」が甘く出る。

問いに `facts`（答えて実装するのに欠かせない文字列。配列は別案）があれば、返した文章にそれがそろうかも測る。返し方（切り方・件数・並べ方）の良し悪しは、anchor よりこちらで決める。

- **F@k**：既定の件数で事実が全部そろう問いの割合。**cov@k** はそろう事実の割合
- **→facts** / **F@予算**：全部そろうまでに読む量と、その量まででそろう割合

facts の正本は `eval/facts_draft/*.jsonl`（理由 `why` 付き）。直したら `.venv/bin/python eval/merge_facts.py --apply` で検査して `queries.jsonl` に取り込む（確認用の `eval/facts_review.md` も書き直す）。

設定を決めるときは、問いを奇数と偶数に分けて、両方で同じ向きに効くことを確かめる。70 問しかないので、1 問で R@k が 1.4pt 動く。

既にある部品の組み合わせでよければ `kc.toml` の `modes` に足すだけでよい。新しい並べ方を作るときは、`domain/retrieval.py` に Retriever を書き、`config.py` の `RetrieverSettings` と `bootstrap.py` の `retriever()` で設定から選べるようにする。
