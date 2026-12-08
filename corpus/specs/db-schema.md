# DBスキーマ（主要テーブル）

## 全体方針
Hakobune の業務データは PostgreSQL 15 のクラスター `hb-pg-main` に置く。スキーマはサービスごとに分ける：`api`（hb-api）、`dispatch`（hb-dispatcher）、`ledger`（hb-ledger）、`tsunagu`（Tsunagu）。他サービスのスキーマを直接 JOIN するのは禁止で、データが必要なら API か Ukifune のイベントで受け取る。例外は読み取り専用の分析レプリカ `hb-pg-analytics` で、ここでは全スキーマを横断して参照できる。主キーはすべて接頭辞付き ULID の `text` 型。日時は `timestamptz` で UTC。

## api.orders
| 列 | 型 | 説明 |
|---|---|---|
| `id` | text | `ord_` ULID |
| `shipper_id` | text | `shp_` ULID |
| `status` | text | pending / dispatched / picked_up / delivered / failed / cancelled |
| `pickup` / `dropoff` | jsonb | 住所と座標 |
| `window_from` / `window_to` | timestamptz | 配達時間窓（UTC） |
| `declared_value_sen` | bigint | 申告価格（銭） |
| `version` | int | 楽観ロック |
| `created_at` / `updated_at` / `deleted_at` | timestamptz | |

インデックスは `(shipper_id, created_at DESC)` と `(status, window_from)`。`status` に CHECK 制約があり、v1 の綴り `canceled` は入らない。

## api.order_items と api.outbox_events
`order_items` は `order_id`、`sku`、`quantity`（int）、`weight_g`（int）を持つ。重さはグラムの整数で、kg の小数は使わない。`outbox_events` は Ukifune への発行待ちのイベントで、`id`（`evt_`）、`topic`、`payload`（jsonb）、`published_at`（未発行は NULL）を持つ。`uf-relay` が `published_at IS NULL` の行を `FOR UPDATE SKIP LOCKED` で 100 件ずつ取り出して発行する。発行済みの行は 7 日後に削除する。

## dispatch スキーマ
`dispatch.plans`（`dsp_`）は配送日（JST の日付、`service_date date`）とデポごとに1件。`dispatch.assignments` は `plan_id`、`order_id`、`driver_id`、`vehicle_id`、`stop_seq`（訪問順）、`eta`（UTC）を持つ。`dispatch.driver_shifts` は勤務表で、`shift_start` / `shift_end` と `break_minutes`。`dispatch.processed_events` は Ukifune の重複処理防止用で、`event_id` に主キーがある。`dispatch.plans.solver_status` は `optimal` / `feasible` / `timeout` / `infeasible` のいずれか。

## ledger スキーマ
`ledger.ledger_entries`（`led_`）は複式の元帳エントリで、`account`、`debit_sen` / `credit_sen`（bigint、どちらか片方だけ正）、`source_event_id`（一意）、`period`（`YYYY-MM`）を持つ。`ledger.invoices`（`inv_`）は `shipper_id`、`period`、`subtotal_sen`、`tax_sen`、`total_sen`、`rounding_mode`（`truncate` / `bankers`）、`status`（draft / issued / superseded / void）。`ledger.invoice_lines` は明細で、明細ごとの金額は丸め前の値を `amount_milli_sen`（1/1000 銭）で持ち、税の丸めは請求書単位で1回だけ行う。

## ledger.closing_periods と tariffs
`closing_periods` は荷主ごと・期間ごとの締め状態（`open` / `closing` / `closed`）を持つ。`closed` の期間に元帳エントリを書こうとすると、DB トリガー `trg_reject_closed_period` が例外を投げ、hb-ledger は HB-3010 にする。`tariffs` は運賃表で、`shipper_id`、`zone_from`、`zone_to`、`weight_band`、`price_sen`、`valid_from` / `valid_to` を持つ。該当する運賃が見つからないと HB-3045。

## tsunagu スキーマ
`tsunagu.carrier_shipments`（`cs_`）は運送会社への出荷登録で、`carrier`（`yamaneko` / `saikai` / `hokushin`）、`order_id`、`carrier_tracking_no`、`status`、`raw_status`（運送会社の元のステータス文字列）、`last_polled_at` を持つ。`tsunagu.carrier_credentials` は運送会社ごとの認証情報への参照（Vault のパス）だけを持ち、秘密そのものは DB に置かない。`tsunagu.tracking_no_pool` はヤマネコ便から事前払い出しを受けた伝票番号の在庫。

## 保持期間とパーティション
`ledger.ledger_entries` と `api.orders` は月単位のパーティション（`pg_partman`）。注文は 7 年、元帳は 10 年保持（電子帳簿保存法対応）。`api.idempotency_keys` は 24 時間 + janitor の間隔。`tsunagu.carrier_shipments` の `raw_payload` 列は 90 日後に NULL にする（個人情報を含むため）。パーティションの事前作成は毎月 20 日に 3 か月先まで行い、失敗すると月初に挿入エラー（`no partition of relation found`）になる。
