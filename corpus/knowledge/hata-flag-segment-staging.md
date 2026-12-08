---
title: Hata ステージングで一部の荷主だけフラグが効かない
tags: [Hata, フィーチャーフラグ, ステージング, hb-api]
date: 2024-08-27
author: 野口 浩二
---
## 症状
ステージングで `bulk-order-import` を荷主 2 社に対して ON にした。片方（shp_01J2…）は効いたが、もう片方は効かない。Hata の管理画面上は両方とも対象セグメントに入っている。

hb-api のデバッグログ：
```
hata.evaluate flag=bulk-order-import ctx={"shipperId":"SHP_01J5D0W3E7R1T4Y8U2I6O9PAS"} result=false reason=SEGMENT_MISMATCH
```

## 原因
コンテキストに入っている shipperId が **大文字の `SHP_`** だった。ID の接頭辞は小文字（`shp_`）が正規形で、Hata のセグメント `shp_01J5D0W3...` は文字列完全一致で判定するので外れていた。

大文字になっていたのは、その荷主が CSV 一括取込で作られたときに旧インポーターが ID を `toUpperCase()` していたため（ULID 部分は大小無視なので DB 検索は通ってしまい、気づかれなかった）。

## 解決
- hb-api の Hata コンテキスト生成で正規化：
```ts
const ctx = { shipperId: normalizeId(req.shipper.id) }; // 'shp_' + ulid.toUpperCase()
```
`normalizeId` は `@hakobune/ids` にある。接頭辞は小文字、ULID 部分は大文字にそろえる。
- 既存データ 37 件を migration で正規化。

## 教訓
ローカルで効かない件（HATA_MODE 未設定）とは完全に別原因。Hata の評価ログの `reason` を見るのが最速。`FLAG_NOT_FOUND` なら設定側、`SEGMENT_MISMATCH` ならコンテキスト側。
