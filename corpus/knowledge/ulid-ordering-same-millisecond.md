---
title: ID 順 = 作成順だと思ってたら、同一ミリ秒の注文で順序が逆転した
tags: [kura, hb-api, ULID, ID, ページング]
date: 2024-07-17
author: 木村 茜
---
## 症状
注文一覧 API のカーソルページング（`?after=ord_...`）で、ページの境目の注文が 1 件抜ける or 2 回出ることがある。一括注文で同時に大量作成した荷主でだけ再現。

## 原因
ULID は先頭 48bit がミリ秒単位の時刻（UTC の Unix ms）、残り 80bit がランダム。**同じミリ秒の中では順序がランダム**。

- 一括注文では 1 ミリ秒に十数件の ord_ が生成される。
- `ORDER BY id` 自体は一貫しているので、それだけなら抜けない。
- 問題は hb-api の Pod が 6 台あり、それぞれの時計が数 ms ずれていること＋一覧のソートキーを `created_at`（DB の now()）、カーソルを `id` にしていたこと。ソートキーとカーソルが不一致だと境目でずれる。

## 解決
- ソートキーもカーソルも `id` に統一（4 月の N+1 対応で「`id DESC` で作成時刻順」と書いたけど、厳密には「ミリ秒単位でおおむね作成順」）。
- 同一プロセス内では `@hakobune/ids` の生成器を monotonic モードに変更：同じミリ秒ならランダム部をインクリメントするので、少なくとも同一 Pod 内の順序は保たれる。
```ts
import { createIdFactory } from '@hakobune/ids';
const newId = createIdFactory({ monotonic: true });
newId('ord'); // ord_01J2Y...
```

## 注意
- ID から作成時刻を取り出すのはデバッグ用途だけにする（`decodeTime(id)` は UTC ms。Pod の時計ずれの分だけ不正確）。業務上の時刻は `created_at` を使う。
- ID 自体は「一意」であることだけ保証。「厳密な作成順」は保証しない、と API ドキュメントにも追記した。
