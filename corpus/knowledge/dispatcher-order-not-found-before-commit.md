---
title: dispatcher で HB-2101 order not found（コミット前に consumer が読んでいた）
tags: [hb-dispatcher, Ukifune, kura, ハマりどころ]
date: 2024-04-19
author: 大槻 拓海
---
## 症状
- 注文作成直後、dispatcher が数件に1件の割合で注文を見つけられない
- ログ：
```
WARN dispatcher.consumer order not found: ord_01HR8M2C0W1D6Y3E5Z9QK4TBFN (HB-2101) stream=uf:order.created cg=cg:dispatcher
```
- 再配信（XCLAIM で拾い直し）されたときには普通に成功している。注文データ自体は正しく存在する。

## 原因
hb-api のコードがトランザクションの **中** で publish していた。kura のトランザクションはまだコミットされていないので、dispatcher が爆速で XREADGROUP した場合、Postgres 上ではまだ見えない（READ COMMITTED）。

```ts
await db.transaction(async (tx) => {
  const order = await tx.orders.insert(input);
  await ukifune.publish('uf:order.created', { orderId: order.id });
  await tx.orderItems.insertMany(items); // ここに 50ms とかかかる
});
```

ロールバック時に変なメッセージが飛ぶ件（佐伯さんのナレッジ）と根っこは同じで、「publish は即時確定・DB はコミットまで見えない」というズレ。

## 解決
- 暫定：`tx.onCommit(() => ukifune.publish(...))` に変更。コミット後にだけ publish される。
- 恒久：outbox (`ukifune.outbox(tx).publish`) に寄せた。onCommit だとプロセスがコミット直後に落ちたときメッセージが消えるため。

## 補足
【2024-07 追記】同じ HB-2101 でも、**リードレプリカの遅延**が原因のケースがあった（高瀬さんのナレッジ）。トランザクション外で publish しているのに HB-2101 が出るならそちらを疑うこと。
