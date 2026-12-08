---
title: v2 に切り替えたら全部 401 / HB-1001（認証ヘッダの形式が v1 と違う）
tags: [hb-api, 認証, API v2, HB-1001, 荷主サポート]
date: 2024-03-29
author: 野口 浩二
---
## 症状
荷主のシステム担当から「v2 の URL に変えただけで、全部 401 になる。API キーは管理画面で再発行もした」。

```
HTTP/1.1 401 Unauthorized
WWW-Authenticate: Bearer realm="hakobune", error="invalid_request"
{"error":{"code":"HB-1001","message":"Missing or malformed Authorization header"}}
```

## 原因
v1 と v2 で API キーの渡し方が違う。

- v1：`X-Hb-Api-Key: hbk_live_xxxxx`
- v2：`Authorization: Bearer hbk_live_xxxxx`

荷主は v1 のヘッダのまま v2 を叩いていた。v2 は `X-Hb-Api-Key` を **無視する**（互換のために受けると、キーがログに残りやすいヘッダが温存されるので意図的に非対応）。

さらに `HB-1001` は「ヘッダが無い/形式不正」、`HB-1002` は「キーはあるが無効・失効」、`HB-1003` は「キーは有効だが、その荷主（shp_）のリソースへの権限が無い」。今回は 1001 なので形式の問題とすぐわかる。

## 解決
```
curl -H "Authorization: Bearer hbk_live_7Q2..." \
     -H "X-Hb-Idempotency-Key: 01HT2..." \
     -H "Content-Type: application/json" \
     https://api.hakobune.jp/v2/orders -d @order.json
```

## メモ
- テスト用キーは `hbk_test_` で始まり、`https://api.sandbox.hakobune.jp` でしか使えない。本番に投げると HB-1002。
- 1001〜1004 は番号が並んでいるので混同されがち。1004 は認証とは無関係（v1 非推奨の警告）。
