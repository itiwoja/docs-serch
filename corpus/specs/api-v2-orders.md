# API v2 リファレンス：注文（Orders）

## POST /v2/orders 注文作成
荷主が配送注文を1件作成する。`X-Hb-Idempotency-Key` は必須で、付けないと 400 と HB-1011（`idempotency key required`）を返す。必須フィールドは `pickup`（集荷地）、`dropoff`（配達先）、`items`（1〜100件）、`delivery_window`（配達時間窓）。成功すると 201 で `ord_` で始まるIDを返し、Ukifune のトピック `order.created.v2` に発行する。hb-dispatcher はこのイベントを受けて配車候補に加える。

```json
{
  "pickup": {"address": "東京都江東区新木場1-2-3", "lat": 35.6455, "lng": 139.8261},
  "dropoff": {"address": "千葉県船橋市浜町2-1-1"},
  "items": [{"sku": "BOX-M", "quantity": 3, "weight_g": 4500}],
  "delivery_window": {"from": "2024-11-06T00:00:00Z", "to": "2024-11-06T03:00:00Z"},
  "declared_value_sen": 1500000
}
```

## 注文ステータスと遷移
注文ステータスは次のとおり。許されない遷移を要求すると 409 と HB-1051 を返す。

| ステータス | 意味 | 次に遷移できる状態 |
|---|---|---|
| `pending` | 作成直後 | `dispatched`, `cancelled` |
| `dispatched` | 配車済み | `picked_up`, `cancelled` |
| `picked_up` | 集荷済み | `delivered`, `failed` |
| `delivered` | 配達完了 | （終端） |
| `failed` | 配達失敗 | `pending`（再配達） |
| `cancelled` | 取消 | （終端） |

`picked_up` からの取消はできない。v1 では `canceled`（l が1つ）という綴りだったので、v1 互換レイヤーが変換している。

## GET /v2/orders/{order_id} 注文取得
`order_id` は `ord_` 接頭辞付き ULID。存在しない、または他テナントの注文を指定した場合はどちらも 404 と HB-1033 を返す（存在を推測されないよう 403 は使わない）。`?expand=driver,vehicle` で割り当てられたドライバーと車両を埋め込める。`expand` に指定できるのは最大 3 種類まで。レスポンスの `updated_at` は UTC、管理画面ではこれを JST に変換して表示している。

## GET /v2/orders 注文一覧
クエリパラメーター：`status`（カンマ区切り複数可）、`created_after` / `created_before`（UTC）、`shipper_id`（社内呼び出しのみ）、`limit`、`cursor`。期間指定は最大 92 日まで。超えると HB-1011 を返す。検索は kura のリードレプリカを使うため、作成直後の注文が最大数秒表示されないことがある（レプリカ遅延が `KURA_REPLICA_MAX_LAG_MS`（既定 3000）を超えると、プライマリへ切り替える）。

## PATCH /v2/orders/{order_id} 注文更新
更新できるのは `pending` 状態の注文の `dropoff`、`delivery_window`、`items`、`note` のみ。`dispatched` 以降に変更したい場合は、一度 `cancel` して作り直す。楽観ロックのため `If-Match` ヘッダーに `etag`（レスポンスの `version` 値）を付ける。ずれていると 412 と HB-1054 を返す。HB-1051（ステータス遷移不正）と HB-1054（バージョン不一致）は番号が近いが意味が違うので注意。

## POST /v2/orders/{order_id}:cancel 注文取消
カスタムメソッド形式（コロン区切り）。本文に `reason_code`（`shipper_request` / `address_invalid` / `duplicate` / `other`）を指定する。`dispatched` 状態で取り消すと、hb-dispatcher に `order.cancelled.v1` が送られ、配車計画から外れる。ドライバーへの補償金（キャンセル料）は ledger が `cancel_fee_sen` として計上し、配車確定から 30 分以内の取消は無料。冪等キーは必須ではないが、付けた場合は 24 時間同じ結果を返す。

## POST /v2/orders:batch 一括作成
最大 500 件の注文をまとめて作る。ボディ上限は `HB_API_BATCH_MAX_BODY_BYTES`（5MiB）。処理は非同期で、202 と `job_id`（`job_` 接頭辞）を返す。結果は `GET /v2/jobs/{job_id}` で取得する。1件でもバリデーションに失敗すると、既定では全件を拒否する（`?partial=true` を付けると成功分だけ登録）。一括作成の冪等キーはバッチ全体に1つで、行ごとの冪等キーは `items[].client_ref` を使う。

## 注文イベントの Webhook
荷主は `order.status_changed` の Webhook を登録できる。署名は `X-Hb-Signature: t=<unix秒>,v1=<HMAC-SHA256>` 形式で、秘密鍵は管理画面で発行する。署名の `v1=` は API v1 とは無関係で、署名方式のバージョンである。配信に失敗すると 1分・5分・30分・2時間・6時間の間隔で最大 5 回再送する。タイムスタンプが 300 秒以上ずれた署名は受信側で拒否するよう案内している。
