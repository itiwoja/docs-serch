---
title: 銀行丸め移行後は ledger-adjust（端数調整スクリプト）不要
tags: [hb-ledger, 端数処理, 銀行丸め, 請求, 仕様変更]
date: 2024-11-06
author: 高瀬 美咲
---
## 症状
10月締め（2024-10 分）の作業手順書に「ledger-adjust を流す」が残っていて、流したら全件 skip された。

```
ledger-adjust: period=2024-10 rounding_mode=BANKERS -> nothing to adjust (0 invoices)
```

逆に、9月分（2024-09）の請求書を再発行しようとしたら HB-3008 が出て焦った人もいる。

## 原因
2024-10 から ledger の端数処理が変わった。

- **2024-09 までの請求期間**：明細ごとに切り捨て（truncation）。ヘッダとの差が出るので調整行が必要だった。
- **2024-10 以降の請求期間**：銀行丸め（round half to even）で、税額はヘッダで一括計算し明細へ按分（最大剰余法）。設計上ヘッダ合計と明細合計が必ず一致するので HB-3008 は出ない。

判定は「請求書の請求期間開始日（UTC で保存されている period_start を JST に直した日付）が 2024-10-01 以降か」。発行日ではない。

## 解決
- 2024-10 以降の締め手順から ledger-adjust を削除した（手順書 rev.14）。
- 2024-09 以前の請求書を再計算・再発行するときは **旧ロジック（切り捨て）で再計算されるのが正しい**。その場合はこれまで通り ledger-adjust が必要：
```
go run ./cmd/ledger-adjust --period 2024-09 --apply
```
- 6月のナレッジ（1銭ずれる件）は 2024-09 以前専用として残す。

## メモ
rounding_mode は invoices テーブルの `rounding_mode` 列（`TRUNCATE` / `BANKERS`）に保存されている。迷ったらそこを見る。
