---
title: HB-2101 が再発 → 今度はリードレプリカ遅延が原因だった
tags: [hb-dispatcher, PostgreSQL, 障害対応, レプリカ]
date: 2024-07-22
author: 高瀬 美咲
---
## 症状
outbox 化（2024-04）で直ったはずの `order not found` が 7/19 夕方から再発。

```
2024-07-19T08:41:02Z WARN dispatcher.consumer order not found: ord_01J37ZQ1N0V8K5S6H2B4E9MXCT (HB-2101)
2024-07-19T08:41:02Z WARN dispatcher.consumer order not found: ord_01J37ZQ1P7A3R9D0F6G2C8WYEK (HB-2101)
```

17:30〜18:10 JST の 40 分間で 1,284 件。注文作成は hb-api 側では全部成功している。publish は outbox 経由なのでコミット前 publish ではない。

## 原因
dispatcher は 7/18 のリリースで、読み取りをリードレプリカ（`hb-pg-replica-1`）に向ける変更が入っていた。夕方の集荷ピークで replica lag が最大 2.8 秒まで伸び、relay がメッセージを流した時点ではまだレプリカに注文が到達していなかった。

`pg_stat_replication` の `replay_lag` が 00:00:02.8 を記録していたのを確認。

## 解決
1. dispatcher の consumer が最初に注文を読むところだけプライマリに戻した。
```python
# dispatcher/consumers/order_created.py
order = repo.get_order(order_id, use_primary=True)
```
2. 念のため HB-2101 のときは即 ACK せず、`retry_after=2s` で最大3回リトライするようにした（以前は即 DLQ 送りだった）。
3. 溜まっていた 1,284 件は DLQ から再投入：
```
hbctl ukifune dlq replay --stream uf:order.created --since 2024-07-19T08:30:00Z
```

## 再発防止
- 「イベント駆動で受けた直後の読み取りはプライマリ」をコーディング規約に追記。
- replica lag > 1s で #hb-alert に通知。
