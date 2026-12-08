---
title: HB-6010（楽観ロック競合）と HB-6011（デッドロック）を混同してリトライ方針を間違えた
tags: [kura, ロック, リトライ, HB-6010, HB-6011]
date: 2024-07-11
author: Liang Wei
---
## 症状
ドライバーアプリの位置更新と配車確定が同時に走ると、どちらかがエラーになる。

```
KuraConflictError: HB-6010 optimistic lock conflict: table=drivers id=drv_01J1X8... expectedVersion=41 actualVersion=42
KuraDeadlockError: HB-6011 deadlock detected (pg 40P01): table=vehicles,drivers
```

最初、両方とも「kura が自動でリトライしてくれるでしょ」と思ってたけど、HB-6010 は何回リトライしても同じ結果になってた。

## 原因 / 違い
| | HB-6010 | HB-6011 |
|---|---|---|
| 意味 | `version` 列の不一致。読んだ後に誰かが更新した | Postgres がデッドロックを検出して片方を abort |
| kura の自動リトライ | **しない** | `retryOnDeadlock: 3` でする（デフォルト ON） |
| 正しい対応 | 最新を読み直して、**ビジネスロジックを再適用** | 同じ処理をそのまま再実行すればだいたい通る |

HB-6010 をそのまま再実行しても、古い `version` を持ったエンティティで update しようとするので永遠に失敗する。

デッドロックの方は、配車確定が `vehicles → drivers` の順、位置更新が `drivers → vehicles` の順でロックを取っていたのが原因。

## 解決
- HB-6010：`kura.retryOptimistic(fn, { attempts: 3 })` を使う。fn の中で毎回 findOne からやり直す。
```ts
await kura.retryOptimistic(async () => {
  const d = await db.drivers.findOne({ id: driverId });
  await db.drivers.update(d, { lastLocation: loc }); // d.version を条件に UPDATE
});
```
- HB-6011：ロック順を「veh_ → drv_ の順」（ID 接頭辞のアルファベット順ではないので注意）に統一。`docs/lock-order.md` に表を追加。

## メモ
位置更新は高頻度なので、そもそも drivers テーブルから `driver_locations` に分離した（楽観ロック不要に）。
