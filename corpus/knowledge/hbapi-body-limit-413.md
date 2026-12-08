---
title: 一括注文で 413 Payload Too Large（Fastify の bodyLimit と ingress の両方）
tags: [hb-api, Fastify, 一括注文, nginx, HB-1026]
date: 2024-08-01
author: 長谷部 健
---
## 症状
一括注文 `POST /v2/orders:bulk` に 800 件入れると 413。最初は HTML のエラー（nginx）、ingress を直したら次は JSON のエラー。

1 回目：
```
<html><head><title>413 Request Entity Too Large</title></head><body><center><h1>413 Request Entity Too Large</h1></center><hr><center>nginx</center></body></html>
```

2 回目：
```
{"error":{"code":"HB-1026","message":"Request body exceeds 1048576 bytes"}}
```

## 原因
2 段ある：
1. ingress-nginx の `proxy-body-size` がデフォルト 1m
2. Fastify の `bodyLimit` もデフォルト 1MiB（1,048,576 バイト）

注文 1 件あたり明細込みで 1.5〜3KB くらいなので、400 件前後から超える。API の仕様上の上限は 1,000 件なのに、実際は 1MiB で詰まっていた。

## 解決
bulk のルートだけ上限を上げる（全体は 1MiB のまま）。

```ts
fastify.post('/v2/orders:bulk', { bodyLimit: 8 * 1024 * 1024, schema: BulkSchema }, handler);
```

```yaml
# k8s/hb-api/ingress-bulk.yaml（bulk 専用の Ingress を切った）
metadata:
  annotations:
    nginx.ingress.kubernetes.io/proxy-body-size: "8m"
spec:
  rules:
    - http:
        paths:
          - path: /v2/orders:bulk
            pathType: Exact
```

## 関連
- 件数オーバー（1,001 件以上）は HB-1025。サイズオーバーは HB-1026。
- 受け付けた後、Ukifune に流すところで 64KiB 制限（HB-5011）に当たった件は 7 月末のナレッジ参照。
