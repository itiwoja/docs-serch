---
title: 確定済み請求書を直そうとして HB-3012 → 赤伝（クレジットノート）で対応する
tags: [hb-ledger, 請求, 赤伝, HB-3012, 運用]
date: 2024-03-08
author: 木村 茜
---
## 症状
荷主から運賃の誤りの指摘があり、管理画面から請求明細を修正しようとしたらエラー。

```
POST /internal/ledger/invoices/inv_01HR2D.../lines/... 
409 {"code":"HB-3012","message":"invoice is finalized and immutable","status":"FINALIZED","finalizedAt":"2024-03-01T01:00:00Z"}
```

## 原因
ledger の請求書は `DRAFT → FINALIZED → SENT → PAID` の状態遷移で、`FINALIZED` 以降は不変（電子帳簿保存法対応のため、上書き・削除不可）。月次締めバッチ（毎月 1 日 10:00 JST = 01:00 UTC）で前月分が FINALIZED になる。

## 解決
修正は **赤伝（クレジットノート）＋ 追加請求** で行う。

```
go run ./cmd/ledgerctl credit-note create \
  --invoice inv_01HR2D... \
  --line line_01HR2E... \
  --amount 330000 \
  --reason "運賃単価の誤り（荷主問い合わせ #4471）"
```

- `--amount` は銭単位の正の整数（3,300 円 → 330000）。マイナスで渡すと HB-3020（negative amount not allowed）。
- 作られた赤伝は `inv_` ではなく `cn_` 接頭辞。翌月の請求書に「前月調整」として相殺表示される。
- 正しい金額での追加請求が必要なら、翌月分の DRAFT に `adjustment_line` を手で足す。

## 注意
- DRAFT の段階なら `ledgerctl invoice rebuild` で作り直せる（こっちの方が楽）。締め前に気づけるかどうか。
- 【2024-10 追記】赤伝の端数処理は **元の請求書の rounding_mode に従う**。2024-09 以前の請求書に対する赤伝は、銀行丸め移行後に作っても切り捨て。
