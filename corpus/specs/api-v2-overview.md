# Hakobune API v2 概要と共通仕様

## v2 の位置づけ
hb-api は Hakobune の外部公開 REST API で、TypeScript と Fastify で実装されている。現行バージョンは v2 で、ベースURLは `https://api.hakobune.minamo-lt.jp/v2` である。v1（`/v1`）は 2024-03 に非推奨となり、新規連携先には発行しない。v1 の仕様は `api-v1-legacy.md` に残してあるが、そこに書かれている挙動を v2 の前提にしてはならない。v2 では金額の表現・ページネーション・エラー形式・冪等キーの扱いが v1 と異なる。社内のサービス間呼び出しも v2 を使う（`HB_API_INTERNAL_BASE_URL` で内部向けエンドポイント `http://hb-api.hakobune.svc:3100/v2` を指定する）。

## リクエストの共通ヘッダー
全リクエストで `Authorization: Bearer <token>` が必須である。書き込み系（POST/PATCH/DELETE）では冪等キー `X-Hb-Idempotency-Key` を付けることを強く推奨し、注文作成と請求書発行では必須とする。そのほか以下を受け付ける。

| ヘッダー | 必須 | 説明 |
|---|---|---|
| `X-Hb-Tenant` | 社内呼び出しのみ | 荷主ID（`shp_` 接頭辞）。外部はトークンから決まる |
| `X-Hb-Request-Id` | 任意 | 指定がなければ hb-api が ULID を採番し、レスポンスに返す |
| `Accept-Language` | 任意 | `ja` / `en`。エラーメッセージの言語。既定は `ja` |

`X-Request-Id`（ハイフン位置が違う旧名）は v1 互換のため読み取るが、v2 ではログに警告を出す。

## 金額と日時の表現
金額はすべて整数の「銭」単位（minor units）で表す。JSONでは `amount_sen` のように `_sen` 接尾辞のフィールド名を使い、値は整数。例えば 1,234円56銭 は `123456` となる。小数を含む値を送ると HB-1011（バリデーションエラー）で拒否する。内部でも float は禁止で、TypeScript では `bigint` か整数 `number`（`Number.isSafeInteger` で検査）を使う。日時は ISO 8601 の UTC（`2024-11-05T03:00:00Z`）で受け渡す。`+09:00` 付きの値も受け付けるが、保存時に UTC へ変換する。管理画面や CSV 出力では JST で表示する。v1 は金額を円単位の小数文字列で返していたため、移行時の取り違えが多い。

## ID の形式
リソースIDは接頭辞付きの ULID で、接頭辞とアンダースコアの後に 26 文字の Crockford Base32 が続く。

- `ord_` 注文 / `drv_` ドライバー / `shp_` 荷主 / `inv_` 請求書 / `veh_` 車両
- 社内専用：`dsp_`（配車計画）、`cs_`（運送会社出荷。Tsunagu）、`led_`（元帳エントリ）

パスパラメーターの接頭辞が種別と合わない場合（例：`/v2/orders/drv_01HZ...`）は HB-1088 を返す。接頭辞なしの素の ULID は v1 では受け付けていたが、v2 では受け付けない。

## エラーレスポンスの形式
v2 のエラーは RFC 9457（Problem Details）準拠の JSON を返す。

```json
{
  "type": "https://docs.hakobune.minamo-lt.jp/errors/HB-1024",
  "title": "Idempotency key reused with different payload",
  "status": 409,
  "code": "HB-1024",
  "detail": "同じ冪等キーで異なるリクエスト本文が送信されました",
  "request_id": "req_01J9Z4V8K2Q6M3T7XW5N1B0C9D"
}
```

`code` フィールドは必ず `HB-` で始まる。v1 は `{"error": {"code": 1024, "message": "..."}}` という数値コードの形式だったので、クライアントのエラーパーサーは別物になる。

## ページネーション
一覧系はカーソル方式。`?limit=` は 1〜200（既定 50）で、レスポンスの `next_cursor` を次の `?cursor=` に渡す。カーソルは不透明な文字列で、有効期限は発行から 15 分（`HB_API_CURSOR_TTL_SEC=900`）。期限切れや改ざんされたカーソルは HB-1060 を返す。v1 の `?page=&per_page=` によるオフセット方式は v2 にはない。並び順は既定で `created_at` 降順、`?order=asc` で昇順にできる。

## タイムアウトとボディサイズ
hb-api はリクエスト全体のタイムアウトを `HB_API_REQUEST_TIMEOUT_MS`（既定 15000）で打ち切り、504 と HB-1099 を返す。リクエストボディの上限は `HB_API_MAX_BODY_BYTES`（既定 1048576 = 1MiB）で、超えると 413 と HB-1077 を返す。一括登録 API（`POST /v2/orders:batch`）だけは `HB_API_BATCH_MAX_BODY_BYTES`（既定 5242880）が適用される。名前が似ているので設定時に取り違えないこと。

## バージョニングと互換性ポリシー
v2 の中では後方互換を壊さない。フィールドの追加は予告なく行うため、クライアントは未知フィールドを無視すること。破壊的変更は v3 として出す。個別の挙動変更は `Hb-Api-Revision` ヘッダー（例：`2024-10-01`）で指定でき、未指定時はトークン発行時点のリビジョンに固定される。2024-10-01 リビジョンから、請求書の `tax_sen` の計算が銀行丸めになった（ledger 側の変更に合わせたもの）。
