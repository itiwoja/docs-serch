---
title: ヤマネコ便の集荷依頼 API がタイムアウトする（夜間 22 時台）
tags: [Tsunagu, hb-gateway, ヤマネコ便, タイムアウト, 運送会社API]
date: 2024-03-27
author: 長谷部 健
---
## 症状
毎日 22:00〜22:40 JST くらいに、ヤマネコ便への集荷依頼がタイムアウトで失敗する。

```
{"level":"error","svc":"tsunagu","carrier":"yamaneko","op":"pickup.create","code":"HB-4010","msg":"carrier request timed out after 15000ms","orderId":"ord_01HT0S..."}
```

1 日 200〜300 件。翌朝のリトライで大半は通る。

## 原因
ヤマネコ便側が 22:00 JST から翌日分の集荷枠の確定バッチを回していて、その間 `/v3/pickups` の応答が 20〜25 秒かかる（ヤマネコ便の担当 柏木さんに確認済み。公開ドキュメントには書いてない）。Tsunagu のデフォルト timeout 15 秒では足りない。

なお、エラーではなくレスポンスは最終的に返る＝ヤマネコ便側では集荷依頼が **登録されている**。こちらがタイムアウトして再送すると二重集荷依頼になる。

## 解決
1. `pickup.create` だけ timeout を 30 秒に：
```yaml
# tsunagu/config/carriers/yamaneko.yaml
timeouts:
  default: 15000
  pickup.create: 30000
```
2. 再送前に `GET /v3/pickups?clientRef={ord_id}` で既に登録されていないか確認する（ヤマネコ便は `clientRef` で検索できる）。
3. ヤマネコ便への `clientRef` には必ず ord_ の ID をそのまま入れる。

## 補足
【2024-05 追記】同じ HB-4010 でも、日中にバラバラ出るやつは keep-alive の問題だった（大槻さんのナレッジ）。時間帯で見分ける。
