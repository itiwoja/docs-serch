# ロギング規約

## 基本方針
全サービスは構造化ログ（1 行 1 JSON）を標準出力に書く。収集は Fluent Bit で、Loki に送る。保持期間は本番 30 日、ステージング 7 日。監査が必要な ledger のログは別に S3 互換ストレージへ 7 年保管する。開発環境では `LOG_FORMAT=pretty` で人間向けの1行表示にできるが、本番では `json` 固定。ログの時刻はすべて UTC（末尾 `Z`）で、JST に変換するのは Grafana の表示時だけ。

## 必須フィールド
| フィールド | 例 | 説明 |
|---|---|---|
| `ts` | `2024-11-05T03:12:45.123Z` | UTC、ミリ秒まで |
| `level` | `info` | 下記のレベル |
| `svc` | `hb-api` | サービス名 |
| `trace_id` | 32桁16進 | OpenTelemetry のトレースID |
| `span_id` | 16桁16進 | スパンID |
| `msg` | 文字列 | 英語の短い説明 |
| `code` | `HB-1024` | エラー時のみ。HB-xxxx |
| `tenant` | `shp_...` | 荷主が特定できる場合 |

フィールド名はスネークケース。`traceId` や `service` のような別名を使うと Loki のラベル抽出から漏れる。

## ログレベル
- `debug`：開発用。本番では出さない（`LOG_LEVEL=info`）。
- `info`：正常な業務イベント（注文作成、締め完了など）。
- `warn`：自動で回復した異常、リトライ、非推奨 API の呼び出し。
- `error`：リクエストやメッセージの処理が失敗した。`code` 必須。
- `fatal`：プロセスが継続できない。起動時の設定不備やマイグレーション未適用（HB-6004）。

リトライして最終的に成功した場合、途中の失敗は `warn` にする。`error` にするとアラートが鳴りすぎる。

## メッセージの言語
`msg` は英語で書く。利用者向けのエラーメッセージ（Problem Details の `detail`）は日本語が既定だが、これはログの `msg` には入れず、必要なら `detail` フィールドに入れる。古いコード（特に Tsunagu と hb-dispatcher の一部）は `msg` に日本語を書いているものが残っており、移行中である。検索するときは日英両方で探すこと。

## 個人情報のマスキング
ドライバーの電話番号、荷受人の氏名・住所・電話番号はログに出さない。ロガーのリダクター（TS は `pino` の `redact`、Python は `structlog` のプロセッサ `mask_pii`、Go は `slog` の `ReplaceAttr`）が、`phone`、`recipient_name`、`address` などのキーを `[REDACTED]` に置き換える。運送会社 API の生レスポンスを丸ごとログに出すのは禁止で、Tsunagu では `raw_status` と HTTP ステータスだけを出す。

## スタックトレース
`error` 以上ではスタックトレースを `stack` フィールドに入れる。JSON の1行に収めるため改行は `\n` にエスケープされる。ただし、プロセスのクラッシュ時にランタイムが直接書くもの（Go の `panic`、Python の未捕捉例外、Node の `uncaughtException`）は複数行のプレーンテキストで出る。Fluent Bit の multiline パーサーで1つのレコードにまとめている。

## 各言語のロガー
- hb-api / Tsunagu：`pino`（Fastify 標準）。`req.log` を使えば `trace_id` が自動で付く。
- hb-dispatcher：`structlog`。`bind_contextvars(trace_id=...)` を Ukifune の受信時に呼ぶ。
- hb-ledger：Go 標準の `log/slog`（JSON ハンドラー）。`ctx` から `trace_id` を取る `logx.From(ctx)` を使う。

ログ行の形式は言語で少し違い、Go の slog はレベルを `"level":"ERROR"`（大文字）で出す。Loki のクエリでは大文字小文字を区別しない `|~ "(?i)error"` を使う。

## サンプリングと量の制限
同じ `code` の `error` が 1 Pod で毎秒 50 件を超えると、それ以降はその秒の間 1/10 にサンプリングし、`sampled=true` を付ける（`LOG_ERROR_SAMPLING_THRESHOLD=50`）。`info` のアクセスログは 2xx のみ 10% サンプリング（`LOG_ACCESS_SAMPLE_RATE=0.1`）。ヘルスチェック（`/healthz`、`/readyz`）のアクセスログは出さない。障害調査で全件が必要なときは、Hata の `ops` フラグではなく環境変数で一時的に変える（再起動が必要）。
