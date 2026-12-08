---
title: 注文一覧 API が遅い → kura の N+1 を include で解消（p95 1.8s → 140ms）
tags: [kura, hb-api, 性能改善, N+1, HB-6030]
date: 2024-04-30
author: 野口 浩二
---
## 症状
`GET /v2/orders?limit=100` が遅い。p95 1.8 秒。荷主数社から「一覧画面が重い」と。

開発環境で `KURA_LOG_QUERIES=1` にすると、kura が警告を出していた：

```
WARN kura HB-6030 possible N+1 detected: 101 queries in request GET /v2/orders (orders x1, shippers x100)
```

## 原因
レスポンスで荷主名を入れるために、ループの中で荷主を引いていた。

```ts
const orders = await db.orders.findMany({ where, limit });
for (const o of orders) {
  o.shipper = await db.shippers.findOne({ id: o.shipperId }); // 100 回
}
```

## 解決
kura の `include` を使う。

```ts
const orders = await db.orders.findMany({
  where,
  limit,
  include: { shipper: { select: ['id', 'name'] }, items: true },
});
```

kura は `include` を JOIN ではなく `WHERE id IN (...)` の 2 本目のクエリで解決する（デフォルト `strategy: 'batch'`）。`strategy: 'join'` もあるが、1 対多（items）で使うと行が膨らむので一覧では batch 推奨。

結果：クエリ 101 本 → 3 本、p95 1.8s → 140ms。

## ついでに
- `HB-6030` は警告なので本番ではログに出ない（`n1Detection: 'dev'`）。ステージングでも出すようにした。
- 一覧のソートは `id DESC`（ULID なので作成時刻順と一致）にすると、`created_at` のインデックスが要らない。
