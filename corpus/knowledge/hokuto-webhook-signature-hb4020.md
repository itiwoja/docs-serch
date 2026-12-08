---
title: 北斗エクスプレスの Webhook 署名検証が全部失敗する（HB-4020）
tags: [Tsunagu, 北斗エクスプレス, Webhook, 署名, Fastify]
date: 2024-08-14
author: 佐伯 遼
---
## 症状
北斗エクスプレスからの配達完了 Webhook を受ける `/webhooks/hokuto` で、Tsunagu の Fastify 移行後すべて 401。

```
code=HB-4020 carrier=hokuto msg="webhook signature mismatch" header=X-Hokuto-Signature expected=sha256=9f2c... computed=sha256=41ab...
```

## 原因
署名は「生のリクエストボディ」に対する HMAC-SHA256。Express 時代は `express.raw()` で Buffer を受けていたが、Fastify 移行で JSON パーサが先に動き、`JSON.stringify(request.body)` で再シリアライズした文字列に対して HMAC を計算していた。北斗のボディは

- キー順が独特（`event` が最後）
- `"weight": 1.50` のように末尾ゼロ付き
- 日本語は `\u` エスケープ

なので、再シリアライズすると 1 バイトでも違ってくる。

## 解決
このルートだけ raw body を保持する：

```ts
fastify.addContentTypeParser('application/json', { parseAs: 'buffer' }, (req, body, done) => {
  (req as any).rawBody = body;
  try { done(null, JSON.parse(body.toString('utf8'))); } catch (e) { done(e as Error); }
});

const expected = 'sha256=' + crypto.createHmac('sha256', secret).update(req.rawBody).digest('hex');
if (!crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(sig))) throw hbError('HB-4020');
```

（実際は `fastify-raw-body` プラグインを `routes: ['/webhooks/hokuto']` で使った）

## 補足
署名シークレットは 90 日ごとにローテーションされ、切り替え後 24 時間は旧シークレットでも署名が来る。検証は新旧両方を試す実装になっている。
