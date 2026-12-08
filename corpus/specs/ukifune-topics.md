# Ukifune：トピック設計

## Ukifune とは
Ukifune は Hakobune の社内メッセージキューで、Redis Streams の上に作ったラッパーライブラリと運用規約の総称である。専用クラスター `redis-ukifune`（Redis 7.2、3 シャード）を使う。各言語向けにクライアントがある：TypeScript（`@minamo/ukifune`）、Python（`ukifune-py`）、Go（`github.com/minamo-lt/ukifune-go`）。Redis の `XADD` / `XREADGROUP` を直接呼ぶことは禁止で、必ずクライアント経由にする（エンベロープの付与と再送制御がクライアントにあるため）。

## トピック命名規約
トピック名は `<ドメイン>.<事象>.v<スキーマ版>` の形式。事象は過去形で書く。Redis 上のストリームキーは `uf:<トピック名>` になる。

| トピック | 発行元 | 主な購読者 |
|---|---|---|
| `order.created.v2` | hb-api | hb-dispatcher, hb-ledger |
| `order.cancelled.v1` | hb-api | hb-dispatcher, hb-ledger |
| `dispatch.assigned.v1` | hb-dispatcher | hb-api, Tsunagu |
| `dispatch.replanned.v1` | hb-dispatcher | hb-api |
| `carrier.status_updated.v1` | Tsunagu | hb-api, hb-ledger |
| `ledger.invoice.issued.v1` | hb-ledger | hb-api（Webhook 配信） |
| `ledger.closing.completed.v1` | hb-ledger | 経理連携バッチ |

`order.created.v1` は API v1 時代のスキーマで、2024-06 に発行を停止した。購読設定に残っていると何も届かないまま待ち続けるので注意。

## メッセージエンベロープ
クライアントは業務データを次のエンベロープで包む。

```json
{
  "id": "evt_01JA2M5Q7R8S9T0V1W2X3Y4Z5A",
  "topic": "order.created.v2",
  "schema_version": 2,
  "occurred_at": "2024-11-05T03:12:45Z",
  "trace_id": "4f1c9a2b7d3e8f60a1b2c3d4e5f60718",
  "tenant": "shp_01HZX3K9M2N4P6Q8R0S2T4V6W8",
  "idem_key": "ord_01JA2M5PZ0...:created",
  "payload": { }
}
```

`trace_id` は OpenTelemetry の W3C 形式（32桁16進）で、ログの `trace_id` と同じ値になる。`occurred_at` は UTC。

## コンシューマーグループ
購読者はサービス名をコンシューマーグループ名にする（例：`cg.hb-dispatcher`）。コンシューマー名は Pod 名。グループはデプロイ時のマイグレーションジョブ `ukifune-provision` が `XGROUP CREATE ... MKSTREAM` で作る。グループがないまま購読しようとすると HB-5003 が出る。新しいトピックを購読するときは `ukifune/groups.yaml` に追記し、プロビジョニングを先にデプロイすること。

## ペイロードサイズとストリーム長
1メッセージの上限は `UKIFUNE_MAX_PAYLOAD_BYTES`（既定 262144 = 256KiB）。超えると発行時に HB-5020 を返す。大きなデータ（配車計画の全経路など）は S3 互換ストレージ `hb-blob` に置き、`payload.blob_ref` で参照を渡す。ストリームは `XADD ... MAXLEN ~ 1000000`（`UKIFUNE_STREAM_MAXLEN`）で概算トリミングする。購読者が長時間止まると、未読のメッセージがトリミングで消え HB-5031 が出る。

## スキーマ版の上げ方
互換性のないペイロード変更はトピック名の版を上げる（`v1` → `v2`）。移行期間は新旧両方に発行（デュアルパブリッシュ）し、全購読者が移行してから旧トピックを止める。同じトピック内で `schema_version` が想定と違うメッセージを受け取ると、クライアントは HB-5025 を出してそのメッセージを DLQ に送る。スキーマ定義は `ukifune/schemas/<topic>.json`（JSON Schema）に置き、CI で発行側と購読側の両方を検証する。

## 順序保証
Redis Streams はストリーム単位で順序を保つが、同じグループ内で複数コンシューマーが並列に処理するため、処理順は保証されない。順序が必要な処理（同じ注文のステータス更新など）は、購読側で `payload.version` を見て古いイベントを捨てる。hb-api は `orders.version` より小さい版のイベントを無視し、ログに `stale_event_skipped` を出す。順序が厳密に必要なトピックはパーティション（`uf:<topic>:p<0-7>`、キーは注文ID のハッシュ）を使う設定 `UKIFUNE_PARTITIONS=8` にできる。現在パーティション化しているのは `carrier.status_updated.v1` だけ。
