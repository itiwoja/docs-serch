# Ukifune：再送・DLQ・運用

## ack と再配信の仕組み
購読者はメッセージ処理が成功したら `ack()` を呼ぶ（内部で `XACK`）。ack されないメッセージは Pending Entries List（PEL）に残る。各クライアントは定期的に `XAUTOCLAIM` で、アイドル時間が `UKIFUNE_ACK_TIMEOUT_MS`（既定 30000）を超えた保留メッセージを奪い取り、再配信する。処理が 30 秒を超える購読者（hb-dispatcher の最適化など）は、`extendLease()` で処理中であることを知らせないと、別の Pod に再配信されて二重処理になる。

## 再送回数とバックオフ
処理が例外で失敗した場合、クライアントは `nack()` してバックオフ後に再配信する。設定は次のとおり。

| 設定キー | 既定値 | 説明 |
|---|---|---|
| `UKIFUNE_MAX_DELIVERIES` | 5 | 最初の配信を含む最大配信回数 |
| `UKIFUNE_RETRY_BASE_MS` | 2000 | バックオフの基準 |
| `UKIFUNE_RETRY_MAX_MS` | 300000 | バックオフの上限（5分） |
| `UKIFUNE_RETRY_JITTER` | 0.2 | ±20% のジッター |

待ち時間は `base * 2^(n-1)` で、2秒・4秒・8秒・16秒となる。`UKIFUNE_MAX_RETRIES` は旧名で、値は「再送回数」（最初の配信を含まない）だった。旧名を設定すると +1 して読み替え、警告ログを出す。両方設定すると `UKIFUNE_MAX_DELIVERIES` が優先される。

## DLQ（デッドレターキュー）
最大配信回数を超えたメッセージは `<topic>.dlq`（ストリームキーは `uf:<topic>.dlq`）に移され、HB-5010 がログに出る。DLQ のメッセージには `dlq_reason`、`last_error`、`delivery_count`、`consumer_group` が付く。DLQ はトピックごと・コンシューマーグループごとに分かれない点に注意（同じトピックを購読する全グループの失敗が同じ DLQ に入る）。調査時は `consumer_group` で絞り込む。DLQ の保持は 14 日（`UKIFUNE_DLQ_RETENTION_DAYS=14`）。

## DLQ からの再投入
原因を直したら `ukifune-cli` で再投入する。

```bash
ukifune-cli dlq list order.created.v2 --group cg.hb-ledger --since 2024-11-05T00:00:00Z
ukifune-cli dlq replay order.created.v2 --group cg.hb-ledger --ids evt_01JA...,evt_01JB...
ukifune-cli dlq replay order.created.v2 --group cg.hb-ledger --all --rate 50
```

`replay` は元のトピックに再発行するのではなく、指定したグループにだけ届く再投入用ストリーム `uf:<topic>.replay.<group>` に入れる。他のグループで二重処理されないための仕組みである。`--rate` は毎秒の件数で、既定 20。

## 失敗の分類（再送すべきか）
クライアントは例外の種類で再送の要否を判断する。`RetryableError`（TS）/ `ukifune.Retryable`（Python）/ `ukifune.ErrRetryable`（Go）を投げると再送、`PermanentError` 系を投げると即 DLQ に送る（HB-5012）。それ以外の未分類の例外は再送扱い。バリデーションエラーや HB-5025（スキーマ版不一致）を再送しても無駄なので、`PermanentError` にすること。

## Redis 接続断と発行のリトライ
発行（`publish`）時に Redis へ接続できない場合、クライアントは 3 回（100ms・400ms・1600ms）リトライし、それでも失敗したら HB-5001 を投げる。hb-api の注文作成では、発行失敗で注文作成全体を失敗させないよう、トランザクショナル・アウトボックス（`outbox_events` テーブル）を使う。アウトボックスの中継プロセス `uf-relay` が 1 秒ごとに未発行行を発行する。接続そのものが切れて購読が止まった場合は HB-5050 が出て、クライアントは 5 秒間隔で再接続する。

## 監視指標
主要な指標は `ukifune_pending_messages`（グループごとの PEL 件数）、`ukifune_consumer_lag`（未読件数）、`ukifune_dlq_messages_total`、`ukifune_redeliveries_total`。アラート条件は、PEL が 10,000 件を 10 分超える、DLQ への流入が 5 分で 100 件を超える、ラグがストリーム長の 80% を超える（HB-5031 の前兆）の3つ。オンコールは `#ukifune-alerts` に通知される。

## よくある二重処理の原因
1. 処理時間が `UKIFUNE_ACK_TIMEOUT_MS` を超え、`XAUTOCLAIM` で別 Pod に奪われた（HB-5014 が出る）。
2. ack の前に Pod が SIGTERM で落ちた（graceful shutdown の猶予 25 秒内に処理が終わらなかった）。
3. DLQ からの再投入を `--group` 指定なしで行った（古い CLI v0.8 以前は全グループに再投入していた）。

購読側は常に冪等に実装すること。ledger は `source_event_id` の一意制約、dispatcher は `processed_events` テーブルで重複を弾いている。
