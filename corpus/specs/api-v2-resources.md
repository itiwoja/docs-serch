# API v2 リファレンス：ドライバー・車両・荷主・請求書

## GET /v2/drivers ドライバー一覧
提携ドライバーを一覧する。ドライバーIDは `drv_` 接頭辞。`?available_at=`（UTC）を付けると、その時刻に勤務可能なドライバーだけを返す。勤務可否は hb-dispatcher が持つ勤務表から計算しており、改善基準告示に合わせた拘束時間の上限（1日13時間、`DISPATCHER_MAX_SHIFT_MINUTES=780`）を超えるドライバーは除外される。個人情報保護のため、電話番号は `phone_masked`（下4桁以外を `*` にした値）でしか返さない。完全な番号の参照には `drivers:pii` スコープが必要。

## POST /v2/drivers ドライバー登録
必須フィールドは `name`、`license_class`（`ordinary` / `semi_medium` / `medium` / `large`）、`home_depot_id`。免許区分が車両の要件を満たさない場合、配車時に hb-dispatcher が HB-2017 を出してそのドライバーを候補から外す。登録時には検査しない点に注意。同じ `external_ref` のドライバーを二重登録すると 409 と HB-1036 を返す。

## 車両 API（/v2/vehicles）
車両IDは `veh_` 接頭辞。主な属性は `capacity_kg`（最大積載量。整数のkg）、`capacity_m3_milli`（容積を 1/1000 m³ 単位の整数で表す）、`required_license_class`、`refrigerated`（冷蔵の有無）。容積を小数で送ると HB-1011 になる。`PATCH /v2/vehicles/{vehicle_id}` で `status` を `maintenance` にすると、次回の最適化から外れる。実行中の配車計画からは自動で外れないので、手動で再配車（`POST /v2/dispatch-plans/{id}:replan`）すること。

## 荷主 API（/v2/shippers）
荷主（`shp_`）は Hakobune のテナント単位でもある。外部トークンで参照できるのは自分の荷主情報だけで、`GET /v2/shippers/me` を使う。社内の管理トークン（`admin:*` スコープ）では全荷主を参照できる。荷主ごとの設定 `billing_cycle`（`monthly` / `semimonthly`）と `closing_day`（1〜28 または `eom`）は ledger の締め処理に使われる。`closing_day` に 29〜31 を指定すると HB-1011 になる。

## 請求書 API（/v2/invoices）
請求書（`inv_`）は hb-ledger が締め処理で発行し、hb-api は参照と PDF 取得だけを提供する。`GET /v2/invoices/{invoice_id}` は `subtotal_sen`、`tax_sen`、`total_sen`、`rounding_mode` を返す。`rounding_mode` は 2024-10 以降に締めた請求書では `bankers`、それより前は `truncate`。過去の請求書を再計算しても丸め方は変わらない。PDF は `GET /v2/invoices/{invoice_id}/pdf` で、署名付きURLへ 302 リダイレクトする（URL の有効期限は 10 分）。

## 請求書の再発行（POST /v2/invoices/{invoice_id}:reissue）
宛名や住所の誤りを直すための再発行。金額は変更できない。金額を直す場合は ledger で赤伝（取消エントリ）を起票して、次の締めで調整する。再発行すると新しい `inv_` ID が採番され、元の請求書は `superseded_by` に新IDを持つ。冪等キーは必須。締め処理中（ledger の締めロック保持中）に呼ぶと 423 と HB-1047 を返すので、時間をおいて再試行する。

## 配車計画 API（/v2/dispatch-plans）
配車計画（`dsp_`）は hb-dispatcher が作る。`GET /v2/dispatch-plans?date=2024-11-06` で日付（JST の日付）ごとの計画を取得できる。日付パラメーターだけは JST で解釈する例外なので注意（UTC と解釈すると前日分が混ざる）。`POST /v2/dispatch-plans/{plan_id}:replan` は再最適化を非同期で要求し、202 を返す。同じ計画に対して再最適化が実行中の場合は 409 と HB-1042 ではなく HB-1058（replan in progress）を返す。

## スコープ一覧
| スコープ | 対象 |
|---|---|
| `orders:read` / `orders:write` | 注文 |
| `drivers:read` / `drivers:write` / `drivers:pii` | ドライバー |
| `vehicles:read` / `vehicles:write` | 車両 |
| `invoices:read` | 請求書（書き込みスコープはない） |
| `dispatch:read` / `dispatch:write` | 配車計画 |
| `admin:*` | 社内管理用。外部には発行しない |

スコープが足りない場合は 403 と HB-1007 を返す。
