---
title: v1 API を叩くと HB-1004 が返るようになった / Sunset ヘッダについて
tags: [hb-api, API v1, 非推奨, 仕様]
date: 2024-03-15
author: Liang Wei
---
## 症状
Some shippers started seeing this after 2024-03-01:

```
HTTP/1.1 200 OK
Deprecation: true
Sunset: Tue, 31 Dec 2024 15:00:00 GMT
Link: </v2/orders>; rel="successor-version"
X-Hb-Warning: HB-1004 API v1 is deprecated. Migrate to v2.
```

200 なのにクライアントライブラリ（荷主側の Java SDK）が `X-Hb-Warning` を見てエラー扱いにしてしまい、注文が登録されたのに荷主側では失敗と判断 → 再送 → 二重登録、というケースが1件あった。

## 原因
- v1 は 2024-03 に非推奨。**まだ動く**が、全レスポンスに HB-1004 の警告ヘッダが付く。
- HB-1004 は「警告」であってエラーではない。HTTP ステータスも 200/201 のまま。
- v1 には冪等キー（X-Hb-Idempotency-Key）のサポートがなかったので、再送がそのまま二重登録になった。

Sunset の `2024-12-31T15:00:00Z` は JST で 2025-01-01 00:00。

## 解決
- 荷主には v2 への移行と、移行までの間は `X-Hb-Warning` を無視する設定を案内。
- 二重登録になった ord_ は CS 経由でキャンセル。
- v2 なら `X-Hb-Idempotency-Key` を付ければ再送しても同じレスポンスが返る（24時間）。

## Note
HB-1004 と似た番号の **HB-1040** は rate limit（429）。全然別物なので注意。
