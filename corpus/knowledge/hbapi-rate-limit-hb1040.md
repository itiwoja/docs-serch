---
title: 荷主のバッチが HB-1040 (429 Too Many Requests) を食らう
tags: [hb-api, レート制限, HB-1040, 荷主サポート]
date: 2024-09-05
author: 高瀬 美咲
---
## 症状
荷主「株式会社コトブキ食品」の夜間バッチが 0:00 JST に一斉に注文登録し、半分近くが 429。

```
HTTP/1.1 429 Too Many Requests
Retry-After: 23
X-RateLimit-Limit: 600
X-RateLimit-Remaining: 0
X-RateLimit-Reset: 1725548423
{"error":{"code":"HB-1040","message":"Rate limit exceeded for API key"}}
```

## 原因
hb-api のレート制限は **API キーごとに 600 req/min**（固定ウィンドウ、毎分 0 秒リセット）。荷主のバッチは 4,000 件を並列 50 で投げていた。

`X-RateLimit-Reset` は Unix 秒（UTC）。荷主側がこれを「残り秒数」と解釈して 17 億秒待とうとしてハングしていた、というおまけ付き。残り秒数が欲しい場合は `Retry-After` を見る。

## 解決（荷主への案内）
1. 一括注文 API `POST /v2/orders:bulk`（1 リクエスト最大 1,000 件、1 リクエストで 1 カウント）を使う。
2. 単発 API を使う場合、429 のときは `Retry-After` 秒待ってから、**同じ X-Hb-Idempotency-Key で** 再送。
3. どうしても枠が足りない場合は営業経由で上限引き上げ（プラン依存、最大 3,000 req/min）。

## 社内メモ
- 1040 番台はすべてレート系：HB-1040（API キー単位）、HB-1041（IP 単位、未認証リクエスト向け 60 req/min）。
- HB-1004（v1 非推奨の警告）と見間違える人が多い。1004 は 200 で返る。
- Tsunagu が運送会社から受ける 429 は HB-4012（北斗）など 4xxx。
