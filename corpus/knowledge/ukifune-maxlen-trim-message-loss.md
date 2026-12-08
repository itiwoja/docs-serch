---
title: dispatcher 停止中に Ukifune のメッセージが消えた（MAXLEN トリム）
tags: [Ukifune, Redis Streams, hb-dispatcher, 障害対応, データ消失]
date: 2024-10-08
author: 佐伯 遼
---
## 症状
10/5（土）に dispatcher を約 3 時間止めてメンテした。再開後、その間に作られた注文の一部が配車されないまま。dispatcher は何もエラーを出していない（そもそもメッセージが来ていない）。

```
$ hbctl ukifune info --stream uf:order.created
length=100000 first-id=1728108843512-0 groups=[cg:dispatcher lag=0 pending=0]
```

lag=0 なのに配車されてない注文がある。

## 原因
`uf:order.created` は `streams.yaml` で `maxLen: 100000`（近似トリム `MAXLEN ~`）になっていた。停止中に約 13 万件が積まれ、dispatcher が読む前に古い方から 3 万件ほどトリムされた。Redis Streams のトリムはコンシューマグループの読み取り位置を考慮しない。

Redis 7 の `XINFO GROUPS` の `lag` は、トリムで消えたエントリがあると正確に計算できないことがあり、今回は 0 と表示されていた（entries-read が不正確になる）。

## 解決
1. 消えた注文の洗い出しと再投入（outbox テーブルに 7 日分履歴が残っている）：
```
hbctl ukifune outbox republish --stream uf:order.created --since 2024-10-05T01:00:00Z --until 2024-10-05T04:30:00Z
```
dispatcher は ord_ 単位で冪等なので重複しても大丈夫。
2. `maxLen` を件数ではなく時間ベースに変更：`minIdRetention: 72h`（Ukifune 2.5 の `MINID` トリム）。

## 再発防止
- 計画停止の手順に「停止時間 × ピーク流量 が maxLen を超えないか確認」を追加…したが、時間ベースにしたので基本不要。
- `ukifune_stream_trimmed_unread_total` メトリクスを追加し、未読エントリがトリムされたら即アラート。
