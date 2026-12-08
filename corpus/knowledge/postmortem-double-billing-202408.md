---
title: 【ポストモーテム】2024-08 二重請求インシデント（冪等キー付け替え + Ukifune 再配信）
tags: [hb-ledger, hb-api, Ukifune, Tsunagu, ポストモーテム, 冪等キー, 二重請求]
date: 2024-08-23
author: 佐伯 遼
---
## 概要
- 期間：2024-08-19 〜 2024-08-21（発覚は 8/21 の荷主からの問い合わせ）
- 影響：荷主 4 社、注文 212 件の運賃が請求下書きに 2 重計上。確定前に発見し、外部への誤請求は無し。

## 症状（何が起きたか）
1. ヤマネコ便の応答遅延で Tsunagu → hb-api の集荷結果書き戻し（`POST /v2/shipments/{id}/charges`）が HB-1013 を受けた。
2. Tsunagu のリトライ実装が、HB-1013 を「失敗」と扱い、**新しい冪等キーを生成して**再送していた。→ hb-api では別リクエストとして運賃明細が 2 件作られた。
3. さらに、hb-api が `uf:charge.created` を 2 回 publish → ledger が両方を請求明細に計上。

ログ（抜粋）：
```
08:12:03.114Z hb-api POST /v2/shipments/shm_01J5HZ.../charges idem=tg-7f3a... -> 409 HB-1013
08:12:03.640Z hb-api POST /v2/shipments/shm_01J5HZ.../charges idem=tg-91c2... -> 201 chg_01J5K...
08:12:05.002Z hb-api (first request completed) -> 201 chg_01J5J...
```

※ `shm_` は配送（shipment）、`shp_` は荷主（shipper）。ログを読むときに取り違えやすいので注意。

## 原因
- 直接原因：Tsunagu のリトライで冪等キーを作り直していたこと。
- 根本原因：運賃明細に業務上の一意制約（shipment × 運賃種別）が無かった。冪等キーは 24 時間の通信リトライ対策でしかない。

## 解決（対応）
- 重複明細 212 件を ledger の下書きから削除（`ledgerctl invoice rebuild`）。
- Tsunagu：冪等キーはジョブ作成時に 1 回だけ生成し、リトライでは使い回す。
- hb-api：`charges` に `UNIQUE (shipment_id, charge_type, carrier_ref)`。重複時は 409 HB-1032（duplicate charge）。externalRef 重複の HB-1031 とは別コード。
- ledger：`uf:charge.created` のハンドラで chg_ ID による重複排除。

## 再発防止（学び）
冪等キー・externalRef・DB の一意制約の 3 層で守る。どれか 1 つに頼らない。
