---
title: 冪等キーを再利用したら HB-1012 Idempotency key reused with different payload
tags: [hb-api, 冪等キー, X-Hb-Idempotency-Key, HB-1012]
date: 2024-04-25
author: Liang Wei
---
## 症状
Shipper integration (荷主: 株式会社アオバ商事) reported intermittent 409s:

```
HTTP/1.1 409 Conflict
{"error":{"code":"HB-1012","message":"Idempotency key reused with different payload","idempotencyKey":"aoba-20240424-000183"}}
```

## 原因
荷主側のバッチが「日付 + 連番」で `X-Hb-Idempotency-Key` を作っていて、連番が **プロセスごとに 0 からリセット**されていた。並列実行した 2 プロセスが同じキーで別の注文を送っていた。

hb-api は冪等キーを `idem:{shipperId}:{key}` で Redis に 24 時間保持し、2 回目以降はリクエストボディの SHA-256 を比較する。一致すれば最初のレスポンスをそのまま返し（`X-Hb-Idempotent-Replay: true`）、不一致なら HB-1012。

## 解決
荷主には UUIDv4 か ULID でキーを生成してもらうよう案内。

```
X-Hb-Idempotency-Key: 01HW9N7T3J5Q8R2V6X0Y4Z1A7B
```

## Tips
- ボディ比較は JSON の正規化後（キー順ソート・空白除去）で行う。なのでキー順が違うだけなら HB-1012 にはならない。
- ただし数値の `198000` と `198000.0` は別扱い（後者は HB-1021 でそもそも弾かれる）。
- 処理中に同じキーが来た場合は HB-1012 ではなく **HB-1013**（409, in progress）。こちらは待って同じキーで再送すればよい。
