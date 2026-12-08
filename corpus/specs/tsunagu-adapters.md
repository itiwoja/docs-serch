# Tsunagu：運送会社アダプター

## Tsunagu の概要
Tsunagu（デプロイ名 `hb-gateway`）は、提携する運送会社の API と Hakobune をつなぐ Node.js（TypeScript）のサービスである。ポート 3400。`dispatch.assigned.v1` を購読し、外部の運送会社に委託する注文を各社の API に登録する。配送状況は運送会社からの Webhook またはポーリングで受け取り、`carrier.status_updated.v1` として発行する。運送会社ごとの差異は「アダプター」（`src/adapters/<carrier>/`）に閉じ込め、共通インターフェース `CarrierAdapter` を実装する。

```ts
interface CarrierAdapter {
  readonly carrier: 'yamaneko' | 'saikai' | 'hokushin';
  createShipment(input: ShipmentInput): Promise<CarrierShipmentRef>;
  cancelShipment(ref: CarrierShipmentRef): Promise<void>;
  fetchStatus(ref: CarrierShipmentRef): Promise<CarrierStatus>;
  mapStatus(raw: string): ShipmentStatus;
}
```

## ヤマネコ便アダプター（yamaneko）
ヤマネコ便は REST/JSON の API を持つ。認証は OAuth2 のクライアント認証で、トークンの有効期限は 30 分。伝票番号は 12 桁で、事前に 1 万件単位で払い出しを受けた番号を `tsunagu.tracking_no_pool` から使う。在庫が 500 件を切ると自動で追加払い出しを要求するが、払い出し API が失敗し続けて在庫がゼロになると HB-4012（tracking number pool exhausted）になる。配送状況は Webhook で届き、署名ヘッダーは `X-Yamaneko-Signature`。重複防止には `client_ref` に `cs_` ID を入れる。

## 西海運輸アダプター（saikai）
西海運輸は SOAP 1.1 の XML API で、文字コードは Shift_JIS。リクエストは `iconv-lite` で Shift_JIS に変換してから送る。JIS 第3・第4水準の文字（例：「𠮷」）や機種依存文字が住所に含まれると変換に失敗し、HB-4050 を出す。その場合は `src/adapters/saikai/charmap.ts` の置換表で代替文字にするか、荷主に住所の修正を依頼する。SOAP Fault が返ると HB-4019 で、`faultcode` が `Server.Busy` のときだけ再送する。配送状況は Webhook がないため、15 分ごとにポーリングする（`TSUNAGU_SAIKAI_POLL_SEC=900`）。

## 北辰カーゴアダプター（hokushin）
北辰カーゴは API を持たず、SFTP での CSV ファイル交換で連携する。出荷登録は 30 分ごとにバッチで CSV を作り、`/inbox/minamo/` にアップロードする。ファイル名は `MNM_<YYYYMMDDHHmm>_<連番>.csv`（時刻は JST）。状況は北辰側が 1 時間ごとに置く `/outbox/status_*.csv` を取り込む。CSV の列数が仕様（23列）と違う行は HB-4040 ではなく HB-4046（CSV format error）として、その行だけスキップする。

## タイムアウトと再送
| 設定キー | 既定値 | 説明 |
|---|---|---|
| `TSUNAGU_CARRIER_TIMEOUT_MS` | 8000 | 運送会社 API 1 回の待ち時間 |
| `TSUNAGU_RETRY_MAX` | 4 | 運送会社 API 呼び出しの再送回数 |
| `TSUNAGU_RETRY_BASE_MS` | 500 | 指数バックオフの基準 |
| `TSUNAGU_SAIKAI_TIMEOUT_MS` | 20000 | 西海運輸だけの上書き（SOAP が遅いため） |

タイムアウトは HB-4004。`TSUNAGU_RETRY_MAX` は HTTP 呼び出しのリトライで、Ukifune の再配信（`UKIFUNE_MAX_DELIVERIES`）とは別に効く。最悪の場合 4 × 5 回呼ばれるので、運送会社側の重複チェックが必須になっている。

## サーキットブレーカー
運送会社ごとにサーキットブレーカー（`opossum`）を持つ。直近 60 秒の失敗が `TSUNAGU_CB_FAILURE_THRESHOLD`（既定 10 件）を超えると open になり、`TSUNAGU_CB_OPEN_SEC`（既定 60 秒）の間は呼び出さずに HB-4044（circuit open）を返す。その後 half-open で 1 件だけ試す。open の間に届いた `dispatch.assigned.v1` は `RetryableError` として nack され、Ukifune の再送に回る。長時間 open が続くと 5 回で DLQ に入るので、運送会社の障害が長引くときはフラグ `tsunagu.carrier.yamaneko.paused` などでアダプターを一時停止する（停止中は ack せずに読み取りもしない）。

## ステータスのマッピング
運送会社ごとの元のステータスを Hakobune の `picked_up` / `in_transit` / `delivered` / `failed` / `returned` に変換する。

| 運送会社 | 元の値 | Hakobune |
|---|---|---|
| yamaneko | `PICKUP_DONE` | picked_up |
| yamaneko | `ABSENT_RETURN` | failed |
| saikai | `集荷済` | picked_up |
| saikai | `持戻` | failed |
| hokushin | `20` | in_transit |
| hokushin | `90` | returned |

表にない値は HB-4040（unknown carrier status）を出し、`raw_status` に元の値を保存して `in_transit` 扱いにする。

## Webhook の受信と署名検証
ヤマネコ便の Webhook は `POST /hooks/yamaneko` で受け取る。`X-Yamaneko-Signature` は本文の HMAC-SHA256 を Base64 にしたもの。検証に失敗すると 401 と HB-4022 を返す。鍵のローテーション中は新旧2つの鍵で検証する（`TSUNAGU_YAMANEKO_WEBHOOK_SECRET` と `TSUNAGU_YAMANEKO_WEBHOOK_SECRET_PREV`）。本文をパースしてから再シリアライズして検証すると失敗するので、生の本文（`rawBody`）で検証すること。Fastify ではなく Express を使っているのは、この生本文の扱いのため（歴史的経緯）。

## 運送会社側のレート制限
ヤマネコ便は 1 秒 20 リクエスト、西海運輸は 1 秒 5 リクエストの制限がある。超えると HB-4031。Tsunagu 側で運送会社ごとにトークンバケットを持ち（`TSUNAGU_YAMANEKO_RPS=18`、`TSUNAGU_SAIKAI_RPS=4`）、制限の少し手前で抑える。複数 Pod で共有するため、バケットは `redis-ratelimit` に置く。
