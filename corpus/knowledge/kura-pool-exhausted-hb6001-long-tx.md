---
title: HB-6001（プール枯渇）再び：トランザクション内で外部 API を呼んでいた
tags: [kura, Tsunagu, コネクションプール, HB-6001, 性能]
date: 2024-05-30
author: 木村 茜
---
## 症状
Tsunagu の配送ステータス更新ジョブが詰まり、Tsunagu の API も応答が返らなくなった。

```
code=HB-6001 msg="KuraPoolError: connection pool exhausted (size=10, waiting=58, acquireTimeoutMs=5000)" svc=tsunagu
```

3 月の hb-api の件（release 漏れ）と同じエラーだが、今回は `leakDetectionMs` の warn は出ていない。コネクションはちゃんと返ってきている。ただ返ってくるまでが長い。

`pg_stat_activity`：
```
state               | count | max(now() - xact_start)
idle in transaction |    10 | 00:00:31.8
```

## 原因
ステータス更新処理がこうなっていた：

```ts
await db.transaction(async (tx) => {
  const s = await tx.shipments.findOne({ id, forUpdate: true });
  const tracking = await yamaneko.getTracking(s.carrierTrackingNo); // ← 外部 API。遅いと 15s
  await tx.shipments.update(id, { status: map(tracking.status) });
});
```

ヤマネコ便が遅い時間帯（22 時台）に、1 トランザクションが最大 30 秒近くコネクションと行ロックを握る。プール 10 本はすぐ埋まる。

## 解決
外部呼び出しをトランザクションの外に出す。

```ts
const s = await db.shipments.findOne({ id });
const tracking = await yamaneko.getTracking(s.carrierTrackingNo);
await db.transaction(async (tx) => {
  const cur = await tx.shipments.findOne({ id, forUpdate: true });
  if (cur.version !== s.version) return; // 他で更新済みならスキップ
  await tx.shipments.update(id, { status: map(tracking.status) });
});
```

あわせて kura の `statementTimeout` とは別に `idleInTransactionTimeoutMs: 10000` を設定（Postgres の `idle_in_transaction_session_timeout` をセッションに付ける）。

## 教訓
「プール枯渇 = リーク」と決めつけない。プールサイズを増やすのは最後の手段（Postgres の max_connections は全サービス合計 400 で、余裕がない）。
