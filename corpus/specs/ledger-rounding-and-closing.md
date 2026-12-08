# hb-ledger：端数処理と請求締め

## hb-ledger の役割
hb-ledger は Go で書かれた請求・精算サービスで、運賃の計算、元帳への計上、月次（または半月）の請求締め、運送会社への支払い精算を担う。HTTP サーバーはポート 8300、Ukifune の購読グループは `cg.hb-ledger`。DB アクセスは sqlc で生成したコード（`internal/db/queries.sql.go`）を使う。金額は `type Sen int64` で表し、`float64` への変換は `internal/money` パッケージ以外では禁止（`golangci-lint` のカスタムルール `nofloatmoney` で検出）。

## 金額の内部表現
- 運賃・請求額・税額は `Sen`（int64、銭）。
- 明細の按分計算では精度を保つため `MilliSen`（int64、1/1000 銭）を使い、請求書単位で最後に `Sen` へ丸める。
- 税率は `RateBP`（ベーシスポイント、10% = 1000）で表す。
- 割り算は `money.DivRound(numerator, denominator, mode)` だけを使い、`/` 演算子を金額に使わない。

外部 API へは `_sen` の整数で返す。v1 互換の円小数文字列は hb-api 側で作っており、ledger は関与しない。

## 端数処理の変更（2024-10）
2024-10 から端数処理を「切り捨て（truncate）」から「銀行丸め（bankers、偶数丸め）」に変更した。対象は消費税額と按分の最終丸め。適用は締め期間の開始日で判定し、`period` が `2024-10` 以降の請求書が銀行丸めになる。2024-09 以前の期間を再締め・再計算しても切り捨てのままである。

| 設定キー | 値 | 説明 |
|---|---|---|
| `LEDGER_ROUNDING_MODE` | `bankers` | 既定の丸め方式 |
| `LEDGER_ROUNDING_EFFECTIVE_FROM` | `2024-10` | この期間から既定の方式を適用 |
| `LEDGER_LEGACY_ROUNDING_MODE` | `truncate` | それより前の期間に使う方式 |

切替時は Hata フラグ `ledger.rounding.bankers` で荷主ごとに段階適用し、2024-11 に全荷主へ適用し終えた。現在フラグは常に ON で、削除予定。

## 銀行丸めの具体例
銀行丸めは、ちょうど 0.5 のときだけ偶数側に丸める。それ以外は四捨五入と同じ。

| 丸め前（銭） | 切り捨て | 銀行丸め |
|---|---|---|
| 1234.5 | 1234 | 1234 |
| 1235.5 | 1235 | 1236 |
| 1235.7 | 1235 | 1236 |
| 1235.2 | 1235 | 1235 |

`money.DivRound` の実装では、余りの2倍と除数を比較し、等しい場合は商の偶奇で決める。請求書の `rounding_mode` と期間から期待される方式が食い違うと HB-3018（rounding mode mismatch）を出して締めを止める。

## 請求締めの流れ
1. 締め日の翌日 01:00 JST（16:00 UTC）に CronJob `ledger-closing` が起動する。
2. 対象荷主の `closing_periods` を `closing` にし、締めロックを取る。
3. 期間内の元帳エントリを集計し、運賃表で再計算した額と突き合わせる（差があれば HB-3033）。
4. 請求書を `draft` で作り、税額を丸める。
5. 経理承認後（または自動承認の荷主はそのまま）`issued` にし、`ledger.invoice.issued.v1` を発行する。
6. `closing_periods` を `closed` にする。

締め日は荷主設定の `closing_day`（1〜28 または `eom`）。`eom` は月末日。

## 締めロック
締めロックは PostgreSQL のアドバイザリーロック（キーは荷主IDと期間のハッシュ）で取る。保持の上限は `LEDGER_CLOSE_LOCK_TTL_SEC`（既定 900）。ロックを取れないと HB-3012 を出し、5 分後に再試行する（最大 6 回、`LEDGER_CLOSE_LOCK_RETRIES=6`）。締め中に hb-api から請求書の再発行が来た場合は HB-1047 を返す。ロックが残ったままになったら、`ledgerctl closing unlock --shipper shp_... --period 2024-10` で解除する（SRE の承認が必要）。

## 締め後の訂正（赤伝）
`closed` の期間には書き込めない（HB-3010）。訂正は次の期間に「赤伝」（取消エントリ）と「黒伝」（正しいエントリ）を起票する。`ledgerctl adjust --shipper shp_... --ref inv_... --amount-sen -12000 --reason "運賃表誤り"` のように行う。負の請求額になる場合（返金が請求を上回る）は HB-3040 で止まり、経理の手動承認（`--allow-negative`）が必要。

## 月末の凍結期間
毎月の最終 2 営業日と翌月第 1 営業日は「締め凍結期間」で、hb-ledger のデプロイと ledger スキーマのマイグレーションを禁止する。Hata の `ledger.*` フラグの変更も禁止。緊急修正は経理部長と SRE リーダーの両方の承認で例外とする。凍結期間はデプロイツール `hbctl` が `freeze-calendar.yaml` を見て自動でブロックする。
