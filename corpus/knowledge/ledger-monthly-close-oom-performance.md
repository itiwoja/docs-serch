---
title: ledger 月次締めバッチが遅い & OOM（全件メモリ展開 → カーソル + インデックス）
tags: [hb-ledger, Go, 性能改善, 月次締め, PostgreSQL]
date: 2024-06-28
author: Liang Wei
---
## 症状
- 6/1 の月次締め（`ledger-close` ジョブ、01:00 UTC = 10:00 JST 開始）が 3 時間 40 分かかった。5 月は 1 時間 10 分。
- 途中で 2 回 OOMKilled（limit 6GiB）して再実行。締め後も大口荷主の再計算（手動 rebuild）で同じコードパスを通り、6/10 夜にも OOM → Ukifune の pending 増加（HB-5003）の発端になった。

```
level=info msg="close progress" period=2024-05 shippers_done=812/1530 elapsed=2h01m
kernel: Memory cgroup out of memory: Killed process 1 (ledger) total-vm:7120344kB
```

## 原因
1. 荷主ごとに `SELECT * FROM charges WHERE shipper_id = $1 AND delivered_at >= $2 AND delivered_at < $3` を実行し、結果を全部 `[]Charge` に読み込んでいた。大口荷主 1 社で 90 万行。
2. インデックスが `(delivered_at)` 単体しかなく、shipper_id での絞り込みがフィルタになっていた。

## 解決
- インデックス追加（CONCURRENTLY で）：
```sql
CREATE INDEX CONCURRENTLY idx_charges_shipper_delivered
  ON charges (shipper_id, delivered_at) INCLUDE (amount, tax_category);
```
- `pgx` の `Rows` をストリームで回して、税区分ごとの小計（int64 の銭）だけをメモリに持つ：
```go
rows, _ := tx.Query(ctx, q, shipperID, start, end)
defer rows.Close()
for rows.Next() {
    var amt int64; var cat string
    if err := rows.Scan(&amt, &cat); err != nil { return err }
    subtotal[cat] += amt
}
```
- 明細行の INSERT は `CopyFrom` でまとめて。
- 荷主単位の並列度を 4 → 8。

## 結果
6 月分（7/1 実行）：38 分、ピークメモリ 900MB。

## メモ
`start`/`end` は JST の月初を UTC に変換した値（`period_start`/`period_end`）。2 月の「月末 23 時台」の件以来、リテラルで書かないルール。
