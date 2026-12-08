---
title: テストで時刻を固定したいのに created_at だけ現在時刻になる
tags: [kura, テスト, vitest, hb-api, ハマりどころ]
date: 2024-05-09
author: 森下 さくら
---
## 症状
vitest で `vi.useFakeTimers()` + `vi.setSystemTime(new Date('2024-05-01T00:00:00Z'))` しているのに、kura で insert したレコードの `created_at` が実行した日の時刻になる。スナップショットテストが毎日落ちる。

```
- "createdAt": "2024-05-01T00:00:00.000Z",
+ "createdAt": "2024-05-09T03:12:55.481Z",
```

## 原因
kura の `created_at` / `updated_at` は DB 側の `DEFAULT now()` で入るので、Node のフェイクタイマーは関係ない。`Date.now()` をいくら止めても Postgres の時計は止まらない。

ちなみに `updated_at` は kura が JS 側で `new Date()` を入れているのでフェイクタイマーが効く。片方だけ固定されるので余計混乱する。

## 解決
kura v3.2 以降は `KuraClock` を注入できる。テスト用のセットアップでこうする：

```ts
import { createDb, fixedClock } from '@hakobune/kura';

const db = createDb({
  ...testConfig,
  clock: fixedClock('2024-05-01T00:00:00Z'),
});
```

clock を渡すと kura は `DEFAULT now()` に頼らず、INSERT 時に明示的に `created_at` を埋める。

`fixedClock` は UTC で解釈する。`'2024-05-01 09:00'` みたいなタイムゾーンなし文字列を渡すと HB-6050 (`KuraClockError: timezone required`) で落ちるので、必ず `Z` か `+09:00` を付けること。

## メモ
- Python（dispatcher）側は `freezegun` で OK。ただし DB の now() は同じ問題があるので、`repo.now()` 経由に統一してある。
- Go（ledger）は `internal/clock` の `clock.Fixed()` を使う。`time.Now()` 直呼びは golangci-lint で禁止。
