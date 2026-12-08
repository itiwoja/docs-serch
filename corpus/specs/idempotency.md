# 冪等性（Idempotency）

## 冪等キーの基本
書き込み系APIでは `X-Hb-Idempotency-Key` ヘッダーで冪等キーを受け取る。キーは 8〜128 文字の英数字・ハイフン・アンダースコアで、クライアントが UUID か ULID を生成して付ける。同じキーのリクエストは 24 時間（`HB_API_IDEMPOTENCY_TTL_SEC=86400`）同じレスポンスを返す。注文作成（`POST /v2/orders`）と請求書の再発行（`:reissue`）では必須で、ほかの書き込みAPIでは任意。キーは荷主ごとに独立しており、別の荷主が同じ文字列を使っても衝突しない。

## 保存の仕組み
冪等キーは PostgreSQL の `idempotency_keys` テーブルに保存する。主キーは `(shipper_id, idem_key)`。リクエスト本文の SHA-256 を `request_hash` に、レスポンスのステータスと本文を `response_status` / `response_body` に持つ。状態は `in_flight` → `completed` の2つ。期限切れの行は `hb-api-janitor`（CronJob。毎時 15 分に実行）が削除する。

```sql
CREATE TABLE idempotency_keys (
  shipper_id    text        NOT NULL,
  idem_key      text        NOT NULL,
  request_hash  bytea       NOT NULL,
  state         text        NOT NULL,  -- in_flight | completed
  response_status int,
  response_body jsonb,
  locked_until  timestamptz,
  expires_at    timestamptz NOT NULL,
  PRIMARY KEY (shipper_id, idem_key)
);
```

## HB-1024：本文の異なる再送
同じ冪等キーで、本文のハッシュが保存済みのものと違うリクエストが来た場合、409 と HB-1024（`Idempotency key reused with different payload`）を返す。よくある原因は、クライアントが再送のたびに `requested_at` などのタイムスタンプを本文に入れ直していること。ハッシュは JSON をキー順に正規化してから計算するので、キーの順序や空白の違いは影響しない。数値の `1500` と `1500.0` は別物として扱う（金額に小数を入れること自体が HB-1011 で弾かれる）。

## HB-1042：処理中の重複
同じキーの最初のリクエストがまだ処理中（`state = in_flight`）のうちに2回目が来た場合、409 と HB-1042（`Request with this idempotency key is in progress`）を返し、`Retry-After: 2` を付ける。HB-1024 と番号の並びが逆なので取り違えやすい。HB-1042 は待てば解消し、HB-1024 は待っても解消しない（キーを変えるか本文を揃える）。`in_flight` のロックは `locked_until`（開始から 30 秒、`HB_API_IDEMPOTENCY_LOCK_SEC=30`）を過ぎると無効になり、次のリクエストが処理を引き継ぐ。

## 失敗レスポンスの保存ルール
2xx と 4xx（409・429 を除く）は保存して再送時に同じ結果を返す。5xx・409・429 は保存せず、行を削除して再実行できるようにする。つまり HB-1099（内部エラー）で失敗したリクエストを同じキーで再送すると、もう一度実行される。v1 時代は 5xx も保存していたため、一時的な障害で注文が作れなくなる問題があった。

## サービス間の冪等性
社内のイベント処理では HTTP ヘッダーではなく、Ukifune メッセージの `idem_key` 属性を使う。hb-ledger は `ledger_entries.source_event_id` に一意制約を付けて二重計上を防ぐ。Tsunagu は運送会社への出荷登録で、`cs_` ID をそのまま運送会社側の顧客参照番号として送り、運送会社側の重複チェックに頼る（ヤマネコ便は `client_ref`、西海運輸は `KyakuRef` 要素）。

## kura からの利用
hb-api 内では `withIdempotency()` ミドルウェアが kura のトランザクション内で冪等キーを扱う。ハンドラーは業務処理だけを書けばよい。

```ts
app.post('/v2/orders', { preHandler: withIdempotency({ required: true }) }, async (req) => {
  return createOrder(req.kuraTx, req.body);
});
```

`withIdempotency` の `required` を付け忘れると、キーなしのリクエストが素通りする。レビュー時に確認すること。

## 運用上の注意
冪等キーテーブルが肥大化すると挿入が遅くなり、HB-1042 が増える（ロック待ちの間に再送が来るため）。`idempotency_keys` の行数が 5,000 万を超えたらアラートが出る。janitor が止まっていないか、まず CronJob の最終成功時刻を確認する。キーの保持期間を短くする変更は、荷主との契約（24 時間保証）に関わるため不可。
