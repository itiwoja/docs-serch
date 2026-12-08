---
title: HB-5011 message too large — 一括注文のイベントが 64KiB を超えた
tags: [Ukifune, hb-api, ペイロード, HB-5011]
date: 2024-07-30
author: 木村 茜
---
## 症状
一括注文 API（`POST /v2/orders:bulk`）で 300 件以上まとめて送ると、hb-api が 500 を返す。

```
UkifuneError: HB-5011 message too large: stream=uf:order.bulk_created size=91342 limit=65536
```

## 原因
Ukifune は 1 メッセージ 64KiB（65,536 バイト、シリアライズ後）が上限。`uf:order.bulk_created` に注文の全フィールドを詰めていたので、件数が多いと超える。

上限は Redis の制約ではなく Ukifune 側のポリシー（Redis のメモリと XRANGE のレイテンシを守るため）。設定で上げることは推奨されない。

## 解決
Claim check パターンに変更。メッセージには ID のリストだけ入れて、本体は DB から引かせる。

```ts
await ukifune.outbox(tx).publish('uf:order.bulk_created', {
  batchId: batch.id,               // obt_01J3...
  orderIds: orders.map((o) => o.id),
});
```

それでも ID だけで 64KiB を超えうる（ULID + 接頭辞 = 30 バイト程度 × 2,000 件くらいで超える）ので、500 件ごとにチャンク分割して publish。

## メモ
- 一括注文の上限は API 側で 1,000 件（超えると 422 **HB-1025** too many items）。ボディサイズ自体の上限（413）は別ナレッジ参照。
- 似た番号の HB-5010 は「トランザクション内からの直接 publish 検知」（kura 連携のガード）。
