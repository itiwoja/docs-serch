---
title: kura v3.5 に上げたら HB-5010 が出るようになった（トランザクション内 publish の実行時ガード）
tags: [Ukifune, kura, HB-5010, バージョンアップ, ハマりどころ]
date: 2024-09-24
author: 長谷部 健
---
## 症状
kura を 3.4.2 → 3.5.0 に上げたら、テストがいくつか落ちる。

```
UkifuneError: HB-5010 direct publish inside kura transaction is not allowed (stream=uf:shipment.updated). Use ukifune.outbox(tx).publish() or tx.onCommit().
    at UkifuneClient.publish (node_modules/@hakobune/ukifune/dist/client.js:212:13)
    at ShipmentService.updateStatus (src/services/shipment.ts:88:21)
```

## 原因
kura 3.5 から、トランザクションのコンテキストを AsyncLocalStorage に載せるようになり、Ukifune クライアント（2.4 以降）がそれを見て「トランザクション中の直接 publish」を実行時に検出して例外を投げるようになった。

4 月に入れた eslint ルール `no-publish-in-transaction` はコールバック内の **直接の呼び出し** しか検出できないので、サービス層の関数を経由して publish しているケース（今回の `ShipmentService.updateStatus`）はすり抜けていた。

## 解決
該当箇所を outbox に直す。

```ts
// before
await this.ukifune.publish('uf:shipment.updated', payload);
// after
await this.ukifune.outbox(tx).publish('uf:shipment.updated', payload);
```

サービス関数に `tx` を引数で渡す必要がある。どうしても今すぐ直せない場合だけ、一時的に：

```ts
await this.ukifune.publish(stream, payload, { allowInTransaction: true }); // TODO(HB-5010): outbox 化
```

`allowInTransaction` は 2024-12 末で削除予定。

## 補足
- hb-api で 14 箇所、Tsunagu で 3 箇所が該当した。
- Python（dispatcher）の kura 相当は無いので、この検出は TS のみ。
