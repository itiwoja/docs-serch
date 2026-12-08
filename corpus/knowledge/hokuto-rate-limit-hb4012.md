---
title: 北斗エクスプレスで 429 / HB-4012（レート制限）が朝に集中する
tags: [Tsunagu, 北斗エクスプレス, レート制限, 性能]
date: 2024-05-07
author: Liang Wei
---
## 症状
Every morning 08:00–08:15 JST, burst of:

```
code=HB-4012 carrier=hokuto msg="carrier rate limited" status=429 headers={"x-ratelimit-limit":"10","x-ratelimit-remaining":"0","x-ratelimit-reset":"1"}
```

hb-dispatcher が朝イチの配車確定をまとめて流し、Tsunagu が北斗に送り状を一気に作りに行くタイミング。

## 原因
北斗エクスプレスの API は **アカウント単位で 10 req/s**（秒間、スライディングウィンドウ）。Tsunagu は Pod 4 台でそれぞれ独立に送っていたので、Pod あたり 5 req/s に絞っていても合計 20 req/s になっていた。

あと、北斗は 429 を返したリクエストも 1 カウントに数える（らしい。北斗の技術窓口 回答）ので、即リトライすると悪化する。

## 解決
- Pod 間で共有するトークンバケットを Redis で実装（Ukifune と同じ Redis クラスタの別 DB, `db=3`）。
```ts
const limiter = new RedisTokenBucket(redis, {
  key: 'ratelimit:carrier:hokuto',
  capacity: 8,          // 10 だと境界でたまに超えるので余裕を持たせる
  refillPerSec: 8,
});
await limiter.take(1);
```
- 429 時は `x-ratelimit-reset` 秒 + ジッター（0〜300ms）待ってリトライ。
- dispatcher 側で朝の確定を 5 分に分散（`DISPATCH_CONFIRM_SPREAD_SEC=300`）。

## 結果
朝の HB-4012：平均 640 件/日 → 0〜3 件/日。

## 注意
hb-api 自身のレート制限（**HB-1040**、荷主向け 600 req/min/APIキー）とは別物。
