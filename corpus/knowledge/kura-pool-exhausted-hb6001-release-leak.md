---
title: hb-api が突然 HB-6001 connection pool exhausted で全滅（エラー時の release 漏れ）
tags: [kura, hb-api, コネクションプール, 障害対応, HB-6001]
date: 2024-03-21
author: 大槻 拓海
---
## 症状
3/20 15:40 JST 頃から hb-api の全エンドポイントが 503。

```
{"level":50,"svc":"hb-api","code":"HB-6001","msg":"KuraPoolError: connection pool exhausted (size=20, waiting=143, acquireTimeoutMs=5000)"}
```

Pod を再起動すると 20〜30 分は正常、その後また同じ。

## 原因
3/19 にリリースした「注文の一括キャンセル」ハンドラで、kura の `db.acquire()` を手動で使っていた。

```ts
const conn = await db.acquire();
const orders = await conn.orders.findMany({ where: { id: { in: ids } } });
if (orders.some((o) => o.status === 'DELIVERED')) {
  throw hbError('HB-1201', 'already delivered'); // ← release されない
}
...
conn.release();
```

HB-1201 になるリクエストのたびに 1 本ずつコネクションがリーク。20 本使い切ると全リクエストが acquire 待ちになる。

## 解決
- `db.acquire()` を使わず `db.withConnection(async (conn) => ...)` に変更（finally で必ず release）。
- 手動 acquire が必要なところは try/finally。
- kura の `leakDetectionMs: 30000` を有効化。30 秒以上返却されないコネクションは取得時のスタックトレース付きで warn が出る。

```
WARN kura: connection held for 30012ms, acquired at
    at cancelBulk (src/routes/v2/orders/cancel-bulk.ts:41:28)
```

## 補足
同じ HB-6001 でも「長時間トランザクション」が原因のパターンがありうる（トランザクションの中で外部 API を呼んでいるとか）。リークか、単に長く握ってるだけかは `leakDetectionMs` の warn と `pg_stat_activity` の `state = 'idle in transaction'` で見分ける。
