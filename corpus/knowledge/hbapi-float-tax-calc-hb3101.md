---
title: hb-api で税込運賃を float で計算して ledger に HB-3101 で弾かれた
tags: [hb-api, hb-ledger, 金額, float, HB-3101]
date: 2024-05-28
author: 森下 さくら
---
## 症状
見積もり API に税込表示を足したら、確定時に ledger 連携が失敗。

```
hb-ledger: code=HB-3101 msg="amount must be integer minor units" field=lines[2].amount value=217800.00000000003
```

hb-api 側のログでは 422 を ledger から受けて HB-1500（upstream error）にラップされている。

## 原因
こう書いていた：

```ts
const taxIncluded = order.freight.amount * 1.1; // 198000 * 1.1 = 217800.00000000003
```

JS の number は IEEE754 なので 1.1 を掛けるとこうなる。ledger は JSON の数値に小数部があると HB-3101 で拒否する（`json.Number` で受けて `Int64()` に失敗したら弾く）。

## 解決
`@hakobune/money` の整数演算を使う。税率は bp（ベーシスポイント）で持つ。

```ts
import { applyRate } from '@hakobune/money';
const tax = applyRate(order.freight.amount, 1000 /* 10% */, 'BANKERS');
const taxIncluded = order.freight.amount + tax;
```

ただし hb-api 側の税額はあくまで **表示用の見込み**。請求上の正の税額は ledger が計算する（ledger は現在明細ごとに**切り捨て**ているので、ここで使った BANKERS とは 1 銭ずれることがある。仕様です）。

【2024-10 追記】ledger は 2024-10 の請求期間から銀行丸め＋請求書ヘッダで一括計算になった。注文単位の見込み税額と請求書の税額が合わないことがあるのは引き続き仕様。

## 再発防止
- eslint `@hakobune/no-float-money`：`amount`/`Amount` で終わる識別子への `*` `/` の直書きを警告。
- DB 側も `amount BIGINT` で、numeric/real は使わない。
