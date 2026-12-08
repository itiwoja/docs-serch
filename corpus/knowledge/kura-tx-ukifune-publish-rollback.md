---
title: kura のトランザクション内で Ukifune に publish するとロールバックしてもメッセージが飛ぶ
tags: [kura, Ukifune, hb-api, ハマりどころ, トランザクション]
date: 2024-04-18
author: 佐伯 遼
---
## 症状
注文作成 API（POST /v2/orders）でバリデーションエラーになったのに、hb-dispatcher 側で配車計算が走っていた。dispatcher のログ：

```
[2024-04-17T02:13:44Z] WARN dispatcher.consumer order not found: ord_01HVQ3K8Z4M2T7YB0C9XJ5N6PA (HB-2101)
```

hb-api 側は 422 を返していて、orders テーブルにもレコードは無い。なのに `uf:order.created` ストリームにはメッセージが残っていた。

## 原因
kura の `db.transaction()` は DB のトランザクションしか面倒を見ない。Ukifune（Redis Streams）への `XADD` は publish を呼んだ瞬間に確定するので、そのあと例外でロールバックしてもメッセージは取り消せない。

```ts
await db.transaction(async (tx) => {
  const order = await tx.orders.insert(input);
  await ukifune.publish('uf:order.created', { orderId: order.id }); // ← ここで確定してしまう
  await validateCredit(tx, order); // ← ここで throw
});
```

kura のドキュメントにも「トランザクション境界は DB のみ」と書いてあるが、見落としがち。

## 解決
kura v3.4 から入った outbox を使う。`ukifune.outbox(tx)` 経由で publish すると `ukifune_outbox` テーブルに INSERT されるだけで、コミット後に hb-outbox-relay が Redis に流す。

```ts
await db.transaction(async (tx) => {
  const order = await tx.orders.insert(input);
  await validateCredit(tx, order);
  await ukifune.outbox(tx).publish('uf:order.created', { orderId: order.id });
});
```

relay の遅延は通常 200ms 以下（ポーリング間隔 100ms）。

## 再発防止
- eslint ルール `@hakobune/no-publish-in-transaction` を hb-api に追加済み。`transaction(` のコールバック内で `ukifune.publish` を直接呼ぶと error になる。
- 「publish 前にコミットされていない」ケースは別件（[コミット前に consumer が読んでしまう件] を参照）。
