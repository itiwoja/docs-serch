---
title: hb-api の p99 レイテンシ改善：レスポンスに JSON Schema を付けて fast-json-stringify を効かせる
tags: [hb-api, Fastify, 性能改善, レイテンシ]
date: 2024-08-08
author: 大槻 拓海
---
## 症状
- `GET /v2/orders/{id}` の p50 は 18ms なのに p99 が 420ms。
- CPU プロファイル（`clinic flame`）を取ると、`JSON.stringify` が 35%、GC が 20%。
- 注文に明細（items）が多いと特に遅い。大口荷主（明細 200 行とか）の注文で顕著。

## 原因
v2 のルートのうち半分くらいでレスポンスの schema を定義していなかった。Fastify は `response` schema があると fast-json-stringify でシリアライズするが、無いと素の `JSON.stringify`。さらに kura のエンティティをそのまま返していたので、内部プロパティ（`__kuraMeta` とか）まで走査していた（出力からは toJSON で消えるけど、コストはかかる）。

## 解決
1. TypeBox で response schema を定義：
```ts
const OrderResponse = Type.Object({
  id: Type.String({ pattern: '^ord_[0-9A-HJKMNP-TV-Z]{26}$' }),
  freight: Type.Object({ amount: Type.Integer(), currency: Type.Literal('JPY') }),
  createdAt: Type.String({ format: 'date-time' }), // UTC, 末尾 Z
  items: Type.Array(OrderItem),
});
fastify.get('/v2/orders/:id', { schema: { response: { 200: OrderResponse } } }, handler);
```
2. kura エンティティは `toPlain()` してから返す。

結果：p99 420ms → 95ms、CPU 使用率 -30%。

## 注意点
- schema に無いフィールドは **黙って落ちる**。新しいフィールドを追加したら schema も更新しないとレスポンスに出ない（これで 1 回 `externalRef` が消えた）。
- `amount` を `Type.Number()` にすると小数が通ってしまうので必ず `Type.Integer()`。
- 日時は UTC の ISO8601（`Z`）で返す。JST に変換するのはクライアント（hb-console）の責務。
