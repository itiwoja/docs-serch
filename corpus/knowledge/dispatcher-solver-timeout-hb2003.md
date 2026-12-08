---
title: 大口荷主の配車計算が HB-2003 solver time limit exceeded で落ちる
tags: [hb-dispatcher, 配車最適化, OR-Tools, 性能, HB-2003]
date: 2024-06-18
author: 高瀬 美咲
---
## 症状
荷主「北陸ホームセンター連合」の朝便（1 回 1,400 配送先くらい）だけ配車結果が出ない。

```
2024-06-17T21:30:12Z ERROR dispatcher.solver HB-2003 solver time limit exceeded: job=dsp_01J0K... stops=1412 vehicles=63 limit_sec=120 best_solution=None
```

時間内に **初期解すら** 見つかっていない（best_solution=None）。他の荷主は 200〜400 配送先で問題なし。

## 原因
- `PATH_CHEAPEST_ARC` で初期解を作るのに、1,400 地点 × 時間枠制約だと 120 秒を超える。
- 距離行列を毎回 OSRM から取得していて、それだけで 40 秒使っていた。

## 解決
1. エリア分割してから解く。郵便番号の上 3 桁 + k-means で 300 地点以下のクラスタに分け、クラスタごとに並列で solve。
```python
clusters = partition_stops(stops, max_size=300, method="zip3_kmeans")
results = pool.map(solve_cluster, clusters)
```
2. 初期解戦略を `PARALLEL_CHEAPEST_INSERTION` に変更（時間枠付きだとこっちが速い）。
3. 距離行列を Redis にキャッシュ（キー：`dm:{geohash6}:{geohash6}`、TTL 7 日）。
4. time limit は 120s のまま（朝便の確定締めは 07:00 JST で、それ以上延ばせない）。

結果：1,412 地点で 38 秒、車両台数は分割前の理論値 +2 台。

## メモ
- `best_solution` があるのに HB-2003 が出る場合は「時間切れだが暫定解はある」状態。`accept_partial=true` の荷主ならその解を採用する。
- 計算できなかった場合の HB-2030/2031 とは別物。
